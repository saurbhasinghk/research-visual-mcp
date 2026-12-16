from __future__ import annotations

import pytest

from research_visual_mcp.models import Job, JobModality
from research_visual_mcp.providers.agentscope import AgentScopeAdapter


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
