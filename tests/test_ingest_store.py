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

def test_paper_ready_results_source_builds_evidence_and_figure(tmp_path):
    import json
    from pathlib import Path

    from PIL import Image

    png = tmp_path / "figure1.png"
    Image.new("RGB", (200, 120), "#F4F7FB").save(png)
    results = {
        "meta": {"tool": "paper-ready", "version": "1.1.0", "title": "Bridge demo"},
        "design": {"type": "two_independent", "outcome": "score", "n_total": 60},
        "primary_test": {"name": "Student's independent samples t-test", "statistic": -2.24, "df": 58,
                         "p_value": 0.029, "significant": True},
        "effect_size": {"name": "Hedges' g", "value": -0.57, "ci_low": -1.05, "ci_high": -0.107},
        "report_text": {
            "results_zh": "在 score 上，Control 组（mean ± SD = 50 ± 10，n = 30）与 Treated 组（mean ± SD = 58 ± 8，n = 30）相比，t(58) = -2.24，p = 0.029；Hedges' g = -0.57（95% CI [-1.05, -0.107]）。",
            "results_en": "For score, the Control group (mean ± SD = 50 ± 10, n = 30) was compared with the Treated group (mean ± SD = 58 ± 8, n = 30): t(58) = -2.24, p = 0.029; Hedges' g = -0.57 (95% CI [-1.05, -0.107]).",
        },
        "figure": {"caption": "Figure 1. Demo figure.", "files": {"png": str(png)}},
        "caveats": ["Observational data cannot establish causality."],
    }
    results_path = tmp_path / "results.json"
    results_path.write_text(json.dumps(results, ensure_ascii=False), encoding="utf-8")

    project = Project(id=new_id("prj"), name="Bridge", workflow=Workflow.GRAPHICAL_ABSTRACT,
                      aspect_ratio="16:9", duration=5)
    save_project(project)
    ledger = ingest_sources(project.id, [{"type": "paper_ready", "path": str(results_path)}], max_claims=8)
    assert len(ledger.sources) == 1
    src = ledger.sources[0]
    assert src.type == "paper_ready"
    assert src.metadata["design"] == "two_independent"
    assert src.metadata["paper_ready_version"] == "1.1.0"
    assert ledger.claims and all(c.source_ids == [src.id] for c in ledger.claims)
    assert any("0.029" in c.text for c in ledger.claims)
    assert len(ledger.figures) == 1
    fig = ledger.figures[0]
    assert fig.source_id == src.id and fig.caption == "Figure 1. Demo figure."
    assert Path(fig.path).is_file()

    from research_visual_mcp.store import save_storyboard
    from research_visual_mcp.storyboard import create_storyboard, validate_storyboard

    board = create_storyboard(project.id, max_claims=4)
    save_storyboard(project.id, board)
    validation = validate_storyboard(project.id, board)
    assert validation["passed"], validation["errors"]
