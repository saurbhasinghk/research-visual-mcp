#!/usr/bin/env python3
"""Local deterministic diagram adapter."""
from __future__ import annotations

import json
from pathlib import Path

from ..models import Job, JobModality
from .base import ProviderAdapter, ProviderStatus


class LocalDiagramAdapter(ProviderAdapter):
    name = "local"

    def submit(self, job: Job, project_dir: Path) -> str:
        if job.modality != JobModality.DIAGRAM:
            raise ValueError("local adapter only supports diagrams")
        handle = project_dir / ".provider" / job.id / "handle.json"
        handle.parent.mkdir(parents=True, exist_ok=True)
        handle.write_text(json.dumps(job.payload, ensure_ascii=False, indent=2), encoding="utf-8")
        return str(handle)

    def poll(self, handle: str) -> ProviderStatus:
        return ProviderStatus(state="succeeded", detail="diagram ready")

    def download(self, handle: str, output_dir: Path) -> list[Path]:
        from ..render.diagrams import render_diagram
        payload = json.loads(Path(handle).read_text(encoding="utf-8"))
        output_dir.mkdir(parents=True, exist_ok=True)
        dest = output_dir / "output_1.png"
        render_diagram(payload, dest)
        return [dest]
