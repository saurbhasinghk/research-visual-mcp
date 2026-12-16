from __future__ import annotations

from research_visual_mcp.qc.images import check_image
from research_visual_mcp.render.diagrams import render_diagram


def test_render_and_image_qc(tmp_path):
    dest = tmp_path / "chart.png"
    render_diagram({"kind": "bar", "labels": ["A", "B"], "values": [1, 2], "errors": [0.1, 0.2],
                    "ylabel": "Value", "source": "fixture"}, dest)
    assert dest.exists() and dest.stat().st_size > 1000
    report = check_image(dest)
    assert report["passed"], report
