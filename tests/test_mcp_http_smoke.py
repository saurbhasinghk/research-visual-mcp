from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
from pathlib import Path

import anyio
import httpx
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

def test_mcp_streamable_http_enforces_bearer_token(tmp_path):
    port = _free_port()
    env = os.environ.copy()
    env["RV_ROOT"] = str(tmp_path / "http-auth-root")
    env["RV_HTTP_TOKEN"] = "test-secret-token"
    proc = subprocess.Popen(
        [sys.executable, "-m", "research_visual_mcp", "--transport", "streamable-http",
         "--host", "127.0.0.1", "--port", str(port)],
        cwd=str(ROOT), env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )

    async def _run():
        base = f"http://127.0.0.1:{port}"
        init_body = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}
        headers = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}
        async with httpx.AsyncClient(base_url=base) as client:
            response = None
            for _ in range(40):
                if proc.poll() is not None:
                    raise AssertionError(f"HTTP server exited early with code {proc.returncode}")
                try:
                    response = await client.post("/mcp", json=init_body, headers=headers)
                    if response.status_code == 401:
                        break
                except Exception:  # noqa: BLE001 - server may still be starting
                    await anyio.sleep(0.1)
                await anyio.sleep(0.5)
            assert response is not None and response.status_code == 401
            assert response.headers.get("www-authenticate") == "Bearer"
            bad = await client.post("/mcp", json=init_body,
                                    headers={**headers, "Authorization": "Bearer wrong"})
            assert bad.status_code == 401
        async with (
            httpx.AsyncClient(headers={"Authorization": "Bearer test-secret-token"}) as auth_client,
            streamable_http_client(f"{base}/mcp", http_client=auth_client) as (read, write, _),
            ClientSession(read, write) as session,
        ):
            await session.initialize()
            tools = await session.list_tools()
            assert len(tools.tools) >= 25
            res = await session.call_tool("rv_doctor", {})
            assert not res.isError
            assert json.loads(res.content[0].text)["ok"]

    try:
        anyio.run(_run)
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)


def test_mcp_http_non_loopback_requires_token(tmp_path):
    port = _free_port()
    env = os.environ.copy()
    env["RV_ROOT"] = str(tmp_path / "http-bind-root")
    env.pop("RV_HTTP_TOKEN", None)
    proc = subprocess.run(
        [sys.executable, "-m", "research_visual_mcp", "--transport", "streamable-http",
         "--host", "0.0.0.0", "--port", str(port)],
        cwd=str(ROOT), env=env, capture_output=True, text=True, encoding="utf-8",
        errors="replace", timeout=20, check=False,
    )
    assert proc.returncode != 0
    assert "RV_HTTP_TOKEN" in (proc.stdout + proc.stderr)

def test_doctor_accepts_compatible_gateway_key_alias(monkeypatch):
    from research_visual_mcp.server import rv_doctor

    monkeypatch.delenv("GATEWAY_API_KEY", raising=False)
    monkeypatch.setenv("AGENTSCOPE_API_KEY", "legacy-test-key")
    result = rv_doctor()
    check = next(c for c in result["checks"] if c["name"] == "GATEWAY_API_KEY")
    assert check["pass"]
    assert "compatible alias" in check["detail"]
