"""Pydantic data models for research-visual-mcp."""
from __future__ import annotations

from datetime import UTC, datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field, model_validator


def utc_now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class Workflow(str, Enum):
    PAPER_EXPLAINER = "paper_explainer"
    GRAPHICAL_ABSTRACT = "graphical_abstract"
    TALK_VISUALS = "talk_visuals"
    SOCIAL_SCIENCE = "social_science"


class VisualType(str, Enum):
    TITLE = "title"
    SECTION = "section"
    SOURCE_FIGURE = "source_figure"
    CODE_DIAGRAM = "code_diagram"
    AI_BROLL = "ai_broll"
    TRANSITION = "transition"
    TEXT_CARD = "text_card"


class JobModality(str, Enum):
    IMAGE = "image"
    VIDEO = "video"
    TTS = "tts"
    DIAGRAM = "diagram"


class JobState(str, Enum):
    PREVIEWED = "previewed"
    CONFIRMED = "confirmed"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    COLLECTED = "collected"
    CANCELLED = "cancelled"


class Source(BaseModel):
    id: str
    type: str = Field(description="file | text | doi | url | bohrum")
    path: str | None = None
    title: str = ""
    authors: list[str] = Field(default_factory=list)
    year: int | None = None
    doi: str | None = None
    url: str | None = None
    license: str | None = None
    rights_note: str | None = None
    locator: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class Claim(BaseModel):
    id: str
    text: str
    source_ids: list[str] = Field(default_factory=list)
    locator: str = Field(description="page/paragraph/section locator in the source")
    quote: str = Field(description="verbatim source text supporting the claim")
    confidence: float = 1.0
    caveats: list[str] = Field(default_factory=list)


class FigureAsset(BaseModel):
    id: str
    source_id: str
    path: str | None = None
    page: int | None = None
    caption: str = ""
    rights: str | None = None
    ai_generated: bool = False


class EvidenceLedger(BaseModel):
    sources: list[Source] = Field(default_factory=list)
    claims: list[Claim] = Field(default_factory=list)
    figures: list[FigureAsset] = Field(default_factory=list)

    @model_validator(mode="after")
    def _unique_ids(self) -> EvidenceLedger:
        for items, label in ((self.sources, "source"), (self.claims, "claim"), (self.figures, "figure")):
            ids = [x.id for x in items]
            if len(ids) != len(set(ids)):
                raise ValueError(f"duplicate {label} ids")
        return self


class Scene(BaseModel):
    id: str
    title: str
    duration: float = Field(gt=0)
    narration: str = ""
    on_screen_text: str = ""
    claim_ids: list[str] = Field(default_factory=list)
    visual_type: VisualType
    visual_prompt: str = ""
    source_figure_ids: list[str] = Field(default_factory=list)
    citation: str = ""
    transition: str = "cut"
    ai_generated: bool = False
    metadata: dict[str, Any] = Field(default_factory=dict)


class Storyboard(BaseModel):
    scenes: list[Scene] = Field(default_factory=list)
    total_duration: float = 0
    aspect_ratio: str = "16:9"
    language: str = "zh-CN"
    preset: str = "paper_explainer"

    @model_validator(mode="after")
    def _duration_and_ids(self) -> Storyboard:
        ids = [s.id for s in self.scenes]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate scene ids")
        calculated = round(sum(s.duration for s in self.scenes), 3)
        if self.total_duration and abs(self.total_duration - calculated) > 0.05:
            raise ValueError(f"total_duration {self.total_duration} != sum(scene durations) {calculated}")
        self.total_duration = calculated
        return self


class Project(BaseModel):
    id: str
    name: str
    workflow: Workflow
    audience: str = "researchers"
    platform: str = "web"
    duration: float = 90
    aspect_ratio: str = "16:9"
    style_refs: list[str] = Field(default_factory=list)
    budget_usd: float = 25.0
    providers: dict[str, str] = Field(default_factory=dict)
    evidence: EvidenceLedger = Field(default_factory=EvidenceLedger)
    storyboard: Storyboard | None = None
    created_at: str = Field(default_factory=utc_now)
    updated_at: str = Field(default_factory=utc_now)
    metadata: dict[str, Any] = Field(default_factory=dict)


class Job(BaseModel):
    id: str
    project_id: str
    modality: JobModality
    provider: str
    payload: dict[str, Any] = Field(default_factory=dict)
    outputs: list[str] = Field(default_factory=list)
    fingerprint: str
    state: JobState = JobState.PREVIEWED
    confirmation_code: str | None = None
    confirmed_fingerprint: str | None = None
    provider_handle: str | None = None
    attempt: int = 0
    estimated_cost_usd: float = 0.0
    spent_usd: float = 0.0
    actual_cost_usd: float | None = None
    error: str | None = None
    created_at: str = Field(default_factory=utc_now)
    updated_at: str = Field(default_factory=utc_now)
    metadata: dict[str, Any] = Field(default_factory=dict)


class QCReport(BaseModel):
    project_id: str
    stage: str = "all"
    passed: bool = True
    score: float = 1.0
    checks: list[dict[str, Any]] = Field(default_factory=list)
    generated_at: str = Field(default_factory=utc_now)
