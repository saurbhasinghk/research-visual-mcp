#!/usr/bin/env python3
"""Optional Edge TTS adapter; fails clearly when the extra is not installed."""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

from ..models import Job, JobModality
from .base import ProviderAdapter, ProviderStatus


class EdgeTTSAdapter(ProviderAdapter):
    name = "edge"

    def submit(self, job: Job, project_dir: Path) -> str:
        if job.modality != JobModality.TTS:
            raise ValueError("Edge adapter only supports TTS")
        try:
            import edge_tts  # noqa: F401
        except Exception as exc:
            raise RuntimeError("edge-tts is not installed; install research-visual-mcp[tts] or supply an audio file") from exc
        handle = project_dir / ".provider" / job.id / "handle.json"
        handle.parent.mkdir(parents=True, exist_ok=True)
        handle.write_text(json.dumps(job.payload, ensure_ascii=False, indent=2), encoding="utf-8")
        return str(handle)

    def poll(self, handle: str) -> ProviderStatus:
        return ProviderStatus(state="succeeded", detail="tts ready")

    def download(self, handle: str, output_dir: Path) -> list[Path]:
        import edge_tts
        payload = json.loads(Path(handle).read_text(encoding="utf-8"))
        output_dir.mkdir(parents=True, exist_ok=True)
        dest = output_dir / "output_1.mp3"

        async def _run() -> None:
            communicate = edge_tts.Communicate(payload["text"], payload.get("voice", "zh-CN-XiaoxiaoNeural"),
                                               rate=payload.get("rate", "+0%"), pitch=payload.get("pitch", "+0%"))
            await communicate.save(str(dest))

        asyncio.run(_run())
        return [dest]
