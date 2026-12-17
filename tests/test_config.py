from __future__ import annotations

from pathlib import Path

from research_visual_mcp.config import get_settings


def test_empty_rv_root_uses_default(monkeypatch):
    monkeypatch.setenv("RV_ROOT", "")
    get_settings.cache_clear()
    settings = get_settings()
    assert settings.root == (Path.home() / ".research-visual-mcp").resolve()
    assert settings.root != Path.cwd().resolve()
    get_settings.cache_clear()
