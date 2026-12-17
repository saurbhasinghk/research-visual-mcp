from __future__ import annotations

import pytest

from research_visual_mcp.config import get_settings
from research_visual_mcp.jobs import (
    audit_jobs,
    cancel_job,
    collect_job,
    collect_ready_jobs,
    confirm_job,
    poll_job,
    preview_job,
    preview_jobs_batch,
    submit_job,
)
from research_visual_mcp.models import JobModality, JobState, Project, Workflow
from research_visual_mcp.providers.base import ProviderStatus
from research_visual_mcp.store import load_job, new_id, save_job, save_project


def _project():
    p = Project(id=new_id("prj"), name="Jobs", workflow=Workflow.PAPER_EXPLAINER, budget_usd=1.0)
    save_project(p)
    return p


def test_fixture_job_requires_confirmation_and_collects():
    p = _project()
    job = preview_job(p.id, JobModality.IMAGE, "fixture", {"prompt": "decorative", "size": [512, 512]}, ["assets/a.png"])
    with pytest.raises(ValueError):
        submit_job(p.id, job.id)
    with pytest.raises(ValueError):
        confirm_job(p.id, job.id, "WRONG")
    confirm_job(p.id, job.id, f"CONFIRM {job.id} {job.confirmation_code}")
    submit_job(p.id, job.id)
    collected = collect_job(p.id, job.id)
    assert collected.state.value == "collected"
    assert collected.metadata["collected_files"][0]["bytes"] > 0


def test_budget_limit_blocks_preview():
    p = _project()
    with pytest.raises(ValueError):
        preview_job(p.id, JobModality.IMAGE, "fixture", {"prompt": "x"}, ["assets/a.png"], estimated_cost_usd=2.0)


def test_preview_reuses_identical_collected_job():
    p = _project()
    payload = {"prompt": "decorative", "size": [512, 512]}
    job = preview_job(p.id, JobModality.IMAGE, "fixture", payload, ["assets/a.png"])
    confirm_job(p.id, job.id, f"CONFIRM {job.id} {job.confirmation_code}")
    submit_job(p.id, job.id)
    collect_job(p.id, job.id)
    reused = preview_job(p.id, JobModality.IMAGE, "fixture", payload, ["assets/a.png"])
    assert reused.id == job.id
    assert reused.state.value == "collected"
    fresh = preview_job(p.id, JobModality.IMAGE, "fixture", payload, ["assets/a.png"], reuse_existing=False)
    assert fresh.id != job.id
    assert fresh.state.value == "previewed"


def test_preview_batch_reports_errors_and_reuses():
    p = _project()
    payload = {"prompt": "decorative", "size": [512, 512]}
    first = preview_jobs_batch(p.id, [
        {"modality": "image", "provider": "fixture", "payload": payload, "outputs": ["assets/b1.png"]},
        {"modality": "image", "provider": "fixture", "payload": {"prompt": "x"}, "outputs": ["../escape.png"]},
    ])
    assert first["previewed"] == 1 and first["failed"] == 1 and first["reused"] == 0
    item = first["items"][0]
    confirm_job(p.id, item["job"]["id"], item["confirmation"])
    submit_job(p.id, item["job"]["id"])
    collect_job(p.id, item["job"]["id"])
    second = preview_jobs_batch(p.id, [
        {"modality": "image", "provider": "fixture", "payload": payload, "outputs": ["assets/b1.png"]},
    ])
    assert second["reused"] == 1 and second["previewed"] == 0 and second["items"][0]["confirmation"] is None

def test_paid_provider_zero_cost_warns_and_can_be_required(monkeypatch):
    p = _project()
    payload = {"prompt": "decorative", "size": "1024*1024"}
    job = preview_job(p.id, JobModality.IMAGE, "agentscope", payload, ["assets/paid.png"])
    assert any("estimated_cost_usd is 0" in w for w in job.metadata.get("warnings", []))
    assert job.metadata["cost_basis"] == "estimated"
    monkeypatch.setenv("RV_REQUIRE_COST_ESTIMATE", "1")
    get_settings.cache_clear()
    with pytest.raises(ValueError, match="RV_REQUIRE_COST_ESTIMATE"):
        preview_job(p.id, JobModality.IMAGE, "agentscope", payload, ["assets/paid2.png"])

def test_submit_enforces_global_project_budget(monkeypatch):
    p = _project()
    p.budget_usd = 100.0
    save_project(p)
    monkeypatch.setenv("RV_MAX_PROJECT_USD", "25")
    monkeypatch.setenv("RV_MAX_JOB_USD", "20")
    get_settings.cache_clear()
    jobs = []
    for i in range(3):
        job = preview_job(p.id, JobModality.IMAGE, "fixture", {"prompt": f"p{i}", "size": [256, 256]},
                          [f"assets/budget_{i}.png"], estimated_cost_usd=10.0)
        confirm_job(p.id, job.id, f"CONFIRM {job.id} {job.confirmation_code}")
        jobs.append(job)
    submit_job(p.id, jobs[0].id)
    submit_job(p.id, jobs[1].id)
    with pytest.raises(ValueError, match="project budget"):
        submit_job(p.id, jobs[2].id)


def test_cancel_failure_keeps_provider_task_visible(monkeypatch):
    p = _project()
    job = preview_job(p.id, JobModality.IMAGE, "fixture", {"prompt": "x", "size": [256, 256]}, ["assets/c.png"])
    confirm_job(p.id, job.id, f"CONFIRM {job.id} {job.confirmation_code}")
    submit_job(p.id, job.id)

    class _Adapter:
        def __init__(self, result):
            self.result = result

        def cancel(self, handle):
            if isinstance(self.result, Exception):
                raise self.result
            return self.result

    monkeypatch.setattr("research_visual_mcp.jobs.get_adapter", lambda provider, modality: _Adapter(False))
    kept = cancel_job(p.id, job.id)
    assert kept.state == JobState.RUNNING
    assert kept.metadata["cancel_supported"] is False
    assert any(f["code"] == "cancel_unsupported" for f in audit_jobs(p.id)["findings"])

    monkeypatch.setattr("research_visual_mcp.jobs.get_adapter", lambda provider, modality: _Adapter(RuntimeError("boom")))
    failed = cancel_job(p.id, job.id)
    assert failed.state == JobState.RUNNING
    assert "boom" in failed.metadata["cancel_error"]
    assert any(f["code"] == "cancel_failed" for f in audit_jobs(p.id)["findings"])

    monkeypatch.setattr("research_visual_mcp.jobs.get_adapter", lambda provider, modality: _Adapter(True))
    cancelled = cancel_job(p.id, job.id)
    assert cancelled.state == JobState.CANCELLED


def test_collect_ready_jobs_continues_after_one_failure(monkeypatch):
    p = _project()
    jobs = []
    for i in range(2):
        job = preview_job(p.id, JobModality.IMAGE, "fixture", {"prompt": f"p{i}", "size": [256, 256]},
                          [f"assets/ready_{i}.png"])
        confirm_job(p.id, job.id, f"CONFIRM {job.id} {job.confirmation_code}")
        submit_job(p.id, job.id)
        current = load_job(p.id, job.id)
        current.state = JobState.SUCCEEDED
        save_job(current)
        jobs.append(current)

    real_collect = collect_job

    def _collect(project_id, job_id):
        if job_id == jobs[0].id:
            raise RuntimeError("download failed")
        return real_collect(project_id, job_id)

    monkeypatch.setattr("research_visual_mcp.jobs.collect_job", _collect)
    result = collect_ready_jobs(p.id)
    assert {j["job_id"] for j in result["failed"]} == {jobs[0].id}
    assert {j["job_id"] for j in result["collected"]} == {jobs[1].id}

def test_poll_job_stores_provider_usage_and_actual_cost_stays_none(monkeypatch):
    p = _project()
    job = preview_job(p.id, JobModality.VIDEO, "fixture", {"prompt": "x", "duration": 1}, ["assets/v.mp4"])
    confirm_job(p.id, job.id, f"CONFIRM {job.id} {job.confirmation_code}")
    submit_job(p.id, job.id)
    usage = {"duration": 1.0, "video_count": 1}

    class _Adapter:
        def poll(self, handle):
            return ProviderStatus(state="succeeded", detail="done", outputs=[], usage=usage)

    monkeypatch.setattr("research_visual_mcp.jobs.get_adapter", lambda provider, modality: _Adapter())
    polled = poll_job(p.id, job.id)
    assert polled.metadata["provider_usage"] == usage
    assert polled.actual_cost_usd is None
