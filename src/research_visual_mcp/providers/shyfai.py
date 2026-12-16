#!/usr/bin/env python3
"""ShyfAI / Magic-Art image adapter (gpt-image-2.6)."""
from __future__ import annotations

import base64
import json
import os
from pathlib import Path
from typing import Any

import httpx

from ..models import Job, JobModality
from .base import ProviderAdapter, ProviderStatus


class ShyfAIAdapter(ProviderAdapter):
    name = "shyfai"

    def _base(self) -> str:
        base = os.getenv("SHYFAI_BASE_URL", "https://agent3.shyfai.cn").rstrip("/")
        return base.removesuffix("/v1")

    def _key(self) -> str:
        key = os.getenv("SHYFAI_API_KEY", "").strip()
        if not key:
            raise RuntimeError("missing SHYFAI_API_KEY")
        return key

    def submit(self, job: Job, project_dir: Path) -> str:
        if job.modality != JobModality.IMAGE:
            raise ValueError("ShyfAI adapter only supports images")
        p = job.payload
        payload: dict[str, Any] = {"model": p.get("model", "gpt-image-2.6"), "prompt": p["prompt"],
                                   "n": 1, "size": p.get("size", "1024x1024"),
                                   "quality": p.get("quality", "auto"), "response_format": "url",
                                   "output_format": "png"}
        refs = [Path(x) for x in p.get("reference_images", [])]
        endpoint = f"{self._base()}/v1/images/generations"
        if refs:
            endpoint = f"{self._base()}/v1/images/edits"
            payload["images"] = []
            for ref in refs:
                mime = "image/png" if ref.suffix.lower() == ".png" else "image/jpeg"
                payload["images"].append(f"data:{mime};base64,{base64.b64encode(ref.read_bytes()).decode('ascii')}")
        with httpx.Client(timeout=420, follow_redirects=True) as client:
            resp = client.post(endpoint, json=payload,
                               headers={"Authorization": f"Bearer {self._key()}", "Content-Type": "application/json",
                                        "User-Agent": "research-visual-mcp/0.1"})
        if resp.status_code >= 400:
            raise RuntimeError(f"ShyfAI HTTP {resp.status_code}: {resp.text[:400]}")
        data = resp.json()
        items = data.get("data") or []
        if not items:
            raise RuntimeError(f"ShyfAI returned no images: {str(data)[:400]}")
        handle = project_dir / ".provider" / job.id / "handle.json"
        handle.parent.mkdir(parents=True, exist_ok=True)
        handle.write_text(json.dumps({"kind": "image", "items": items}, ensure_ascii=False, indent=2), encoding="utf-8")
        return str(handle)

    def poll(self, handle: str) -> ProviderStatus:
        obj = json.loads(Path(handle).read_text(encoding="utf-8"))
        return ProviderStatus(state="succeeded", detail="image ready", outputs=obj.get("items", []))

    def download(self, handle: str, output_dir: Path) -> list[Path]:
        obj = json.loads(Path(handle).read_text(encoding="utf-8"))
        output_dir.mkdir(parents=True, exist_ok=True)
        paths = []
        for i, item in enumerate(obj.get("items", []), 1):
            dest = output_dir / f"output_{i}.png"
            if item.get("b64_json"):
                dest.write_bytes(base64.b64decode(item["b64_json"]))
            elif item.get("url"):
                with httpx.Client(timeout=180, follow_redirects=True) as client:
                    r = client.get(item["url"])
                    r.raise_for_status()
                    dest.write_bytes(r.content)
            else:
                raise RuntimeError("ShyfAI item has neither url nor b64_json")
            paths.append(dest)
        return paths
