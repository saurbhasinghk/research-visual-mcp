#!/usr/bin/env python3
"""Generate real AgentScope demos for research-visual-mcp.

- qwen-image-3.0: text-to-image only (no upload endpoint).
- wan3.0-video-prime: text-to-video, or reference_image using the OSS URL returned by qwen-image.
- Local files are never uploaded to AgentScope.

Usage:
  python examples/live_agentscope/run_live_demos.py
  python examples/live_agentscope/run_live_demos.py --reuse-existing
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit, urlunsplit

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
RUNTIME = ROOT / "runtime" / "live_agentscope"
EXPORT = ROOT / "examples" / "live_agentscope"

IMAGE_JOBS = [
    {
        "id": "qwen_concept_cover",
        "prompt": "Abstract conceptual cover for a scientific workshop on machine learning for molecular discovery, luminous blue and teal particles forming an elegant neural-network-like flow, dark navy background, premium editorial design, no text, no letters, no logos, no charts, no fake data, decorative conceptual only",
        "size": "1920*1080",
        "seed": 20261216,
    },
    {
        "id": "qwen_lab_cover",
        "prompt": "Cinematic wide shot of an empty modern research laboratory at dawn, glass benches and microscopes, cool blue morning light with subtle teal highlights, shallow depth of field, premium editorial photography, no people, no text, no logos, no charts, no fake data",
        "size": "1920*1080",
        "seed": 20261217,
    },
    {
        "id": "qwen_social_bg",
        "prompt": "Vertical abstract science background for a research short video, dark navy space with flowing blue and teal particle waves and a small warm orange accent, elegant depth, clean center area for later captions, no text, no letters, no logos, no charts, no fake data, decorative conceptual only",
        "size": "1080*1920",
        "seed": 20261218,
    },
]

VIDEO_JOBS = [
    {
        "id": "wan3_neural_t2v",
        "prompt": "Slow cinematic push through a luminous abstract neural network made of blue and teal particles, connections gently pulsing, dark navy depth, elegant scientific atmosphere, no text, no logos, no charts, no fake data, decorative conceptual only",
        "duration": 5,
        "aspect_ratio": "16:9",
        "reference": None,
        "seed": 20261216,
    },
    {
        "id": "wan3_lab_i2v",
        "prompt": "Use Image 1 as the exact starting frame. The camera slowly dollies forward between the laboratory benches, microscope glass catches a soft morning highlight, subtle depth parallax, stable architecture, no people, no text, no logos, no charts, no fake data. End on a calm wide view of the same laboratory.",
        "duration": 5,
        "aspect_ratio": "16:9",
        "reference": "qwen_lab_cover",
        "seed": 20261217,
    },
    {
        "id": "wan3_social_t2v",
        "prompt": "Vertical slow upward move through flowing blue and teal particle waves in dark navy space, a small warm orange light drifting in the lower third, clean center for later captions, elegant scientific mood, no text, no logos, no charts, no fake data, decorative conceptual only",
        "duration": 5,
        "aspect_ratio": "9:16",
        "reference": None,
        "seed": 20261218,
    },
]


def _redact_url(url: str) -> str:
    parts = urlsplit(url)
    return urlunsplit((parts.scheme, parts.netloc, parts.path, "", ""))


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--reuse-existing", action="store_true", help="reuse an existing project/job when output already exists")
    args = parser.parse_args()
    load_dotenv(os.getenv("MEDIA_API_ENV", r"C:/Users/admin/.gemini/config/media_api.env"))
    os.environ.setdefault("RV_ROOT", str(RUNTIME))

    from research_visual_mcp.jobs import collect_job, confirm_job, poll_job, preview_job, submit_job
    from research_visual_mcp.models import JobModality, Project, Workflow
    from research_visual_mcp.qc.images import check_image
    from research_visual_mcp.qc.video import check_video
    from research_visual_mcp.store import list_jobs, load_project, new_id, save_project

    project_file = RUNTIME / "project.json"
    if args.reuse_existing and project_file.exists():
        project = load_project(json.loads(project_file.read_text(encoding="utf-8"))["id"])
    else:
        project = Project(id=new_id("prj"), name="AgentScope live demos", workflow=Workflow.PAPER_EXPLAINER,
                          duration=30, aspect_ratio="16:9", budget_usd=50,
                          metadata={"purpose": "real qwen-image-3.0 + wan3.0-video-prime demos"})
        save_project(project)
    project_file.write_text(project.model_dump_json(indent=2), encoding="utf-8")

    records: dict[str, dict[str, Any]] = {}
    ref_urls: dict[str, list[str]] = {}

    def run_job(job_id: str, modality: JobModality, payload: dict, output_rel: str) -> dict:
        existing = None
        if args.reuse_existing:
            for job in list_jobs(project.id):
                if job.metadata.get("demo_id") == job_id and job.state.value == "collected":
                    existing = job
                    break
        if existing:
            job = existing
        else:
            job = preview_job(project.id, modality, "agentscope", payload, [output_rel],
                              estimated_cost_usd=0.0, metadata={"demo_id": job_id})
            confirm_job(project.id, job.id, f"CONFIRM {job.id} {job.confirmation_code}")
            submit_job(project.id, job.id)
            deadline = time.time() + 900
            while time.time() < deadline:
                job = poll_job(project.id, job.id)
                if job.state.value in {"succeeded", "failed", "collected"}:
                    break
                time.sleep(5)
            if job.state.value == "succeeded":
                job = collect_job(project.id, job.id)
        if job.state.value != "collected":
            raise RuntimeError(f"{job_id} failed: {job.error or job.state.value}")
        local = ROOT / "runtime" / "live_agentscope" / "projects" / project.id / output_rel
        urls = job.metadata.get("provider_status", {}).get("outputs", [])
        return {"job": job, "path": local, "urls": urls}

    for spec in IMAGE_JOBS:
        print(f"[image] {spec['id']}")
        payload = {"prompt": spec["prompt"], "model": "qwen-image-3.0", "size": spec["size"],
                   "seed": spec["seed"], "prompt_extend": False}
        rec = run_job(spec["id"], JobModality.IMAGE, payload, f"assets/{spec['id']}.png")
        ref_urls[spec["id"]] = rec["urls"]
        records[spec["id"]] = {"kind": "image", "spec": spec, "path": rec["path"],
                               "urls": [_redact_url(u) for u in rec["urls"]], "job_id": rec["job"].id}

    for spec in VIDEO_JOBS:
        print(f"[video] {spec['id']}")
        media = []
        if spec["reference"]:
            # The signed URL is used only in memory; never written to demo notes.
            ref_url = ref_urls[spec["reference"]][0]
            media = [{"type": "reference_image", "url": ref_url}]
        payload = {"prompt": spec["prompt"], "model": "wan3.0-video-prime", "duration": spec["duration"],
                   "resolution": "480P", "aspect_ratio": spec["aspect_ratio"], "audio": False,
                   "prompt_extend": False, "seed": spec["seed"], "media": media}
        rec = run_job(spec["id"], JobModality.VIDEO, payload, f"assets/{spec['id']}.mp4")
        records[spec["id"]] = {"kind": "video", "spec": spec, "path": rec["path"],
                               "urls": [_redact_url(u) for u in rec["urls"]], "job_id": rec["job"].id}

    EXPORT.mkdir(parents=True, exist_ok=True)
    qc = {}
    files = []
    for demo_id, rec in records.items():
        src = Path(rec["path"])
        dest = EXPORT / src.name
        shutil.copy2(src, dest)
        rec["export_path"] = dest
        if rec["kind"] == "image":
            qc[demo_id] = check_image(dest)
        else:
            qc[demo_id] = check_video(dest, expected_duration=rec["spec"]["duration"])
        files.append({"path": dest.name, "bytes": dest.stat().st_size, "sha256": _sha256(dest),
                      "kind": rec["kind"], "model": "qwen-image-3.0" if rec["kind"] == "image" else "wan3.0-video-prime",
                      "qc_passed": qc[demo_id]["passed"]})

    (EXPORT / "qc_report.json").write_text(json.dumps(qc, ensure_ascii=False, indent=2), encoding="utf-8")
    manifest = {"project_id": project.id, "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                "provider": "AgentScope", "upload_endpoint_used": False, "files": files,
                "note": "Signed OSS URLs are intentionally redacted. No local file was uploaded to AgentScope."}
    (EXPORT / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    lines = ["# AgentScope live demos", "",
             "真实调用 AgentScope 网关生成；**没有调用上传接口**。", "",
             "| Demo | Model | 规格 | 文件 | QC |", "|---|---|---|---|---|"]
    for demo_id, rec in records.items():
        spec = rec["spec"]
        size = spec.get("size") or f"{spec.get('duration')}s {spec.get('aspect_ratio')} 480P"
        lines.append(f"| {demo_id} | {'qwen-image-3.0' if rec['kind']=='image' else 'wan3.0-video-prime'} | {size} | `{Path(rec['export_path']).name}` | {'✅' if qc[demo_id]['passed'] else '⚠️'} |")
    lines += ["", "## Prompts", ""]
    for demo_id, rec in records.items():
        lines += [f"### {demo_id}", "", f"```text\n{rec['spec']['prompt']}\n```", "",
                  f"- seed: `{rec['spec']['seed']}`",
                  f"- reference: `{rec['spec'].get('reference') or 'none'}`",
                  f"- source URL (redacted): `{rec['urls'][0] if rec['urls'] else 'n/a'}`", ""]
    lines += ["## AI disclosure", "",
              ("All images and clips are decorative/conceptual scientific visuals. They contain no real experimental data, "
               "no citations and no fabricated charts. Do not present them as empirical evidence."), ""]
    (EXPORT / "DEMO_NOTES.md").write_text("\n".join(lines), encoding="utf-8")
    print("done:", EXPORT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
