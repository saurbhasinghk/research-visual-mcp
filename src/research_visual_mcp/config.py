"""Environment and runtime configuration."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv


@dataclass(frozen=True)
class Settings:
    root: Path
    bohr_bin: str
    http_host: str
    http_port: int
    http_token: str
    max_job_usd: float
    max_project_usd: float
    require_cost_estimate: bool = False
    default_providers: dict[str, str] = field(default_factory=lambda: {
        "image": "agentscope",
        "video": "agentscope",
        "tts": "edge",
        "diagram": "local",
    })

    @property
    def projects_dir(self) -> Path:
        return self.root / "projects"

    @property
    def logs_dir(self) -> Path:
        return self.root / "logs"

    def ensure_dirs(self) -> None:
        self.projects_dir.mkdir(parents=True, exist_ok=True)
        self.logs_dir.mkdir(parents=True, exist_ok=True)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    load_dotenv()
    root_value = os.getenv("RV_ROOT", "").strip()
    root = Path(root_value or str(Path.home() / ".research-visual-mcp")).expanduser().resolve()
    settings = Settings(
        root=root,
        bohr_bin=os.getenv("BOHR_BIN", "bohr"),
        http_host=os.getenv("RV_HTTP_HOST", "127.0.0.1"),
        http_port=int(os.getenv("RV_HTTP_PORT", "8765")),
        http_token=os.getenv("RV_HTTP_TOKEN", ""),
        max_job_usd=float(os.getenv("RV_MAX_JOB_USD", "5.0")),
        max_project_usd=float(os.getenv("RV_MAX_PROJECT_USD", "25.0")),
        require_cost_estimate=os.getenv("RV_REQUIRE_COST_ESTIMATE", "0").strip().lower() in {"1", "true", "yes", "on"},
    )
    settings.ensure_dirs()
    return settings
