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


def test_provider_image_scene_exports_valid_pdf(tmp_path):
    from PIL import Image

    p = _text_project(Workflow.GRAPHICAL_ABSTRACT)
    src = tmp_path / "bg.png"
    Image.new("RGB", (320, 180), "#F4F7FB").save(src)
    scene = Scene(id="s1", title="BG", duration=5.0, visual_type=VisualType.AI_BROLL,
                  visual_prompt="Decorative conceptual background only", ai_generated=True,
                  citation="Paper", metadata={"image_path": str(src)})
    save_storyboard(p.id, Storyboard(scenes=[scene], total_duration=0, aspect_ratio="16:9",
                                     preset="graphical_abstract"))
    out = tmp_path / "ga_img"
    manifest = export_project(p.id, out)
    names = {f["path"] for f in manifest["files"]}
    assert "visual_001.png" in names and "visual_001.pdf" in names
    assert (out / "visual_001.png").read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
    assert (out / "visual_001.pdf").read_bytes()[:4] == b"%PDF"
