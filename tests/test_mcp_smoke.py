from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import anyio
from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client


def _result(res):
    assert not res.isError, res.content[0].text if res.content else "MCP error"
    return json.loads(res.content[0].text)


def test_mcp_stdio_tool_chain(tmp_path):
    async def _run():
        env = os.environ.copy()
        env["RV_ROOT"] = str(tmp_path / "mcp-root")
        params = StdioServerParameters(command=sys.executable, args=["-m", "research_visual_mcp"],
                                       env=env, cwd=str(Path(__file__).resolve().parents[1]))
        async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
            await session.initialize()
            tools = await session.list_tools()
            assert len(tools.tools) >= 25
            doctor = _result(await session.call_tool("rv_doctor", {}))
            assert doctor["ok"], doctor
            demo = _result(await session.call_tool("rv_create_demo", {"workflow": "graphical_abstract"}))
            demo_pid = demo["project"]["id"]
            preview_scene = _result(await session.call_tool("rv_render_scene", {
                "project_id": demo_pid, "scene_id": demo["storyboard"]["scenes"][0]["id"]}))
            assert preview_scene["path"].endswith(".png")
            demo_update = _result(await session.call_tool("rv_update_scene", {
                "project_id": demo_pid, "scene_id": demo["storyboard"]["scenes"][0]["id"],
                "patch": {"on_screen_text": "Updated graphical abstract"}}))
            assert demo_update["scene"]["on_screen_text"] == "Updated graphical abstract"
            claim_id = demo["validation"]["used_claims"][0]
            claim_update = _result(await session.call_tool("rv_update_claim", {
                "project_id": demo_pid, "claim_id": claim_id,
                "updates": {"caveats": ["manual review required"]}}))
            assert claim_update["claim"]["caveats"] == ["manual review required"]
            project = _result(await session.call_tool("rv_init_project", {
                "name": "MCP test", "workflow": "paper_explainer", "duration": 30}))
            pid = project["id"]
            jobs = _result(await session.call_tool("rv_list_jobs", {"project_id": pid}))
            assert jobs["jobs"] == []
            evidence = _result(await session.call_tool("rv_ingest_sources", {
                "project_id": pid, "sources": [{"type": "text", "title": "T", "content":
                "We tested 100 samples. Accuracy improved by 20% (p = 0.01)."}], "max_claims": 1}))
            assert evidence["claims"] >= 1
            rebuilt = _result(await session.call_tool("rv_build_evidence", {"project_id": pid, "max_claims": 5}))
            assert rebuilt["claims"] >= 1
            board = _result(await session.call_tool("rv_create_storyboard", {"project_id": pid, "max_claims": 2}))
            assert board["validation"]["passed"]
            checked = _result(await session.call_tool("rv_validate_storyboard", {"project_id": pid}))
            assert checked["passed"]
            preview = _result(await session.call_tool("rv_preview_job", {
                "project_id": pid, "modality": "image", "provider": "fixture",
                "payload": {"prompt": "decorative", "size": [256, 256]},
                "outputs": ["assets/mcp_demo.png"]}))
            job_id = preview["job"]["id"]
            _result(await session.call_tool("rv_confirm_job", {
                "project_id": pid, "job_id": job_id, "confirmation": preview["confirmation"]}))
            _result(await session.call_tool("rv_run_job", {"project_id": pid, "job_id": job_id}))
            waited = _result(await session.call_tool("rv_wait_job", {
                "project_id": pid, "job_id": job_id, "timeout_seconds": 5, "poll_interval_seconds": 0.5}))
            assert not waited["timed_out"]
            collected = _result(await session.call_tool("rv_job_collect", {"project_id": pid, "job_id": job_id}))
            assert collected["state"] == "collected"
            ready = _result(await session.call_tool("rv_collect_ready_jobs", {"project_id": pid}))
            assert any(j["job_id"] == job_id for j in ready["collected"])
            batch = _result(await session.call_tool("rv_preview_batch", {
                "project_id": pid, "specs": [
                    {"modality": "image", "provider": "fixture",
                     "payload": {"prompt": "decorative batch", "size": [256, 256]},
                     "outputs": ["assets/batch_a.png"]},
                    {"modality": "image", "provider": "fixture", "payload": {"prompt": "x"}, "outputs": []},
                ]}))
            assert batch["total"] == 2 and batch["previewed"] == 1 and batch["failed"] == 1
            assert batch["items"][0]["confirmation"].startswith("CONFIRM ")
    anyio.run(_run)
