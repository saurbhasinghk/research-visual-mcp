#!/usr/bin/env python3
"""Export project deliverables with citations, checksums and AI disclosure."""
from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

from .models import Workflow
from .render.assemble import assemble, render_scene_image
from .store import iter_files, load_evidence, load_project, load_storyboard, project_dir, sha256_file


def export_project(project_id: str, output_dir: str | Path | None = None) -> dict[str, Any]:
    project = load_project(project_id)
    evidence = load_evidence(project_id)
    board = load_storyboard(project_id)
    pdir = project_dir(project_id)
    out = Path(output_dir) if output_dir else pdir / "exports"
    out.mkdir(parents=True, exist_ok=True)

    deliverables = []
    audio_path = project.metadata.get("audio_path")
    if board and project.workflow in {Workflow.PAPER_EXPLAINER, Workflow.SOCIAL_SCIENCE}:
        result = assemble(project_id, out / "final.mp4", audio_path=audio_path)
        deliverables += [result["video"], result["subtitles"], result["citations"]]
    elif board:
        for i, scene in enumerate(board.scenes, 1):
            for ext in ("png", "pdf"):
                dest = out / f"visual_{i:03d}.{ext}"
                render_scene_image(project, scene, dest)
                deliverables.append(str(dest))

    citations = ["# Citations", ""]
    for src in evidence.sources:
        citations.append(f"- **{src.id}** {src.title or src.url or src.path or ''} {src.doi or ''} {src.url or ''}".strip())
    citations_path = out / "CITATIONS.md"
    citations_path.write_text("\n".join(citations) + "\n", encoding="utf-8")
    deliverables.append(str(citations_path))

    ai_scenes = [s.id for s in board.scenes if s.ai_generated] if board else []
    disclosure = out / "AI_DISCLOSURE.md"
    disclosure.write_text(
        "# AI disclosure\n\n"
        f"- Project: {project.name}\n"
        f"- Workflow: {project.workflow.value}\n"
        f"- AI-generated scenes: {', '.join(ai_scenes) if ai_scenes else 'none'}\n"
        "- Generative media is used only for decorative/conceptual B-roll. Scientific data figures, citations, "
        "numbers and units must come from the evidence ledger and are not invented by the image/video model.\n",
        encoding="utf-8",
    )
    deliverables.append(str(disclosure))

    for folder, label in (("project.json", "project"), ("evidence.json", "evidence"), ("storyboard.json", "storyboard")):
        src = pdir / folder
        if src.exists():
            dst = out / folder
            shutil.copy2(src, dst)
            deliverables.append(str(dst))
    qc_src = pdir / "qc" / "qc_report.json"
    if not qc_src.exists():
        from .qc import qc_project
        qc_project(project_id)
    if qc_src.exists():
        shutil.copy2(qc_src, out / "qc_report.json")
        deliverables.append(str(out / "qc_report.json"))

    files = []
    for p in iter_files(out):
        if p.name == "manifest.json":
            continue
        files.append({"path": p.relative_to(out).as_posix(), "bytes": p.stat().st_size, "sha256": sha256_file(p)})
    manifest = {
        "project_id": project.id,
        "name": project.name,
        "workflow": project.workflow.value,
        "aspect_ratio": project.aspect_ratio,
        "sources": [s.model_dump(mode="json") for s in evidence.sources],
        "claims": [c.model_dump(mode="json") for c in evidence.claims],
        "figures": [f.model_dump(mode="json") for f in evidence.figures],
        "ai_generated_scenes": ai_scenes,
        "files": files,
        "deliverables": deliverables,
    }
    import json
    (out / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest
