#!/usr/bin/env python3
"""Storyboard construction and evidence/accuracy validation."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from .models import Claim, Project, Scene, Storyboard, VisualType, Workflow
from .store import load_evidence, load_project


def _short(text: str, limit: int) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    return text if len(text) <= limit else text[: max(0, limit - 1)].rstrip() + "…"


def _source_label(project: Project, claim: Claim) -> str:
    labels = []
    for sid in claim.source_ids:
        src = next((s for s in project.evidence.sources if s.id == sid), None)
        if src:
            labels.append(f"{src.title or src.id} ({claim.locator})")
    return "; ".join(labels) or claim.locator


def _figure_for_claim(project: Project, claim: Claim) -> str | None:
    for fid in claim.source_ids:
        fig = next((f for f in project.evidence.figures if f.source_id == fid and f.path), None)
        if fig:
            return fig.id
    return None


def create_storyboard(project_id: str, *, scenes: list[dict[str, Any]] | None = None,
                      instruction: str = "", max_claims: int = 6) -> Storyboard:
    project = load_project(project_id)
    evidence = load_evidence(project_id)
    project.evidence = evidence
    if scenes is not None:
        board = Storyboard(scenes=[Scene.model_validate(s) for s in scenes], total_duration=0,
                           aspect_ratio=project.aspect_ratio, language=project.metadata.get("language", "zh-CN"),
                           preset=project.workflow.value)
    else:
        from .workflows.presets import build_preset
        board = build_preset(project, instruction=instruction, max_claims=max_claims)
    return board


def validate_storyboard(project_id: str, storyboard: Storyboard) -> dict[str, Any]:
    project = load_project(project_id)
    evidence = load_evidence(project_id)
    errors: list[str] = []
    warnings: list[str] = []
    checks: list[dict[str, Any]] = []

    def check(name: str, ok: bool, detail: str, warning: bool = False) -> None:
        checks.append({"name": name, "pass": bool(ok), "detail": detail})
        if not ok:
            (warnings if warning else errors).append(f"{name}: {detail}")

    check("non_empty", bool(storyboard.scenes), "storyboard has at least one scene")
    ranges = {
        Workflow.PAPER_EXPLAINER.value: (30, 300),
        Workflow.GRAPHICAL_ABSTRACT.value: (1, 30),
        Workflow.TALK_VISUALS.value: (10, 600),
        Workflow.SOCIAL_SCIENCE.value: (15, 90),
    }
    lo, hi = ranges.get(project.workflow.value, (1, 600))
    check("duration_range", lo <= storyboard.total_duration <= hi,
          f"total {storyboard.total_duration}s not in {lo}..{hi}s", warning=True)
    allowed_ratios = {
        Workflow.PAPER_EXPLAINER.value: {"16:9", "9:16", "1:1"},
        Workflow.GRAPHICAL_ABSTRACT.value: {"16:9", "4:3", "1:1"},
        Workflow.TALK_VISUALS.value: {"16:9"},
        Workflow.SOCIAL_SCIENCE.value: {"9:16", "16:9"},
    }
    check("aspect_ratio", storyboard.aspect_ratio in allowed_ratios.get(project.workflow.value, set()),
          f"aspect ratio {storyboard.aspect_ratio} is unusual for {project.workflow.value}", warning=True)

    claim_map = {c.id: c for c in evidence.claims}
    figure_map = {f.id: f for f in evidence.figures}
    used_claims = set()
    number_re = re.compile(r"(?<![A-Za-z0-9_])-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?")
    for scene in storyboard.scenes:
        scene_claims = []
        for cid in scene.claim_ids:
            if cid not in claim_map:
                errors.append(f"{scene.id}: unknown claim {cid}")
            else:
                used_claims.add(cid)
                scene_claims.append(claim_map[cid])
        if scene_claims and not scene.citation:
            errors.append(f"{scene.id}: claim-based scene missing citation")
        if scene_claims:
            allowed_text = " ".join(c.text + " " + c.quote for c in scene_claims)
            allowed_numbers = {float(x) for x in number_re.findall(allowed_text)}
            for tok in number_re.findall(scene.narration + " " + scene.on_screen_text):
                try:
                    val = float(tok)
                except ValueError:
                    continue
                if not any(abs(val - x) < 1e-9 for x in allowed_numbers):
                    errors.append(f"{scene.id}: number {tok} is not present in supporting claims")
        if scene.visual_type == VisualType.SOURCE_FIGURE:
            if not scene.source_figure_ids:
                errors.append(f"{scene.id}: source_figure scene has no figure ids")
            for fid in scene.source_figure_ids:
                fig = figure_map.get(fid)
                if not fig:
                    errors.append(f"{scene.id}: unknown figure {fid}")
                elif not fig.path or not Path(fig.path).exists():
                    errors.append(f"{scene.id}: figure file missing for {fid}")
        elif scene.visual_type == VisualType.CODE_DIAGRAM:
            if not scene.visual_prompt.strip():
                errors.append(f"{scene.id}: code_diagram scene missing visual_prompt")
        elif scene.visual_type == VisualType.AI_BROLL:
            if not scene.ai_generated:
                errors.append(f"{scene.id}: ai_broll scene must be marked ai_generated")
            prompt = scene.visual_prompt.lower()
            if "decorative" not in prompt and "conceptual" not in prompt:
                warnings.append(f"{scene.id}: AI b-roll prompt should state decorative/conceptual use only")
            forbidden = ("data chart", "microscopy", "gel electrophoresis", "molecule structure", "plot")
            negated = any(k in prompt for k in ("no ", "without ", "not ", "never "))
            if not negated and any(k in prompt for k in forbidden):
                errors.append(f"{scene.id}: AI b-roll must not imitate scientific data/figures")

    if project.workflow in {Workflow.PAPER_EXPLAINER, Workflow.SOCIAL_SCIENCE, Workflow.GRAPHICAL_ABSTRACT}:
        check("evidence_present", bool(evidence.claims), "at least one evidence claim is required")
        if evidence.claims:
            coverage = len(used_claims) / len(evidence.claims)
            check("claim_coverage", coverage >= 0.5, f"only {coverage:.0%} of claims are used", warning=True)
    if project.workflow in {Workflow.PAPER_EXPLAINER, Workflow.SOCIAL_SCIENCE}:
        for scene in storyboard.scenes:
            if scene.visual_type not in {VisualType.TITLE, VisualType.TRANSITION} and not scene.narration.strip():
                warnings.append(f"{scene.id}: video scene has no narration")

    return {"project_id": project_id, "passed": not errors, "score": round(
        sum(1 for c in checks if c["pass"]) / max(1, len(checks)), 3),
        "errors": errors, "warnings": warnings, "checks": checks,
        "used_claims": sorted(used_claims), "total_claims": len(evidence.claims)}
