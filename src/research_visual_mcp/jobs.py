"""Paid-job safety gate: preview -> confirm -> submit -> poll -> collect -> audit."""
from __future__ import annotations

import secrets
import shutil
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .config import get_settings
from .models import Job, JobModality, JobState
from .providers.base import get_adapter
from .store import (
    append_log,
    canonical_fingerprint,
    load_job,
    load_project,
    new_id,
    project_dir,
    project_spent_usd,
    save_job,
    sha256_file,
)


def _validate_outputs(outputs: list[str]) -> list[str]:
    if not outputs:
        raise ValueError("at least one output path is required")
    clean = []
    for rel in outputs:
        p = Path(rel)
        if p.is_absolute() or ".." in p.parts or not p.parts:
            raise ValueError(f"unsafe output path: {rel}")
        clean.append(p.as_posix())
    return clean


def _reusable_job(project_id: str, fingerprint: str) -> Job | None:
    from .store import list_jobs
    pdir = project_dir(project_id)
    for existing in list_jobs(project_id):
        if existing.fingerprint != fingerprint or existing.state != JobState.COLLECTED:
            continue
        collected = existing.metadata.get("collected_files", [])
        if not collected:
            continue
        intact = True
        for item in collected:
            path = pdir / item["path"]
            if not path.exists() or sha256_file(path) != item.get("sha256"):
                intact = False
                break
        if intact:
            return existing
    return None


def preview_job(
    project_id: str,
    modality: JobModality,
    provider: str,
    payload: dict[str, Any],
    outputs: list[str],
    estimated_cost_usd: float = 0.0,
    metadata: dict[str, Any] | None = None,
    reuse_existing: bool = True,
) -> Job:
    project = load_project(project_id)
    settings = get_settings()
    outputs = _validate_outputs(outputs)
    cost = max(0.0, float(estimated_cost_usd))
    adapter = get_adapter(provider, modality)
    cost = max(cost, float(adapter.estimate_cost(modality, payload)))
    if cost > settings.max_job_usd:
        raise ValueError(f"estimated cost ${cost:.2f} exceeds per-job limit ${settings.max_job_usd:.2f}")
    if project_spent_usd(project_id) + cost > min(project.budget_usd, settings.max_project_usd):
        raise ValueError("project budget would be exceeded")
    warnings: list[str] = []
    if provider not in {"fixture", "local"} and cost <= 0:
        if settings.require_cost_estimate:
            raise ValueError(
                f"estimated_cost_usd is required for paid provider '{provider}' when RV_REQUIRE_COST_ESTIMATE=1"
            )
        warnings.append(
            f"estimated_cost_usd is 0 for paid provider '{provider}'; the budget gate cannot cap this job"
        )
    fingerprint = canonical_fingerprint({"modality": modality.value, "provider": provider, "payload": payload, "outputs": outputs})
    if reuse_existing:
        existing = _reusable_job(project_id, fingerprint)
        if existing is not None:
            append_log("job_preview_reused", project_id=project_id, job_id=existing.id)
            return existing
    meta = dict(metadata or {})
    meta.setdefault("cost_basis", "estimated")
    if warnings:
        existing_warnings = list(meta.get("warnings", []))
        meta["warnings"] = existing_warnings + [w for w in warnings if w not in existing_warnings]
    job = Job(
        id=new_id("job"),
        project_id=project_id,
        modality=modality,
        provider=provider,
        payload=payload,
        outputs=outputs,
        fingerprint=fingerprint,
        confirmation_code=secrets.token_hex(3).upper(),
        estimated_cost_usd=cost,
        metadata=meta,
    )
    save_job(job)
    append_log("job_previewed", project_id=project_id, job_id=job.id, modality=modality.value,
               provider=provider, estimated_cost_usd=cost)
    return job



def preview_jobs_batch(project_id: str, specs: list[dict[str, Any]], reuse_existing: bool = True) -> dict[str, Any]:
    """Preview several media jobs without calling any provider.

    Each item may contain modality, provider, payload, outputs, estimated_cost_usd and metadata.
    Failures are reported per item and never stop the rest of the batch; no paid job is submitted.
    """
    if not specs:
        raise ValueError("at least one job spec is required")
    items: list[dict[str, Any]] = []
    for index, spec in enumerate(specs, 1):
        try:
            if not isinstance(spec, dict):
                raise TypeError("job spec must be an object")
            job = preview_job(
                project_id,
                JobModality(spec.get("modality", "image")),
                str(spec.get("provider", "agentscope")),
                dict(spec.get("payload") or {}),
                list(spec.get("outputs") or []),
                estimated_cost_usd=float(spec.get("estimated_cost_usd", 0.0)),
                metadata=spec.get("metadata"),
                reuse_existing=reuse_existing,
            )
            reused = job.state == JobState.COLLECTED
            items.append({
                "index": index, "ok": True, "reused": reused,
                "job": job.model_dump(mode="json"),
                "confirmation": None if reused else f"CONFIRM {job.id} {job.confirmation_code}",
            })
        except Exception as exc:  # noqa: BLE001 - batch preview reports per-item failures
            items.append({"index": index, "ok": False, "error": f"{type(exc).__name__}: {exc}"})
    return {
        "project_id": project_id, "total": len(specs),
        "previewed": sum(1 for item in items if item.get("ok") and not item.get("reused")),
        "reused": sum(1 for item in items if item.get("reused")),
        "failed": sum(1 for item in items if not item.get("ok")),
        "items": items,
    }


def confirm_job(project_id: str, job_id: str, confirmation: str) -> Job:
    job = load_job(project_id, job_id)
    if job.state != JobState.PREVIEWED:
        raise ValueError(f"job is not previewed (state={job.state.value})")
    parts = confirmation.strip().split()
    if len(parts) == 3:
        prefix, jid, code = parts
        if prefix.upper() != "CONFIRM" or jid != job.id:
            raise ValueError("confirmation does not name this job")
    elif len(parts) == 1:
        code = parts[0]
    else:
        raise ValueError("confirmation must be 'CONFIRM <job_id> <code>' or '<code>'")
    if not job.confirmation_code or code.upper() != job.confirmation_code.upper():
        raise ValueError("invalid confirmation code")
    current = canonical_fingerprint({"modality": job.modality.value, "provider": job.provider,
                                     "payload": job.payload, "outputs": job.outputs})
    if current != job.fingerprint:
        raise ValueError("job changed after preview; preview again")
    job.state = JobState.CONFIRMED
    job.confirmed_fingerprint = job.fingerprint
    job.confirmation_code = None
    save_job(job)
    append_log("job_confirmed", project_id=project_id, job_id=job.id)
    return job


def submit_job(project_id: str, job_id: str) -> Job:
    job = load_job(project_id, job_id)
    if job.state != JobState.CONFIRMED:
        raise ValueError(f"job requires a fresh confirmation (state={job.state.value})")
    if not job.confirmed_fingerprint or job.confirmed_fingerprint != job.fingerprint:
        raise ValueError("confirmation fingerprint mismatch")
    project = load_project(project_id)
    settings = get_settings()
    budget_limit = min(project.budget_usd, settings.max_project_usd)
    if project_spent_usd(project_id) + job.estimated_cost_usd > budget_limit + 1e-9:
        raise ValueError(
            f"project budget would be exceeded (limit=${budget_limit:.2f}, "
            f"already=${project_spent_usd(project_id):.2f}, job=${job.estimated_cost_usd:.2f})"
        )
    adapter = get_adapter(job.provider, job.modality)
    job.state = JobState.RUNNING
    job.attempt += 1
    job.spent_usd = round(job.spent_usd + job.estimated_cost_usd, 6)
    save_job(job)
    append_log("job_submitting", project_id=project_id, job_id=job.id, attempt=job.attempt)
    try:
        handle = adapter.submit(job, project_dir(project_id))
    except Exception as exc:
        job.state = JobState.FAILED
        job.error = f"{type(exc).__name__}: {exc}"
        save_job(job)
        append_log("job_submit_failed", project_id=project_id, job_id=job.id, error=job.error)
        raise
    job.provider_handle = handle
    save_job(job)
    append_log("job_submitted", project_id=project_id, job_id=job.id, provider_handle=handle)
    return job


def poll_job(project_id: str, job_id: str) -> Job:
    job = load_job(project_id, job_id)
    if job.state != JobState.RUNNING or not job.provider_handle:
        return job
    adapter = get_adapter(job.provider, job.modality)
    try:
        status = adapter.poll(job.provider_handle)
    except Exception as exc:  # noqa: BLE001 - provider errors are recorded on the job
        job.state = JobState.FAILED
        job.error = f"{type(exc).__name__}: {exc}"
        save_job(job)
        return job
    if status.state == "succeeded":
        job.state = JobState.SUCCEEDED
    elif status.state in {"failed", "cancelled", "expired"}:
        job.state = JobState.FAILED
        job.error = status.detail or status.state
    job.metadata["provider_status"] = {"state": status.state, "detail": status.detail,
                                       "outputs": status.outputs, "retryable": status.retryable}
    if status.usage is not None:
        job.metadata["provider_usage"] = status.usage
    save_job(job)
    return job


def collect_job(project_id: str, job_id: str) -> Job:
    job = poll_job(project_id, job_id)
    if job.state == JobState.RUNNING:
        return job
    if job.state != JobState.SUCCEEDED:
        raise ValueError(f"job is not ready to collect (state={job.state.value})")
    if not job.provider_handle:
        raise ValueError("job has no provider handle")
    adapter = get_adapter(job.provider, job.modality)
    pdir = project_dir(project_id)
    download_dir = pdir / "assets" / job.id
    files = adapter.download(job.provider_handle, download_dir)
    if len(files) != len(job.outputs):
        raise ValueError(f"provider returned {len(files)} files, expected {len(job.outputs)}")
    manifest = []
    for rel, src in zip(job.outputs, files):
        src = Path(src)
        dst = pdir / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        if src.resolve() != dst.resolve():
            shutil.copy2(src, dst)
        manifest.append({"path": rel, "bytes": dst.stat().st_size, "sha256": sha256_file(dst)})
    job.state = JobState.COLLECTED
    job.metadata["collected_files"] = manifest
    save_job(job)
    append_log("job_collected", project_id=project_id, job_id=job.id, files=manifest)
    return job


def cancel_job(project_id: str, job_id: str) -> Job:
    job = load_job(project_id, job_id)
    if job.state not in {JobState.RUNNING, JobState.CONFIRMED}:
        return job
    if job.provider_handle:
        try:
            cancelled = bool(get_adapter(job.provider, job.modality).cancel(job.provider_handle))
        except Exception as exc:  # noqa: BLE001 - keep the provider task visible when cancellation fails
            job.metadata["cancel_error"] = f"{type(exc).__name__}: {exc}"
            job.metadata["cancel_requested"] = True
            save_job(job)
            append_log("job_cancel_failed", project_id=project_id, job_id=job.id, error=job.metadata["cancel_error"])
            return job
        if not cancelled:
            job.metadata["cancel_supported"] = False
            job.metadata["cancel_requested"] = True
            save_job(job)
            append_log("job_cancel_unsupported", project_id=project_id, job_id=job.id,
                       detail="provider did not confirm cancellation; task remains active")
            return job
    job.state = JobState.CANCELLED
    job.metadata["cancelled_at"] = datetime.now(UTC).isoformat(timespec="seconds")
    save_job(job)
    append_log("job_cancelled", project_id=project_id, job_id=job.id)
    return job


def audit_jobs(project_id: str) -> dict[str, Any]:
    from .store import list_jobs
    findings = []
    for job in list_jobs(project_id):
        if job.state == JobState.RUNNING and job.provider_handle:
            if job.metadata.get("cancel_error"):
                code, action = "cancel_failed", "review provider state and poll/collect; do not assume cancellation succeeded"
            elif job.metadata.get("cancel_supported") is False:
                code, action = "cancel_unsupported", "provider cancellation unavailable; poll/collect or wait for completion; do not resubmit"
            else:
                code, action = "orphaned_provider_job", "collect_before_retry"
            findings.append({"job_id": job.id, "code": code, "action": action,
                             "detail": job.metadata.get("cancel_error") or "poll/collect the existing provider task; do not resubmit"})
        elif job.state == JobState.FAILED:
            findings.append({"job_id": job.id, "code": "failed_job",
                             "action": "preview_and_confirm_again_if_retryable", "detail": job.error or "failed"})
        elif job.state == JobState.COLLECTED:
            for item in job.metadata.get("collected_files", []):
                path = project_dir(project_id) / item["path"]
                if not path.exists() or sha256_file(path) != item["sha256"]:
                    findings.append({"job_id": job.id, "code": "output_drift", "action": "review_current_bytes",
                                     "detail": item["path"]})
    return {"project_id": project_id, "spent_usd": project_spent_usd(project_id),
            "cost_basis": "estimated", "findings": findings}


def collect_ready_jobs(project_id: str) -> dict[str, Any]:
    """Poll running jobs and collect every job that is already succeeded; never resubmits."""
    from .store import list_jobs
    collected = []
    failed = []
    pending = []
    for job in list_jobs(project_id):
        try:
            if job.state in {JobState.RUNNING}:
                job = poll_job(project_id, job.id)
            if job.state == JobState.SUCCEEDED:
                job = collect_job(project_id, job.id)
        except Exception as exc:  # noqa: BLE001 - one bad download must not abort the whole batch
            failed.append({"job_id": job.id, "error": f"{type(exc).__name__}: {exc}", "stage": "collect"})
            continue
        if job.state == JobState.COLLECTED:
            collected.append({"job_id": job.id, "outputs": job.outputs})
        elif job.state == JobState.FAILED:
            failed.append({"job_id": job.id, "error": job.error})
        elif job.state == JobState.RUNNING:
            pending.append({"job_id": job.id})
    return {"project_id": project_id, "collected": collected, "failed": failed, "pending": pending}
