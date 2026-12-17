from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
from pathlib import Path

import anyio
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

ROOT = Path(__file__).resolve().parents[1]


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def test_mcp_streamable_http_tool_list(tmp_path):
    port = _free_port()
    env = os.environ.copy()
    env["RV_ROOT"] = str(tmp_path / "http-root")
    proc = subprocess.Popen(
        [sys.executable, "-m", "research_visual_mcp", "--transport", "streamable-http",
         "--host", "127.0.0.1", "--port", str(port)],
        cwd=str(ROOT), env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )

    async def _run():
        last_error: Exception | None = None
        for _ in range(40):
            if proc.poll() is not None:
                raise AssertionError(f"HTTP server exited early with code {proc.returncode}")
            try:
                async with streamable_http_client(f"http://127.0.0.1:{port}/mcp") as (read, write, _),                         ClientSession(read, write) as session:
                    await session.initialize()
                    tools = await session.list_tools()
                    assert len(tools.tools) >= 25
                    res = await session.call_tool("rv_doctor", {})
                    assert not res.isError
                    payload = json.loads(res.content[0].text)
                    assert payload["ok"], payload
                    return
            except Exception as exc:  # noqa: BLE001 - server may still be starting
                last_error = exc
                await anyio.sleep(0.5)
        raise AssertionError(f"HTTP MCP server did not become reachable: {last_error}")

    try:
        anyio.run(_run)
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)
