#!/usr/bin/env python3
"""Offline fixture provider for tests and end-to-end demos."""
from __future__ import annotations

import json
from pathlib import Path

from PIL import Image, ImageDraw

from ..models import Job, JobModality
from .base import ProviderAdapter, ProviderStatus


class FixtureAdapter(ProviderAdapter):
    name = "fixture"

    def submit(self, job: Job, project_dir: Path) -> str:
        handle_dir = project_dir / ".provider" / job.id
        handle_dir.mkdir(parents=True, exist_ok=True)
        (handle_dir / "job.json").write_text(job.model_dump_json(indent=2), encoding="utf-8")
        return str(handle_dir)

    def poll(self, handle: str) -> ProviderStatus:
        p = Path(handle) / "job.json"
        if not p.exists():
            return ProviderStatus(state="failed", detail="fixture handle missing", retryable=False)
        return ProviderStatus(state="succeeded", detail="fixture ready", outputs=[])

    def download(self, handle: str, output_dir: Path) -> list[Path]:
        job = Job.model_validate_json((Path(handle) / "job.json").read_text(encoding="utf-8"))
        output_dir.mkdir(parents=True, exist_ok=True)
        paths: list[Path] = []
        for rel in job.outputs:
            target = output_dir / Path(rel).name
            if job.modality == JobModality.IMAGE:
                self._image(target, job)
            elif job.modality == JobModality.VIDEO:
                self._video(target, job)
            elif job.modality == JobModality.TTS:
                self._silence(target, job)
            else:
                target.write_text(json.dumps(job.payload, ensure_ascii=False, indent=2), encoding="utf-8")
            paths.append(target)
        return paths

    def _image(self, target: Path, job: Job) -> None:
        size = job.payload.get("size", [1024, 1024])
        w, h = int(size[0]), int(size[1])
        img = Image.new("RGB", (w, h), "#F4F7FB")
        draw = ImageDraw.Draw(img)
        draw.rectangle((40, 40, w - 40, h - 40), outline="#0072B2", width=6)
        draw.text((70, 70), "FIXTURE IMAGE", fill="#0072B2")
        draw.text((70, 120), str(job.payload.get("prompt", ""))[:120], fill="#333333")
        draw.text((70, h - 100), f"job={job.id}", fill="#D55E00")
        img.save(target)

    def _video(self, target: Path, job: Job) -> None:
        import shutil
        import subprocess
        duration = float(job.payload.get("duration", 3.0))
        if shutil.which("ffmpeg"):
            subprocess.run(["ffmpeg", "-y", "-f", "lavfi", "-i", f"color=c=0xF4F7FB:s=1280x720:d={duration}",
                            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(target)],
                           capture_output=True, check=True)
        else:
            target.write_bytes(b"FIXTURE_VIDEO\n" + job.model_dump_json().encode("utf-8"))

    def _silence(self, target: Path, job: Job) -> None:
        duration = float(job.payload.get("duration", 1.0))
        target.write_text(f"fixture silence {duration}s", encoding="utf-8")
