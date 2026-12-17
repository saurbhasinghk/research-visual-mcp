from __future__ import annotations

import pytest

from research_visual_mcp.ingest.evidence import ingest_sources
from research_visual_mcp.models import Project, Workflow
from research_visual_mcp.store import new_id, save_project, save_storyboard
from research_visual_mcp.storyboard import create_storyboard, validate_storyboard


def _project(workflow: Workflow, ratio: str = "16:9"):
    p = Project(id=new_id("prj"), name="Story", workflow=workflow, duration=30, aspect_ratio=ratio)
    save_project(p)
    ingest_sources(p.id, [{"type": "text", "title": "Paper", "content":
        "We tested 120 samples. Treatment mean was 12.5 and control mean was 10.0. The difference was significant (p = 0.003)."}], max_claims=5)
    return p


@pytest.mark.parametrize("workflow,ratio", [
    (Workflow.PAPER_EXPLAINER, "16:9"),
    (Workflow.GRAPHICAL_ABSTRACT, "16:9"),
    (Workflow.TALK_VISUALS, "16:9"),
    (Workflow.SOCIAL_SCIENCE, "9:16"),
])
def test_all_presets_validate(workflow, ratio):
    p = _project(workflow, ratio)
    board = create_storyboard(p.id, max_claims=3)
    save_storyboard(p.id, board)
    result = validate_storyboard(p.id, board)
    assert result["passed"], result["errors"]


def test_tampered_number_is_rejected():
    p = _project(Workflow.PAPER_EXPLAINER)
    board = create_storyboard(p.id, max_claims=2)
    claim_scene = next(s for s in board.scenes if s.claim_ids)
    claim_scene.narration += " The accuracy was 99.9%."
    result = validate_storyboard(p.id, board)
    assert not result["passed"]
    assert any("99.9" in e for e in result["errors"])


def test_preset_display_text_does_not_cut_numbers(tmp_path):
    from research_visual_mcp.ingest.evidence import ingest_sources
    from research_visual_mcp.models import Project, Workflow
    from research_visual_mcp.store import load_evidence, new_id, save_project
    from research_visual_mcp.storyboard import create_storyboard, validate_storyboard

    p = Project(id=new_id("prj"), name="Truncation guard", workflow=Workflow.GRAPHICAL_ABSTRACT,
                aspect_ratio="16:9", duration=5)
    save_project(p)
    text = ("The difference was statistically significant (p = 0.003). "
            "Our method improved accuracy by 18% in a long validation sentence that is deliberately padded "
            "so that naive truncation at one hundred and twenty characters would otherwise cut a number 0.003.")
    ingest_sources(p.id, [{"type": "text", "title": "T", "content": text}], max_claims=4)
    claims = load_evidence(p.id).claims
    assert any("0.003" in c.text for c in claims)
    board = create_storyboard(p.id, max_claims=4)
    result = validate_storyboard(p.id, board)
    assert result["passed"], result["errors"]
    joined = "\n".join(s.on_screen_text for s in board.scenes)
    assert "0.003" in joined
    assert "p = 0.\n" not in joined
