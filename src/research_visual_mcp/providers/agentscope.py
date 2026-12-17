"""AgentScope image/video adapter (qwen-image, happywan, wan3.0-video)."""
from __future__ import annotations

import base64
import json
import mimetypes
import os
from pathlib import Path
from typing import Any

import httpx

from ..models import Job, JobModality
from .base import ProviderAdapter, ProviderStatus

VIDEO_CONTRACTS = {
    "happywan": {"min": 2, "max": 45, "ratios": {"21:9", "16:9", "9:16", "1:1", "4:3", "3:4", "adaptive"},
                 "refs": (50, 10, 10, 70)},
    "happywan-prime": {"min": 2, "max": 45, "ratios": {"21:9", "16:9", "9:16", "1:1", "4:3", "3:4", "adaptive"},
                       "refs": (50, 10, 10, 70)},
    "wan3.0-video": {"min": 2, "max": 30, "ratios": {"16:9", "9:16", "1:1", "4:3", "3:4", "adaptive"},
                     "refs": (10, 5, 5, 20)},
    "wan3.0-video-prime": {"min": 2, "max": 30, "ratios": {"16:9", "9:16", "1:1", "4:3", "3:4", "adaptive"},
                           "refs": (10, 5, 5, 20)},
}
IMAGE_SIZES = {"1920*1080", "1080*1920", "1024*1024"}


def _base() -> str:
    return (os.getenv("GATEWAY_MEDIA_BASE_URL") or os.getenv("AGENTSCOPE_MEDIA_BASE_URL")
            or "https://platform.agentscope.io/api/v1").rstrip("/")


def _key() -> str:
    key = (os.getenv("GATEWAY_API_KEY", "").strip() or os.getenv("AGENTSCOPE_API_KEY", "").strip()
           or os.getenv("WAN3_API_KEY", "").strip())
    if not key:
        raise RuntimeError("missing GATEWAY_API_KEY (legacy AGENTSCOPE_API_KEY is also accepted)")
    return key


def _headers(extra: dict[str, str] | None = None) -> dict[str, str]:
    return {"Authorization": f"Bearer {_key()}", "Content-Type": "application/json",
            "User-Agent": "research-visual-mcp/0.1", **(extra or {})}


def _request(method: str, url: str, *, payload: Any = None, headers: dict[str, str] | None = None,
             timeout: float = 120.0) -> dict[str, Any]:
    with httpx.Client(timeout=timeout, follow_redirects=True) as client:
        resp = client.request(method, url, json=payload, headers=headers or _headers())
    if resp.status_code >= 400:
        raise RuntimeError(f"AgentScope HTTP {resp.status_code}: {resp.text[:400]}")
    return resp.json()


def _download(url: str, dest: Path) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    with httpx.Client(timeout=180, follow_redirects=True) as client, client.stream("GET", url) as resp:
        resp.raise_for_status()
        with open(dest, "wb") as f:
            f.writelines(resp.iter_bytes())
    return dest


def _upload(path: Path) -> str:
    mime = mimetypes.guess_type(str(path))[0] or "application/octet-stream"
    b64 = base64.b64encode(path.read_bytes()).decode("ascii")
    base = _base()
    if base.endswith("/api/v1"):
        candidates = [f"{base}/uploads", f"{base[:-7]}/v1/media/uploads"]
    elif base.endswith("/v1"):
        candidates = [f"{base}/media/uploads", f"{base[:-3]}/api/v1/uploads"]
    else:
        candidates = [f"{base}/uploads", f"{base}/media/uploads"]
    last = None
    for ep in candidates:
        try:
            resp = _request("POST", ep, payload={"data": f"data:{mime};base64,{b64}"})
            items = resp.get("items") or []
            if items and items[0].get("url"):
                return str(items[0]["url"])
        except Exception as exc:  # noqa: BLE001 - try the next documented upload route
            last = exc
    raise RuntimeError(f"AgentScope upload failed: {last}")


def _handle_path(project_dir: Path, job_id: str) -> Path:
    return project_dir / ".provider" / job_id / "handle.json"


def _save_handle(project_dir: Path, job_id: str, obj: dict[str, Any]) -> str:
    p = _handle_path(project_dir, job_id)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")
    return str(p)


def _load_handle(handle: str) -> dict[str, Any]:
    return json.loads(Path(handle).read_text(encoding="utf-8"))


class AgentScopeAdapter(ProviderAdapter):
    name = "agentscope"

    def submit(self, job: Job, project_dir: Path) -> str:
        if job.modality == JobModality.IMAGE:
            return self._submit_image(job, project_dir)
        if job.modality == JobModality.VIDEO:
            return self._submit_video(job, project_dir)
        raise ValueError(f"AgentScope adapter does not support {job.modality.value}")

    def _submit_image(self, job: Job, project_dir: Path) -> str:
        p = job.payload
        size = p.get("size", "1920*1080")
        if size not in IMAGE_SIZES:
            raise ValueError(f"unsupported AgentScope image size: {size}")
        if len(p.get("reference_images", [])) > 3:
            raise ValueError("AgentScope image generation supports at most 3 reference images")
        content: list[dict[str, str]] = []
        for ref in p.get("reference_images", [])[:3]:
            path = Path(ref)
            content.append({"image": _upload(path) if path.exists() else str(ref)})
        content.append({"text": p["prompt"]})
        params = {"size": size, "prompt_extend": p.get("prompt_extend", True),
                  "watermark": False, "n": 1}
        for key in ("negative_prompt", "seed"):
            if key in p:
                params[key] = p[key]
        resp = _request("POST", f"{_base()}/services/aigc/multimodal-generation/generation",
                        payload={"model": p.get("model", "qwen-image-3.0"),
                                 "input": {"messages": [{"role": "user", "content": content}]},
                                 "parameters": params}, timeout=420)
        urls: list[str] = []
        for ch in resp.get("output", {}).get("choices", []):
            for item in ch.get("message", {}).get("content", []):
                if isinstance(item, dict) and item.get("image"):
                    urls.append(str(item["image"]))
        for item in resp.get("output", {}).get("results", []):
            if isinstance(item, dict) and item.get("url"):
                urls.append(str(item["url"]))
        if not urls:
            raise RuntimeError(f"AgentScope returned no image URL: {str(resp)[:400]}")
        return _save_handle(project_dir, job.id, {"kind": "image", "urls": urls, "usage": resp.get("usage")})

    def _submit_video(self, job: Job, project_dir: Path) -> str:
        p = job.payload
        model = p.get("model", "happywan")
        contract = VIDEO_CONTRACTS.get(model)
        if not contract:
            raise ValueError(f"unsupported AgentScope video model: {model}")
        duration = int(p.get("duration", 5))
        if duration != -1 and not (contract["min"] <= duration <= contract["max"]):
            raise ValueError(f"duration {duration} outside {contract['min']}..{contract['max']} for {model}")
        ratio = p.get("aspect_ratio")
        if ratio and ratio not in contract["ratios"]:
            raise ValueError(f"aspect ratio {ratio} not supported by {model}")
        media = []
        counts = {"reference_image": 0, "reference_video": 0, "reference_audio": 0}
        for item in p.get("media", []):
            if item["type"] not in counts:
                raise ValueError(f"unsupported media type: {item['type']}")
            counts[item["type"]] += 1
            value = item["url"]
            path = Path(value)
            media.append({"type": item["type"], "url": _upload(path) if path.exists() else value})
        max_img, max_vid, max_aud, max_total = contract["refs"]
        if counts["reference_image"] > max_img or counts["reference_video"] > max_vid or counts["reference_audio"] > max_aud:
            raise ValueError(f"reference slots exceed {model} limits: {counts}")
        if sum(counts.values()) > max_total:
            raise ValueError(f"total reference media exceeds {model} cap {max_total}")
        input_obj: dict[str, Any] = {"prompt": p["prompt"]}
        if media:
            input_obj["media"] = media
        params = {"resolution": p.get("resolution", "480P"), "duration": duration,
                  "audio": p.get("audio", False), "prompt_extend": p.get("prompt_extend", False),
                  "watermark": False}
        if p.get("aspect_ratio"):
            params["aspect_ratio"] = p["aspect_ratio"]
        if p.get("seed") is not None:
            params["seed"] = int(p["seed"])
        params.update(p.get("extra_parameters", {}))
        resp = _request("POST", f"{_base()}/services/aigc/video-generation/video-synthesis",
                        payload={"model": model, "input": input_obj, "parameters": params},
                        headers=_headers({"X-DashScope-Async": "enable"}), timeout=120)
        task_id = resp.get("output", {}).get("task_id") or resp.get("task_id")
        if not task_id:
            raise RuntimeError(f"AgentScope returned no task_id: {str(resp)[:400]}")
        return _save_handle(project_dir, job.id, {"kind": "video", "task_id": task_id, "base": _base(),
                                                   "usage": resp.get("usage")})

    def poll(self, handle: str) -> ProviderStatus:
        obj = _load_handle(handle)
        if obj.get("kind") == "image":
            return ProviderStatus(state="succeeded", detail="image ready", outputs=obj.get("urls", []),
                                  usage=obj.get("usage"))
        url = f"{obj['base']}/tasks/{obj['task_id']}"
        resp = _request("GET", url, timeout=60)
        status = str(resp.get("output", {}).get("task_status") or resp.get("task_status") or resp.get("status") or "").upper()
        if status == "SUCCEEDED":
            out = resp.get("output", {})
            video_url = out.get("video_url") or (out.get("results", [{}])[0].get("url") if out.get("results") else None)
            return ProviderStatus(state="succeeded", detail="video ready", outputs=[video_url] if video_url else [],
                                  usage=resp.get("usage"))
        if status in {"FAILED", "CANCELED", "CANCELLED", "EXPIRED"}:
            return ProviderStatus(state="failed", detail=f"task status {status}", retryable=status != "EXPIRED",
                                  usage=resp.get("usage"))
        return ProviderStatus(state="running", detail=status or "pending", usage=resp.get("usage"))

    def download(self, handle: str, output_dir: Path) -> list[Path]:
        obj = _load_handle(handle)
        status = self.poll(handle)
        if status.state != "succeeded":
            raise RuntimeError(f"provider not ready: {status.state}")
        output_dir.mkdir(parents=True, exist_ok=True)
        paths = []
        for i, url in enumerate(status.outputs, 1):
            suffix = ".png" if obj.get("kind") == "image" else ".mp4"
            dest = output_dir / f"output_{i}{suffix}"
            paths.append(_download(url, dest))
        return paths
