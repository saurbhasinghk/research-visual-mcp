from __future__ import annotations

import pytest

from research_visual_mcp.config import get_settings


@pytest.fixture(autouse=True)
def _isolated_root(monkeypatch, tmp_path):
    monkeypatch.setenv("RV_ROOT", str(tmp_path / "rv-root"))
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()
