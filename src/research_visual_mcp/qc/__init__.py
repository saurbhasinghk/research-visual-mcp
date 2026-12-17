"""Project-level QC aggregation."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from ..models import QCReport, VisualType
from ..store import atomic_write_json, load_evidence, load_storyboard, project_dir
from ..storyboard import validate_storyboard
from .images import check_image, contact_sheet
from .video import check_audio, check_video


def qc_project(project_id: str, stage: str = "all") -> QCReport:
    evidence = load_evidence(project_id)
    board = load_storyboard(project_id)
    checks: list[dict[str, Any]] = []
    if board:
        sv = validate_storyboard(project_id, board)
        checks.append({"name": "storyboard_validation", "pass": sv["passed"], "detail": sv})
    else:
        checks.append({"name": "storyboard_present", "pass": False, "detail": "no storyboard"})
    checks.append({"name": "sources_present", "pass": bool(evidence.sources), "detail": f"{len(evidence.sources)} source(s)"})
    checks.append({"name": "claims_present", "pass": bool(evidence.claims), "detail": f"{len(evidence.claims)} claim(s)"})
    for src in evidence.sources:
        if src.type == "file" and src.path:
            checks.append({"name": f"source_file:{src.id}", "pass": Path(src.path).exists(), "detail": src.path})
    image_paths = [f.path for f in evidence.figures if f.path and Path(f.path).exists()]
    for p in image_paths:
        r = check_image(p)
        checks.append({"name": f"image:{Path(p).name}", "pass": r["passed"], "detail": r})
    if image_paths:
        sheet = contact_sheet(image_paths, project_dir(project_id) / "qc" / "contact_sheet.png")
        checks.append({"name": "contact_sheet", "pass": sheet.exists(), "detail": str(sheet)})
    render_dir = project_dir(project_id) / "renders"
    for p in sorted(render_dir.glob("*.mp4")):
        allow_freeze = True
        match = re.search(r"scene_(\d+)\.mp4$", p.name)
        if board and match:
            index = int(match.group(1)) - 1
            if 0 <= index < len(board.scenes):
                allow_freeze = board.scenes[index].visual_type != VisualType.AI_BROLL
        r = check_video(p, allow_freeze=allow_freeze)
        checks.append({"name": f"video:{p.name}", "pass": r["passed"], "detail": r})
    exports = project_dir(project_id) / "exports"
    for p in sorted(exports.glob("*.mp4")):
        r = check_video(p, expected_duration=board.total_duration if board else None)
        checks.append({"name": f"export:{p.name}", "pass": r["passed"], "detail": r})
    for p in sorted(exports.glob("*.mp3")) + sorted(exports.glob("*.wav")):
        r = check_audio(p)
        checks.append({"name": f"audio:{p.name}", "pass": r["passed"], "detail": r})
    passed = all(c["pass"] for c in checks)
    score = sum(1 for c in checks if c["pass"]) / max(1, len(checks))
    report = QCReport(project_id=project_id, stage=stage, passed=passed, score=round(score, 3), checks=checks)
    atomic_write_json(project_dir(project_id) / "qc" / "qc_report.json", report.model_dump(mode="json"))
    return report
