"""ffprobe/ffmpeg based video and audio QC."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any


def _run(cmd: list[str]) -> str:
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"command failed: {' '.join(cmd)}\n{proc.stderr[-600:]}")
    return proc.stdout + "\n" + proc.stderr


def check_video(path: str | Path, expected_duration: float | None = None, *, allow_freeze: bool = True) -> dict[str, Any]:
    p = Path(path)
    result: dict[str, Any] = {"path": str(p), "passed": True, "checks": []}
    if not shutil.which("ffprobe") or not shutil.which("ffmpeg"):
        result["checks"].append({"name": "ffmpeg_available", "pass": False, "detail": "ffmpeg/ffprobe missing"})
        result["passed"] = False
        return result
    probe = json.loads(_run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(p)]))
    streams = probe.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    duration = float(probe.get("format", {}).get("duration", 0))
    result["duration"] = duration
    result["video"] = {k: video.get(k) for k in ("codec_name", "width", "height", "r_frame_rate", "pix_fmt")} if video else None
    result["audio"] = {k: audio.get(k) for k in ("codec_name", "sample_rate", "channels")} if audio else None
    result["checks"].append({"name": "video_stream", "pass": video is not None, "detail": "video stream present"})
    if expected_duration is not None:
        result["checks"].append({"name": "duration", "pass": abs(duration - expected_duration) <= max(1.0, expected_duration * 0.1),
                                 "detail": f"actual {duration:.2f}s vs expected {expected_duration:.2f}s"})
    detect = _run(["ffmpeg", "-hide_banner", "-i", str(p), "-vf", "blackdetect=d=0.5:pix_th=0.10,freezedetect=n=-50dB:d=2",
                   "-an", "-f", "null", "-"])
    black = re.findall(r"black_start:([0-9.]+) black_end:([0-9.]+)", detect)
    freeze = re.findall(r"freeze_start: ([0-9.]+)", detect)
    result["black_segments"] = black
    result["freeze_starts"] = freeze
    result["checks"].append({"name": "black_frames", "pass": not black, "detail": f"{len(black)} black segment(s)"})
    freeze_ok = allow_freeze or not freeze
    result["freeze_allowed"] = bool(allow_freeze)
    result["checks"].append({"name": "freeze_frames", "pass": freeze_ok,
                             "detail": (f"{len(freeze)} static segment(s); allowed for static/title/diagram scenes" if allow_freeze
                                        else f"{len(freeze)} unexpected static segment(s) in dynamic video")
                             if freeze else "no freeze segment"})
    result["passed"] = all(c["pass"] for c in result["checks"])
    return result


def check_audio(path: str | Path) -> dict[str, Any]:
    p = Path(path)
    if not shutil.which("ffmpeg"):
        return {"path": str(p), "passed": False, "checks": [{"name": "ffmpeg_available", "pass": False, "detail": "missing"}]}
    out = _run(["ffmpeg", "-hide_banner", "-i", str(p), "-af", "volumedetect", "-vn", "-f", "null", "-"])
    mean = re.search(r"mean_volume: ([0-9.-]+) dB", out)
    peak = re.search(r"max_volume: ([0-9.-]+) dB", out)
    mean_db = float(mean.group(1)) if mean else None
    peak_db = float(peak.group(1)) if peak else None
    checks = [{"name": "audio_non_silent", "pass": mean_db is not None and mean_db > -50,
               "detail": f"mean {mean_db} dB"},
              {"name": "audio_not_clipping", "pass": peak_db is not None and peak_db < 0,
               "detail": f"peak {peak_db} dB"}]
    return {"path": str(p), "mean_db": mean_db, "peak_db": peak_db, "checks": checks,
            "passed": all(c["pass"] for c in checks)}
