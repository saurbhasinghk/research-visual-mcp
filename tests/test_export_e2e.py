from __future__ import annotations

import shutil

import pytest

from research_visual_mcp.export import export_project
from research_visual_mcp.ingest.evidence import ingest_sources
from research_visual_mcp.models import Project, Scene, Storyboard, VisualType, Workflow
from research_visual_mcp.render.assemble import assemble
from research_visual_mcp.store import new_id, save_project, save_storyboard
from research_visual_mcp.storyboard import create_storyboard


def _text_project(workflow: Workflow, ratio: str = "16:9", duration: float = 5):
    p = Project(id=new_id("prj"), name="E2E", workflow=workflow, aspect_ratio=ratio, duration=duration)
    save_project(p)
    ingest_sources(p.id, [{"type": "text", "title": "Paper", "content":
                          "We tested 100 samples. Accuracy improved by 20% (p = 0.01)."}], max_claims=3)
    return p


def test_graphical_abstract_export(tmp_path):
    p = _text_project(Workflow.GRAPHICAL_ABSTRACT)
    save_storyboard(p.id, create_storyboard(p.id, max_claims=2))
    out = tmp_path / "ga"
    manifest = export_project(p.id, out)
    names = {f["path"] for f in manifest["files"]}
    assert "visual_001.png" in names and "visual_001.pdf" in names
    assert {"CITATIONS.md", "AI_DISCLOSURE.md", "qc_report.json"} <= names
    assert (out / "manifest.json").exists()


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg not installed")
def test_short_video_assembly(tmp_path):
    p = _text_project(Workflow.PAPER_EXPLAINER, duration=2)
    board = Storyboard(scenes=[
        Scene(id="s1", title="Title", duration=1.0, on_screen_text="Title", visual_type=VisualType.TITLE),
        Scene(id="s2", title="End", duration=1.0, on_screen_text="End", visual_type=VisualType.TEXT_CARD),
    ], total_duration=0, aspect_ratio="16:9", preset="paper_explainer")
    save_storyboard(p.id, board)
    out = tmp_path / "final.mp4"
    result = assemble(p.id, out)
    assert out.exists() and out.stat().st_size > 1000
    assert result["duration"] == 2.0
    assert out.with_suffix(".srt").exists()
