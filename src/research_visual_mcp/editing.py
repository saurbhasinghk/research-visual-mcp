"""Authoring helpers: update claims/scenes and create onboarding demo projects."""
from __future__ import annotations

from typing import Any

from .ingest.evidence import ingest_sources
from .models import Claim, Project, Scene, Storyboard, Workflow
from .store import (
    load_evidence,
    load_storyboard,
    new_id,
    save_evidence,
    save_project,
    save_storyboard,
)
from .storyboard import create_storyboard, validate_storyboard

DEMO_TEXT = (
    "We tested 120 samples. The treatment group had mean 12.5 and the control group had mean 10.0. "
    "The difference was significant (p = 0.003). Our method improved accuracy by 18%. "
    "No adverse events were observed."
)

CLAIM_FIELDS = {"text", "quote", "locator", "confidence", "caveats", "source_ids"}
SCENE_FIELDS = {"title", "duration", "narration", "on_screen_text", "claim_ids", "visual_type",
                "visual_prompt", "source_figure_ids", "citation", "transition", "ai_generated", "metadata"}


def update_claim(project_id: str, claim_id: str, updates: dict[str, Any]) -> dict[str, Any]:
    allowed = {k: v for k, v in updates.items() if k in CLAIM_FIELDS}
    if not allowed:
        raise ValueError(f"no editable claim fields supplied; allowed: {sorted(CLAIM_FIELDS)}")
    ledger = load_evidence(project_id)
    target = next((c for c in ledger.claims if c.id == claim_id), None)
    if target is None:
        raise FileNotFoundError(f"claim not found: {claim_id}")
    data = target.model_dump(mode="json")
    data.update(allowed)
    updated = Claim.model_validate(data)
    ledger.claims = [updated if c.id == claim_id else c for c in ledger.claims]
    save_evidence(project_id, ledger)
    return {"project_id": project_id, "claim": updated.model_dump(mode="json")}


def update_scene(project_id: str, scene_id: str, patch: dict[str, Any]) -> dict[str, Any]:
    allowed = {k: v for k, v in patch.items() if k in SCENE_FIELDS}
    if not allowed:
        raise ValueError(f"no editable scene fields supplied; allowed: {sorted(SCENE_FIELDS)}")
    board = load_storyboard(project_id)
    if board is None:
        raise FileNotFoundError("project has no storyboard")
    target = next((s for s in board.scenes if s.id == scene_id), None)
    if target is None:
        raise FileNotFoundError(f"scene not found: {scene_id}")
    data = target.model_dump(mode="json")
    data.update(allowed)
    updated = Scene.model_validate(data)
    scenes = [updated if s.id == scene_id else s for s in board.scenes]
    new_board = Storyboard(scenes=scenes, total_duration=0, aspect_ratio=board.aspect_ratio,
                           language=board.language, preset=board.preset)
    save_storyboard(project_id, new_board)
    return {"project_id": project_id, "scene": updated.model_dump(mode="json"),
            "storyboard": new_board.model_dump(mode="json"),
            "validation": validate_storyboard(project_id, new_board)}


def create_demo(workflow: str, name: str | None = None) -> dict[str, Any]:
    wf = Workflow(workflow)
    duration = 5 if wf == Workflow.GRAPHICAL_ABSTRACT else 30
    aspect_ratio = "9:16" if wf == Workflow.SOCIAL_SCIENCE else "16:9"
    project = Project(
        id=new_id("prj"), name=name or f"Demo {wf.value}", workflow=wf,
        duration=duration, aspect_ratio=aspect_ratio, budget_usd=5,
        metadata={"demo": True, "language": "zh-CN"},
    )
    save_project(project)
    ingest_sources(project.id, [{"type": "text", "title": "Synthetic demo source", "content": DEMO_TEXT}],
                   max_claims=5)
    board = create_storyboard(project.id, instruction="synthetic onboarding demo", max_claims=3)
    save_storyboard(project.id, board)
    validation = validate_storyboard(project.id, board)
    return {"project": project.model_dump(mode="json"), "storyboard": board.model_dump(mode="json"),
            "validation": validation}
