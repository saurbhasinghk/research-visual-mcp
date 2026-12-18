"""MCP server entry point and tool surface for research-visual-mcp."""
from __future__ import annotations

import argparse
import logging
import secrets
from pathlib import Path
from typing import Any

from mcp.server.fastmcp import FastMCP

from . import __version__
from .config import get_settings
from .editing import create_demo, update_claim, update_scene
from .export import export_project
from .ingest.evidence import ingest_sources, rebuild_evidence
from .jobs import (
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
from .models import JobModality
from .qc import qc_project
from .render.assemble import render_scene_preview
from .render.diagrams import render_diagram
from .store import (
    list_jobs,
    list_projects,
    load_evidence,
    load_job,
    load_project,
    load_storyboard,
    new_id,
    project_dir,
    save_storyboard,
)
from .storyboard import create_storyboard, validate_storyboard

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger("research-visual-mcp")


class BearerTokenMiddleware:
    """ASGI middleware enforcing Authorization: Bearer <token> for Streamable HTTP."""

    def __init__(self, app: Any, token: str) -> None:
        self.app = app
        self.token = token

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return
        raw_headers = {
            k.decode("latin-1").lower(): v.decode("latin-1")
            for k, v in scope.get("headers", [])
        }
        auth = raw_headers.get("authorization", "")
        scheme, _, value = auth.partition(" ")
        if scheme.lower() != "bearer" or not secrets.compare_digest(value.strip(), self.token):
            body = b'{"error":"unauthorized","detail":"missing or invalid bearer token"}'
            await send({
                "type": "http.response.start", "status": 401,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"content-length", str(len(body)).encode("ascii")),
                    (b"www-authenticate", b"Bearer"),
                ],
            })
            await send({"type": "http.response.body", "body": body})
            return
        await self.app(scope, receive, send)

mcp = FastMCP(
    "research-visual-mcp",
    instructions=(
        "Evidence-locked research visual production. Always ingest sources and build evidence before storyboarding. "
        "Never use generative AI to invent data figures, citations, numbers or units. Paid jobs require preview and "
        "explicit confirmation; collect existing provider tasks instead of resubmitting after interruption."
    ),
    host=get_settings().http_host,
    port=get_settings().http_port,
)


def _dump(model: Any) -> dict:
    return model.model_dump(mode="json") if hasattr(model, "model_dump") else model


@mcp.tool()
def rv_init_project(
    name: str,
    workflow: str,
    audience: str = "researchers",
    platform: str = "web",
    duration: float = 90,
    aspect_ratio: str = "16:9",
    style_refs: list[str] | None = None,
    budget_usd: float = 25.0,
    providers: dict[str, str] | None = None,
    language: str = "zh-CN",
) -> dict:
    """Create a research-visual project. workflow: paper_explainer | graphical_abstract | talk_visuals | social_science."""
    from .models import Project, Workflow
    project = Project(
        id=new_id("prj"), name=name, workflow=Workflow(workflow), audience=audience,
        platform=platform, duration=duration, aspect_ratio=aspect_ratio,
        style_refs=style_refs or [], budget_usd=budget_usd,
        providers=providers or get_settings().default_providers,
        metadata={"language": language},
    )
    from .store import save_project
    save_project(project)
    return _dump(project)


@mcp.tool()
def rv_list_projects() -> dict:
    """List all local research-visual projects."""
    return {"projects": [_dump(p) for p in list_projects()]}


@mcp.tool()
def rv_get_project(project_id: str) -> dict:
    """Return project metadata, evidence and storyboard."""
    project = load_project(project_id)
    return {"project": _dump(project), "evidence": _dump(load_evidence(project_id)),
            "storyboard": _dump(load_storyboard(project_id)) if load_storyboard(project_id) else None}


@mcp.tool()
def rv_ingest_sources(
    project_id: str,
    sources: list[dict[str, Any]],
    allow_paid: bool = False,
    max_claims: int = 16,
) -> dict:
    """Ingest file/text/doi/url/bohr_pdf sources into an evidence ledger.

    Source examples:
      {"type":"file","path":"/abs/paper.pdf","license":"CC-BY"}
      {"type":"text","title":"Lab notes","content":"..."}
      {"type":"doi","value":"10.1038/..."}
      {"type":"url","value":"https://..."}
      {"type":"paper_ready","path":"/abs/paper-ready-out/results.json"}  # bring in paper-ready stats + figure
      {"type":"bohr_pdf","path":"/abs/paper.pdf"}  # requires allow_paid=true
    """
    ledger = ingest_sources(project_id, sources, allow_paid=allow_paid, max_claims=max_claims)
    return {"project_id": project_id, "sources": len(ledger.sources), "claims": len(ledger.claims),
            "figures": len(ledger.figures), "evidence": _dump(ledger)}


@mcp.tool()
def rv_build_evidence(project_id: str, max_claims: int = 16) -> dict:
    """Rebuild the evidence ledger from stored source texts and return the summary."""
    return rebuild_evidence(project_id, max_claims=max_claims)


@mcp.tool()
def rv_list_jobs(project_id: str) -> dict:
    """List media jobs for a project with state, provider, outputs and errors."""
    return {"project_id": project_id, "jobs": [
        {"id": j.id, "modality": j.modality.value, "provider": j.provider, "state": j.state.value,
         "attempt": j.attempt, "estimated_cost_usd": j.estimated_cost_usd, "spent_usd": j.spent_usd,
         "actual_cost_usd": j.actual_cost_usd,
         "outputs": j.outputs, "error": j.error, "demo_id": j.metadata.get("demo_id")}
        for j in list_jobs(project_id)
    ]}


@mcp.tool()
def rv_doctor() -> dict:
    """Check local runtime: Python, ffmpeg/ffprobe, writable RV_ROOT, optional API keys and Bohrium CLI."""
    import importlib.metadata
    import os
    import platform
    import shutil
    import sys

    checks: list[dict[str, Any]] = []

    def add(name: str, ok: bool, detail: str, required: bool = True) -> None:
        checks.append({"name": name, "pass": bool(ok), "detail": detail, "required": required})

    add("python", sys.version_info >= (3, 11), platform.python_version())
    for binary in ("ffmpeg", "ffprobe"):
        path = shutil.which(binary)
        add(binary, bool(path), path or "not found on PATH")
    settings = get_settings()
    try:
        settings.root.mkdir(parents=True, exist_ok=True)
        probe = settings.root / ".write-test"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        add("rv_root_writable", True, str(settings.root))
    except Exception as exc:  # noqa: BLE001 - diagnostic reports the failure
        add("rv_root_writable", False, str(exc))
    gateway_key = (os.getenv("GATEWAY_API_KEY", "").strip() or os.getenv("AGENTSCOPE_API_KEY", "").strip()
                   or os.getenv("WAN3_API_KEY", "").strip())
    add("GATEWAY_API_KEY", bool(gateway_key), "set (generic or compatible alias)" if gateway_key else "not set",
        required=False)
    for env_name in ("GATEWAY_MEDIA_BASE_URL", "GATEWAY_CHAT_BASE_URL"):
        add(env_name, bool(os.getenv(env_name)), "set" if os.getenv(env_name) else "not set (default/fallback)",
            required=False)
    add("SHYFAI_API_KEY", bool(os.getenv("SHYFAI_API_KEY")), "set" if os.getenv("SHYFAI_API_KEY") else "not set",
        required=False)
    bohr_path = shutil.which(settings.bohr_bin) or shutil.which("bohr")
    add("bohr_cli", bool(bohr_path), bohr_path or "not found (optional)", required=False)
    try:
        version = importlib.metadata.version("research-visual-mcp")
    except Exception:  # noqa: BLE001 - running from source tree
        version = __version__
    add("package", True, version)
    return {"ok": all(c["pass"] for c in checks if c["required"]), "version": version, "checks": checks}


@mcp.tool()
def rv_create_demo(workflow: str = "paper_explainer", name: str | None = None) -> dict:
    """Create a local synthetic demo project (evidence + storyboard) for onboarding."""
    return create_demo(workflow, name=name)


@mcp.tool()
def rv_update_claim(project_id: str, claim_id: str, updates: dict[str, Any]) -> dict:
    """Update editable claim fields: text, quote, locator, confidence, caveats, source_ids."""
    return update_claim(project_id, claim_id, updates)


@mcp.tool()
def rv_update_scene(project_id: str, scene_id: str, patch: dict[str, Any]) -> dict:
    """Patch one storyboard scene (narration, on_screen_text, duration, claim_ids, visual fields, etc.)."""
    return update_scene(project_id, scene_id, patch)


@mcp.tool()
def rv_create_storyboard(
    project_id: str,
    scenes: list[dict[str, Any]] | None = None,
    instruction: str = "",
    max_claims: int = 6,
) -> dict:
    """Create a deterministic draft storyboard, or validate and save explicit scenes supplied by the caller."""
    board = create_storyboard(project_id, scenes=scenes, instruction=instruction, max_claims=max_claims)
    save_storyboard(project_id, board)
    return {"storyboard": _dump(board), "validation": validate_storyboard(project_id, board)}


@mcp.tool()
def rv_validate_storyboard(project_id: str) -> dict:
    """Validate claim coverage, citations, numbers/units, figure references, AI-broll policy, timing and aspect ratio."""
    board = load_storyboard(project_id)
    if not board:
        raise ValueError("project has no storyboard")
    return validate_storyboard(project_id, board)


@mcp.tool()
def rv_render_diagram(project_id: str, payload: dict[str, Any], output: str = "assets/diagram.png") -> dict:
    """Render a deterministic diagram locally. kind: bar | line | scatter | flowchart | text_card."""
    rel = Path(output)
    if rel.is_absolute() or ".." in rel.parts:
        raise ValueError("output must be a safe project-relative path")
    dest = project_dir(project_id) / rel
    render_diagram(payload, dest)
    return {"project_id": project_id, "path": str(dest)}


@mcp.tool()
def rv_render_scene(project_id: str, scene_id: str, as_video: bool = False) -> dict:
    """Render one storyboard scene to a preview PNG or MP4 without exporting the full project."""
    return render_scene_preview(project_id, scene_id, as_video=as_video)


@mcp.tool()
def rv_preview_job(
    project_id: str,
    modality: str,
    provider: str,
    payload: dict[str, Any],
    outputs: list[str],
    estimated_cost_usd: float = 0.0,
    metadata: dict[str, Any] | None = None,
    reuse_existing: bool = True,
) -> dict:
    """Preview a media job without calling a provider. Returns a one-time confirmation code.

    If an identical collected job with intact outputs exists, it is reused and no new
    confirmation is issued. Pass reuse_existing=false to force a fresh preview.
    """
    job = preview_job(project_id, JobModality(modality), provider, payload, outputs,
                      estimated_cost_usd=estimated_cost_usd, metadata=metadata,
                      reuse_existing=reuse_existing)
    if job.state.value == "collected":
        return {"job": _dump(job), "reused": True, "confirmation": None,
                "note": "Identical collected job found with intact outputs; no new paid job is needed."}
    return {"job": _dump(job), "reused": False, "confirmation": f"CONFIRM {job.id} {job.confirmation_code}",
            "note": "No provider call has been made. Review the full preview before confirming."}


@mcp.tool()
def rv_preview_batch(
    project_id: str,
    specs: list[dict[str, Any]],
    reuse_existing: bool = True,
) -> dict:
    """Preview multiple media jobs in one call without invoking any provider.

    Each spec: {modality, provider, payload, outputs, estimated_cost_usd?, metadata?}.
    Returns per-item confirmation strings (or reuse/error status); failed items do not abort the batch.
    """
    return preview_jobs_batch(project_id, specs, reuse_existing=reuse_existing)


@mcp.tool()
def rv_confirm_job(project_id: str, job_id: str, confirmation: str) -> dict:
    """Confirm the exact previewed job. Any payload/output/provider change invalidates this confirmation."""
    return _dump(confirm_job(project_id, job_id, confirmation))


@mcp.tool()
def rv_run_job(project_id: str, job_id: str) -> dict:
    """Submit a confirmed job. The confirmation is consumed once; retries require a new preview and confirmation."""
    return _dump(submit_job(project_id, job_id))


@mcp.tool()
def rv_job_status(project_id: str, job_id: str) -> dict:
    """Poll an existing provider task without resubmitting it."""
    return _dump(poll_job(project_id, job_id))


@mcp.tool()
def rv_wait_job(project_id: str, job_id: str, timeout_seconds: int = 20,
                poll_interval_seconds: float = 3.0) -> dict:
    """Poll a running job until it leaves running state or the timeout expires (max 55s)."""
    import time
    timeout = max(1, min(int(timeout_seconds), 55))
    interval = max(0.5, min(float(poll_interval_seconds), 10.0))
    deadline = time.time() + timeout
    job = load_job(project_id, job_id)
    while job.state.value == "running" and time.time() < deadline:
        time.sleep(min(interval, max(0.0, deadline - time.time())))
        job = poll_job(project_id, job_id)
    return {"job": _dump(job), "timed_out": job.state.value == "running"}


@mcp.tool()
def rv_job_collect(project_id: str, job_id: str) -> dict:
    """Collect an already-paid completed provider task. Does not resubmit and does not need a new confirmation."""
    return _dump(collect_job(project_id, job_id))


@mcp.tool()
def rv_collect_ready_jobs(project_id: str) -> dict:
    """Poll running jobs and collect every succeeded job in one call; never resubmits."""
    return collect_ready_jobs(project_id)


@mcp.tool()
def rv_job_cancel(project_id: str, job_id: str) -> dict:
    """Cancel a running/confirmed job when the provider supports cancellation."""
    return _dump(cancel_job(project_id, job_id))


@mcp.tool()
def rv_job_audit(project_id: str) -> dict:
    """Audit jobs for orphaned provider handles, retryable failures and output drift."""
    return audit_jobs(project_id)


@mcp.tool()
def rv_qc_project(project_id: str, stage: str = "all") -> dict:
    """Run evidence, image, video and audio QC and save qc/qc_report.json."""
    return _dump(qc_project(project_id, stage=stage))


@mcp.tool()
def rv_export_project(project_id: str, output_dir: str | None = None) -> dict:
    """Export video/visuals, subtitles, citations, QC, source manifest, checksums and AI disclosure."""
    return export_project(project_id, output_dir=output_dir)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="research-visual-mcp")
    parser.add_argument("--version", action="version", version=f"research-visual-mcp {__version__}")
    parser.add_argument("--transport", choices=["stdio", "streamable-http"], default="stdio")
    parser.add_argument("--host", default=get_settings().http_host)
    parser.add_argument("--port", type=int, default=get_settings().http_port)
    args = parser.parse_args(argv)
    loopback = args.host in {"127.0.0.1", "localhost", "::1"}
    if args.transport == "streamable-http" and not loopback:
        logger.warning("HTTP mode on a non-loopback host requires RV_HTTP_TOKEN and/or an authenticated reverse proxy")
    mcp.settings.host = args.host
    mcp.settings.port = args.port
    logger.info("starting research-visual-mcp transport=%s host=%s port=%s", args.transport, args.host, args.port)
    if args.transport == "streamable-http":
        token = get_settings().http_token.strip()
        if not loopback and not token:
            logger.error("refusing to bind non-loopback host %s without RV_HTTP_TOKEN", args.host)
            raise SystemExit(2)
        app = mcp.streamable_http_app()
        if token:
            app = BearerTokenMiddleware(app, token)
            logger.info("HTTP bearer token authentication enabled")
        else:
            logger.info("RV_HTTP_TOKEN not set; loopback HTTP mode has no authentication")
        import uvicorn
        uvicorn.run(app, host=args.host, port=args.port, log_level=mcp.settings.log_level.lower())
        return
    mcp.run(transport=args.transport)


if __name__ == "__main__":
    main()
