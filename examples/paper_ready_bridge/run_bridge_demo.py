"""One-command bridge demo: paper-ready results.json -> research-visual-mcp graphical abstract.

Usage:
  python examples/paper_ready_bridge/run_bridge_demo.py \
      --results ../paper-ready/examples/demo/out/results.json \
      --out runtime/paper_ready_bridge/export
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Import paper-ready results.json and export a graphical abstract")
    default_results = ROOT.parent / "paper-ready" / "examples" / "demo" / "out" / "results.json"
    parser.add_argument("--results", default=str(default_results), help="path to paper-ready results.json")
    parser.add_argument("--root", default=str(ROOT / "runtime" / "paper_ready_bridge"), help="RV_ROOT for the project store")
    parser.add_argument("--out", default=None, help="export directory (default: <root>/exports)")
    args = parser.parse_args(argv)

    results_path = Path(args.results).expanduser().resolve()
    if not results_path.is_file():
        print(f"error: results.json not found: {results_path}", file=sys.stderr)
        return 2
    root = Path(args.root).expanduser().resolve()
    os.environ["RV_ROOT"] = str(root)

    from research_visual_mcp.config import get_settings

    get_settings.cache_clear()
    from research_visual_mcp.export import export_project
    from research_visual_mcp.ingest.evidence import ingest_sources
    from research_visual_mcp.models import Project, Workflow
    from research_visual_mcp.qc import qc_project
    from research_visual_mcp.store import new_id, save_project, save_storyboard
    from research_visual_mcp.storyboard import create_storyboard, validate_storyboard

    project = Project(
        id=new_id("prj"), name=f"Bridge: {results_path.parent.name}", workflow=Workflow.GRAPHICAL_ABSTRACT,
        duration=5.0, aspect_ratio="16:9", budget_usd=0.0, metadata={"bridge_source": str(results_path)},
    )
    save_project(project)
    ledger = ingest_sources(project.id, [{"type": "paper_ready", "path": str(results_path)}], max_claims=6)
    board = create_storyboard(project.id, max_claims=4)
    save_storyboard(project.id, board)
    validation = validate_storyboard(project.id, board)
    out = Path(args.out).expanduser().resolve() if args.out else root / "exports"
    manifest = export_project(project.id, out)
    qc = qc_project(project.id)
    summary = {
        "project_id": project.id,
        "results_source": str(results_path),
        "claims": len(ledger.claims),
        "figures": len(ledger.figures),
        "validation_passed": validation["passed"],
        "qc_passed": qc.passed,
        "qc_score": qc.score,
        "export_dir": str(out),
        "files": [f["path"] for f in manifest["files"]],
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if validation["passed"] and qc.passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
