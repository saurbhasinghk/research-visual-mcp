from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_three_arm_benchmark_gradient(tmp_path):
    outdir = tmp_path / "bench"
    proc = subprocess.run(
        [sys.executable, str(ROOT / "benchmark" / "run_benchmark.py"), "--outdir", str(outdir)],
        check=False, cwd=str(ROOT), capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    assert proc.returncode == 0, proc.stderr[-1000:]
    data = json.loads((outdir / "results.json").read_text(encoding="utf-8"))
    rates = {arm["arm"]: arm["pass_rate"] for arm in data["arms"]}
    assert rates["blank_agent"] < rates["simple_prompt"] < rates["skill_workflow"]
    assert rates["skill_workflow"] == 1.0
    assert (outdir / "SUMMARY.md").exists()
    assert len(data["tasks"]) == 3 and len(data["gates"]) == 9

def test_llm_benchmark_helpers_parse_fenced_json():
    sys.path.insert(0, str(ROOT / "benchmark"))
    import run_llm_three_arm as llm

    raw = 'Here is the plan:\n```json\n{"scenes": [{"title": "A", "on_screen_text": "n = 120", ' \
          '"narration": "", "citation": "Source"}]}\n```'
    parsed = llm._extract_json(raw)
    assert parsed is not None
    clean = llm._clean_scenes(parsed)
    assert len(clean) == 1 and clean[0]["citation"] == "Source"
    assert llm._extract_json("not json at all") is None
    assert llm._clean_scenes({"scenes": [{"title": ""}]}) == []
