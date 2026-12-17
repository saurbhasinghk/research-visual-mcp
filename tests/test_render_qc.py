from __future__ import annotations

import shutil
import subprocess

import pytest

from research_visual_mcp.qc.images import check_image
from research_visual_mcp.qc.video import check_video
from research_visual_mcp.render.diagrams import render_diagram


def test_render_and_image_qc(tmp_path):
    dest = tmp_path / "chart.png"
    render_diagram({"kind": "bar", "labels": ["A", "B"], "values": [1, 2], "errors": [0.1, 0.2],
                    "ylabel": "Value", "source": "fixture"}, dest)
    assert dest.exists() and dest.stat().st_size > 1000
    report = check_image(dest)
    assert report["passed"], report

@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg not installed")
def test_freeze_policy_for_dynamic_video(tmp_path):
    video = tmp_path / "static.mp4"
    subprocess.run(["ffmpeg", "-y", "-f", "lavfi", "-i", "color=c=0xF4F7FB:s=320x180:d=3",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(video)],
                   capture_output=True, check=True)
    allowed = check_video(video, allow_freeze=True)
    assert allowed["passed"], allowed
    dynamic = check_video(video, allow_freeze=False)
    freeze = next(c for c in dynamic["checks"] if c["name"] == "freeze_frames")
    assert not freeze["pass"]
