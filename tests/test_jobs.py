from __future__ import annotations

import pytest

from research_visual_mcp.config import get_settings
from research_visual_mcp.jobs import collect_job, confirm_job, preview_job, preview_jobs_batch, submit_job
from research_visual_mcp.models import JobModality, Project, Workflow
from research_visual_mcp.store import new_id, save_project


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
    monkeypatch.setenv("RV_REQUIRE_COST_ESTIMATE", "1")
    get_settings.cache_clear()
    with pytest.raises(ValueError, match="RV_REQUIRE_COST_ESTIMATE"):
        preview_job(p.id, JobModality.IMAGE, "agentscope", payload, ["assets/paid2.png"])
