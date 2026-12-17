"""Provider adapter interface and registry."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..models import Job, JobModality


@dataclass
class ProviderStatus:
    state: str = "running"
    detail: str = ""
    outputs: list[str] = field(default_factory=list)
    retryable: bool = False
    usage: dict[str, Any] | None = None


class ProviderAdapter(ABC):
    name: str = "base"

    @abstractmethod
    def submit(self, job: Job, project_dir: Path) -> str:
        """Submit a paid job and return a provider handle."""

    @abstractmethod
    def poll(self, handle: str) -> ProviderStatus:
        """Poll a previously submitted job without resubmitting it."""

    @abstractmethod
    def download(self, handle: str, output_dir: Path) -> list[Path]:
        """Download outputs for a completed provider job."""

    def cancel(self, handle: str) -> bool:
        return False

    def estimate_cost(self, modality: JobModality, payload: dict[str, Any]) -> float:
        return 0.0


def get_adapter(provider: str, modality: JobModality) -> ProviderAdapter:
    if provider == "fixture":
        from .fixture import FixtureAdapter
        return FixtureAdapter()
    if provider in {"gateway", "agentscope"}:
        from .agentscope import AgentScopeAdapter
        return AgentScopeAdapter()
    if provider == "shyfai":
        from .shyfai import ShyfAIAdapter
        return ShyfAIAdapter()
    if provider == "edge":
        from .edge_tts import EdgeTTSAdapter
        return EdgeTTSAdapter()
    if provider == "local":
        from .local import LocalDiagramAdapter
        return LocalDiagramAdapter()
    raise ValueError(f"unknown provider: {provider}")
