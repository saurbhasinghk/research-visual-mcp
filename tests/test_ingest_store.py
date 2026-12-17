from __future__ import annotations

from research_visual_mcp.ingest.evidence import ingest_sources
from research_visual_mcp.models import Project, Workflow
from research_visual_mcp.store import load_evidence, load_project, new_id, save_project


def test_project_and_text_evidence_roundtrip():
    project = Project(id=new_id("prj"), name="Test", workflow=Workflow.PAPER_EXPLAINER, duration=30)
    save_project(project)
    ledger = ingest_sources(project.id, [{
        "type": "text",
        "title": "Fixture paper",
        "content": "We tested 100 samples. The method improved accuracy by 20% (p = 0.01). No adverse events were observed.",
    }], max_claims=5)
    loaded = load_project(project.id)
    assert loaded.id == project.id
    assert len(ledger.sources) == 1
    assert ledger.claims
    assert all(c.source_ids == [ledger.sources[0].id] for c in ledger.claims)
    assert load_evidence(project.id).claims


def test_sentence_split_preserves_decimals_and_p_values():
    from research_visual_mcp.ingest.evidence import _sentences
    parts = _sentences("The difference was significant (p = 0.003). We tested 120 samples. Mean was 12.5.")
    assert parts == ["The difference was significant (p = 0.003).", "We tested 120 samples.", "Mean was 12.5."]
