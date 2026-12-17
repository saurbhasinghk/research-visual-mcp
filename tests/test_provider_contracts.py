from __future__ import annotations

import json

import pytest

from research_visual_mcp.models import Job, JobModality
from research_visual_mcp.providers.agentscope import AgentScopeAdapter, _key
from research_visual_mcp.providers.base import get_adapter


def _job(modality: JobModality, payload: dict) -> Job:
    return Job(id="job_test", project_id="prj_test", modality=modality, provider="agentscope",
               payload=payload, outputs=["assets/x.png"], fingerprint="x")


def test_agentscope_rejects_invalid_video_contract_before_network(tmp_path):
    adapter = AgentScopeAdapter()
    with pytest.raises(ValueError):
        adapter._submit_video(_job(JobModality.VIDEO, {"prompt": "x", "model": "happywan", "duration": 99}), tmp_path)
    with pytest.raises(ValueError):
        adapter._submit_video(_job(JobModality.VIDEO, {"prompt": "x", "model": "wan3.0-video", "duration": 5,
                                                      "aspect_ratio": "21:9"}), tmp_path)


def test_agentscope_rejects_invalid_image_contract_before_network(tmp_path):
    adapter = AgentScopeAdapter()
    with pytest.raises(ValueError):
        adapter._submit_image(_job(JobModality.IMAGE, {"prompt": "x", "size": "1x1"}), tmp_path)

def test_agentscope_video_poll_captures_usage_without_cost(tmp_path, monkeypatch):
    adapter = AgentScopeAdapter()
    handle = tmp_path / "handle.json"
    handle.write_text(json.dumps({"kind": "video", "task_id": "task_x", "base": "https://example.invalid/v1"}),
                      encoding="utf-8")
    usage = {"duration": 5.0, "SR": 480, "video_count": 1, "output_video_duration": 5.0,
             "input_video_duration": 0.0, "fps": 30, "ratio": "16:9", "served_model": "wan3.0-video-prime"}
    monkeypatch.setattr("research_visual_mcp.providers.agentscope._request",
                        lambda *args, **kwargs: {"output": {"task_status": "SUCCEEDED",
                                                             "video_url": "https://example.invalid/v.mp4"},
                                                  "usage": usage})
    status = adapter.poll(str(handle))
    assert status.state == "succeeded"
    assert status.usage == usage
    assert "cost" not in status.usage and "actual_cost_usd" not in status.usage


def test_agentscope_image_poll_captures_usage_from_handle(tmp_path):
    adapter = AgentScopeAdapter()
    handle = tmp_path / "handle.json"
    usage = {"image_count": 1, "size": "1024*1024"}
    handle.write_text(json.dumps({"kind": "image", "urls": ["https://example.invalid/i.png"], "usage": usage}),
                      encoding="utf-8")
    status = adapter.poll(str(handle))
    assert status.state == "succeeded" and status.usage == usage

def test_gateway_provider_alias_and_generic_key(monkeypatch):
    adapter = get_adapter("gateway", JobModality.IMAGE)
    assert isinstance(adapter, AgentScopeAdapter)
    monkeypatch.setenv("GATEWAY_API_KEY", "generic-key")
    monkeypatch.delenv("AGENTSCOPE_API_KEY", raising=False)
    monkeypatch.delenv("WAN3_API_KEY", raising=False)
    assert _key() == "generic-key"
