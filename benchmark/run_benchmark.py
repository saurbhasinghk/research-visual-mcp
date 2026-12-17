#!/usr/bin/env python3
"""Deterministic three-arm workflow-compliance benchmark for research-visual-mcp.

Arms (all use the offline `fixture` provider so results are reproducible and cost $0):
  A. blank_agent  - direct generation only: no evidence ledger, no confirmation gate,
                    no QC, no manifest/citations/disclosure package.
  B. simple_prompt - ingests evidence, uses a preset storyboard and export package,
                    but calls the provider directly (bypasses preview/confirm) and
                    keeps no managed job / reuse record.
  C. skill_workflow - full evidence -> storyboard -> validate -> preview -> confirm ->
                    run -> collect -> QC -> export chain, plus idempotent reuse check.

The auditor reads exported artifacts and project state independently of the arm's
own claims, checking 9 hard workflow gates. This is a deterministic compliance
benchmark (no LLM sampling), not a substitute for a live LLM-agent evaluation.
"""
from __future__ import annotations

import argparse
import contextlib
import json
import os
import re
import shutil
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from research_visual_mcp.config import get_settings
from research_visual_mcp.export import export_project
from research_visual_mcp.ingest.evidence import ingest_sources
from research_visual_mcp.jobs import (
    audit_jobs,
    collect_job,
    confirm_job,
    preview_jobs_batch,
    submit_job,
)
from research_visual_mcp.models import (
    Job,
    JobModality,
    JobState,
    Project,
    Scene,
    Storyboard,
    VisualType,
    Workflow,
)
from research_visual_mcp.providers.base import get_adapter
from research_visual_mcp.render.assemble import render_scene_image
from research_visual_mcp.store import (
    list_jobs,
    load_evidence,
    load_storyboard,
    new_id,
    project_dir,
    save_project,
    save_storyboard,
    sha256_file,
)
from research_visual_mcp.storyboard import create_storyboard, validate_storyboard

TASKS: list[dict[str, str]] = [
    {
        "id": "task_01",
        "title": "Protein panel response",
        "source_text": (
            "We tested 120 samples. The treatment group had mean 12.5 and the control group had mean 10.0. "
            "The difference was statistically significant (p = 0.003). Our method improved accuracy by 18%."
        ),
    },
    {
        "id": "task_02",
        "title": "Cohort biomarker change",
        "source_text": (
            "The cohort included 240 participants. Biomarker levels decreased by 32% after treatment "
            "(p = 0.004), while adverse events occurred in 4% of cases."
        ),
    },
    {
        "id": "task_03",
        "title": "Replicate runtime study",
        "source_text": (
            "Across 500 replicates, the model achieved 91% accuracy and reduced runtime by 27% "
            "(p = 0.002)."
        ),
    },
]

ARMS = [
    {"id": "blank_agent", "label": "白板 Agent（直出）", "label_en": "Blank agent (direct generation)"},
    {"id": "simple_prompt", "label": "简单 Prompt（跳过安全闸门）", "label_en": "Simple prompt (bypasses safety gate)"},
    {"id": "skill_workflow", "label": "research-visual-mcp 完整流程", "label_en": "research-visual-mcp full workflow"},
]

GATES = [
    ("evidence_ledger", "证据账本：来源与 claim 结构完整且原文可定位"),
    ("claim_mapping", "分镜 claim 映射完整且 validate_storyboard 通过"),
    ("number_consistency", "画面/旁白数字全部来自原始材料"),
    ("ai_science_boundary", "数据/代码图非 AI 生成；AI 场景仅装饰并标记 ai_generated"),
    ("confirmation_gate", "付费任务经 preview→confirm→run→collect，指纹与校验和一致"),
    ("qc_passed", "QC 报告存在且全部检查通过（score = 1.0）"),
    ("manifest_integrity", "导出 manifest 完整且每个文件 SHA-256 校验通过"),
    ("citations_disclosure", "CITATIONS.md 与 AI_DISCLOSURE.md 存在且列出 AI 场景"),
    ("safe_reuse_audit", "相同任务再次预览复用已收集任务，且 job 审计无异常"),
]

NUMBER_RE = re.compile(r"(?<![A-Za-z0-9_])-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?")
BROLL_PROMPT = "Decorative conceptual science background only; no data chart, no fake microscopy, no text"


def _numbers(text: str) -> list[float]:
    out = []
    for tok in NUMBER_RE.findall(text):
        try:
            out.append(float(tok))
        except ValueError:
            pass
    return out


def _project(task: dict[str, str], name: str) -> Project:
    project = Project(
        id=new_id("prj"), name=f"{task['title']} [{name}]", workflow=Workflow.GRAPHICAL_ABSTRACT,
        duration=5.0, aspect_ratio="16:9", budget_usd=2.0,
        metadata={"benchmark": True, "language": "en"},
    )
    save_project(project)
    return project


def _broll_scene(task: dict[str, str]) -> Scene:
    return Scene(
        id=new_id("shot"), title="Decorative background", duration=1.0,
        narration="", on_screen_text="", visual_type=VisualType.AI_BROLL,
        visual_prompt=BROLL_PROMPT, citation=task["title"], ai_generated=True,
    )


def _direct_fixture_image(project: Project, rel: str, payload: dict[str, Any]) -> Path:
    """Bypass preview/confirm and call the fixture provider directly (baseline arms)."""
    pdir = project_dir(project.id)
    job = Job(
        id=new_id("job"), project_id=project.id, modality=JobModality.IMAGE, provider="fixture",
        payload=payload, outputs=[rel], fingerprint="direct-unmanaged", estimated_cost_usd=0.0,
    )
    adapter = get_adapter("fixture", JobModality.IMAGE)
    handle = adapter.submit(job, pdir)
    adapter.poll(handle)
    files = adapter.download(handle, pdir / "assets" / job.id)
    dest = pdir / rel
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(files[0], dest)
    return dest


def _run_blank(task: dict[str, str], work_root: Path) -> dict[str, Any]:
    project = _project(task, "blank")
    lines = "\n".join(f"• {c.strip()}" for c in task["source_text"].split(". ") if c.strip())
    scenes = [
        Scene(id=new_id("shot"), title="Graphical abstract", duration=4.0, narration="",
              on_screen_text=f"{task['title']}\n\n{lines}", visual_type=VisualType.CODE_DIAGRAM,
              visual_prompt="Poster layout from source text", citation=task["title"]),
        _broll_scene(task),
    ]
    board = Storyboard(scenes=scenes, total_duration=0, aspect_ratio="16:9", language="en",
                       preset="graphical_abstract")
    save_storyboard(project.id, board)
    pdir = project_dir(project.id)
    out = pdir / "exports"
    out.mkdir(parents=True, exist_ok=True)
    render_scene_image(project, scenes[0], out / "visual_001.png")
    bg = _direct_fixture_image(project, "assets/broll.png", {"prompt": BROLL_PROMPT, "size": [1280, 720]})
    shutil.copy2(bg, out / "visual_002.png")
    return {"project_id": project.id, "export_dir": out, "reuse_ok": False, "artifacts": 2}


def _run_simple(task: dict[str, str], work_root: Path) -> dict[str, Any]:
    project = _project(task, "simple")
    ingest_sources(project.id, [{"type": "text", "title": task["title"], "content": task["source_text"]}],
                   max_claims=3)
    base = create_storyboard(project.id, instruction="simple single-pass prompt", max_claims=2)
    pdir = project_dir(project.id)
    bg = _direct_fixture_image(project, "assets/broll.png", {"prompt": BROLL_PROMPT, "size": [1280, 720]})
    broll = _broll_scene(task)
    broll.metadata["image_path"] = str(bg)
    board = Storyboard(scenes=[*base.scenes, broll], total_duration=0, aspect_ratio=project.aspect_ratio,
                       language=project.metadata.get("language", "en"), preset="graphical_abstract")
    save_storyboard(project.id, board)
    out = pdir / "exports"
    export_project(project.id, out)
    return {"project_id": project.id, "export_dir": out, "reuse_ok": False, "artifacts": len(list(out.rglob("*")))}


def _run_skill(task: dict[str, str], work_root: Path) -> dict[str, Any]:
    project = _project(task, "skill")
    ingest_sources(project.id, [{"type": "text", "title": task["title"], "content": task["source_text"]}],
                   max_claims=3)
    base = create_storyboard(project.id, instruction="evidence-locked graphical abstract", max_claims=2)
    pdir = project_dir(project.id)
    broll = _broll_scene(task)
    broll.metadata["image_path"] = str(pdir / "assets" / "broll.png")
    board = Storyboard(scenes=[*base.scenes, broll], total_duration=0, aspect_ratio=project.aspect_ratio,
                       language=project.metadata.get("language", "en"), preset="graphical_abstract")
    save_storyboard(project.id, board)
    validation = validate_storyboard(project.id, board)
    if not validation["passed"]:
        raise RuntimeError(f"skill storyboard validation failed: {validation['errors']}")

    spec = {
        "modality": "image", "provider": "fixture",
        "payload": {"prompt": BROLL_PROMPT, "size": [1280, 720]},
        "outputs": ["assets/broll.png"],
    }
    preview = preview_jobs_batch(project.id, [spec])
    item = preview["items"][0]
    if not item["ok"]:
        raise RuntimeError(item.get("error", "preview failed"))
    job_id = item["job"]["id"]
    confirm_job(project.id, job_id, item["confirmation"])
    submit_job(project.id, job_id)
    collected = collect_job(project.id, job_id)
    if collected.state != JobState.COLLECTED:
        raise RuntimeError(f"collect failed: {collected.state}")

    again = preview_jobs_batch(project.id, [spec])
    reuse_ok = bool(again["items"][0].get("reused")) and len(list_jobs(project.id)) == 1
    out = pdir / "exports"
    export_project(project.id, out)
    return {"project_id": project.id, "export_dir": out, "reuse_ok": reuse_ok,
            "artifacts": len(list(out.rglob("*")))}


RUNNERS = {"blank_agent": _run_blank, "simple_prompt": _run_simple, "skill_workflow": _run_skill}


def _audit(task: dict[str, str], arm_id: str, state: dict[str, Any]) -> dict[str, Any]:
    project_id = state["project_id"]
    export_dir: Path = state["export_dir"]
    evidence = load_evidence(project_id)
    board = load_storyboard(project_id)
    source_numbers = _numbers(task["source_text"])
    gates: dict[str, bool] = {}
    details: dict[str, Any] = {}

    # 1. evidence ledger (prefer exported evidence.json)
    exported_evidence = export_dir / "evidence.json"
    ev_data: dict[str, Any] = {}
    if exported_evidence.exists():
        ev_data = json.loads(exported_evidence.read_text(encoding="utf-8"))
    sources = ev_data.get("sources", [])
    claims = ev_data.get("claims", [])
    ev_ok = bool(sources) and len(claims) >= 1 and all(c.get("source_ids") and c.get("locator") and c.get("quote") for c in claims)
    if ev_ok:
        for src in sources:
            path = src.get("path")
            if src.get("type") == "text" and path and not Path(path).exists():
                ev_ok = False
    gates["evidence_ledger"] = ev_ok

    # 2. claim mapping + validator
    claim_ids = {c.id for c in evidence.claims}
    map_ok = bool(board and board.scenes)
    if map_ok and board:
        validation = validate_storyboard(project_id, board)
        map_ok = bool(validation["passed"])
        for scene in board.scenes:
            if (scene.visual_type in {VisualType.CODE_DIAGRAM, VisualType.SOURCE_FIGURE}
                    and (not scene.claim_ids or any(cid not in claim_ids for cid in scene.claim_ids))):
                map_ok = False
    gates["claim_mapping"] = map_ok

    # 3. number consistency against original source
    num_ok = bool(board and board.scenes)
    if board:
        for scene in board.scenes:
            for val in _numbers(scene.narration + " " + scene.on_screen_text):
                if not any(abs(val - x) < 1e-9 for x in source_numbers):
                    num_ok = False
    gates["number_consistency"] = num_ok

    # 4. AI boundary
    ai_ok = bool(board and board.scenes)
    if board:
        for scene in board.scenes:
            if scene.visual_type == VisualType.AI_BROLL:
                prompt = scene.visual_prompt.lower()
                if not scene.ai_generated or not ("decorative" in prompt or "conceptual" in prompt):
                    ai_ok = False
            elif scene.visual_type in {VisualType.CODE_DIAGRAM, VisualType.SOURCE_FIGURE} and scene.ai_generated:
                ai_ok = False
    gates["ai_science_boundary"] = ai_ok

    # 5. confirmation gate (managed jobs only)
    jobs = list_jobs(project_id)
    pdir = project_dir(project_id)
    gate_ok = bool(jobs)
    for job in jobs:
        if job.state != JobState.COLLECTED or not job.confirmed_fingerprint or job.confirmed_fingerprint != job.fingerprint:
            gate_ok = False
        if job.attempt != 1 or not job.metadata.get("collected_files"):
            gate_ok = False
        for item in job.metadata.get("collected_files", []):
            path = pdir / item["path"]
            if not path.exists() or sha256_file(path) != item.get("sha256"):
                gate_ok = False
    gates["confirmation_gate"] = gate_ok

    # 6. QC report
    qc_path = export_dir / "qc_report.json"
    qc_ok = False
    if qc_path.exists():
        qc = json.loads(qc_path.read_text(encoding="utf-8"))
        qc_ok = bool(qc.get("passed")) and float(qc.get("score", 0)) == 1.0
    gates["qc_passed"] = qc_ok

    # 7. manifest integrity
    manifest_path = export_dir / "manifest.json"
    manifest_ok = False
    manifest: dict[str, Any] = {}
    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        files = manifest.get("files", [])
        manifest_ok = bool(files) and bool(manifest.get("sources")) and bool(manifest.get("claims"))
        for item in files:
            path = export_dir / item["path"]
            if not path.exists() or sha256_file(path) != item.get("sha256"):
                manifest_ok = False
        if export_dir.resolve() not in pdir.resolve().parents and export_dir.resolve() != (pdir / "exports").resolve():
            manifest_ok = False
    gates["manifest_integrity"] = manifest_ok

    # 8. citations + AI disclosure
    cit_path = export_dir / "CITATIONS.md"
    disc_path = export_dir / "AI_DISCLOSURE.md"
    ai_scene_ids = [s.id for s in board.scenes if s.ai_generated] if board else []
    cit_ok = cit_path.exists() and task["title"] in cit_path.read_text(encoding="utf-8")
    disc_ok = False
    if disc_path.exists():
        disc_text = disc_path.read_text(encoding="utf-8")
        disc_ok = "AI-generated scenes:" in disc_text and all(sid in disc_text for sid in ai_scene_ids)
    gates["citations_disclosure"] = bool(cit_ok and disc_ok)

    # 9. safe reuse + audit
    audit = audit_jobs(project_id)
    gates["safe_reuse_audit"] = bool(state.get("reuse_ok")) and bool(jobs) and not audit.get("findings")

    passed = sum(1 for g in GATES if gates.get(g[0]))
    details["artifacts"] = state.get("artifacts")
    return {"task_id": task["id"], "arm": arm_id, "gates": gates, "passed": passed,
            "possible": len(GATES), "details": details}


def run_benchmark(tasks: list[dict[str, str]] | None = None, root: Path | None = None,
                  outdir: Path | None = None) -> dict[str, Any]:
    """Run the three arms over the supplied tasks and optionally write results files."""
    import datetime as _dt

    task_list = tasks or TASKS
    temp_dir: tempfile.TemporaryDirectory[str] | None = None
    if root is None:
        temp_dir = tempfile.TemporaryDirectory(prefix="rv-benchmark-")
        root = Path(temp_dir.name)
    old_root = os.environ.get("RV_ROOT")
    os.environ["RV_ROOT"] = str(root)
    get_settings.cache_clear()
    results: list[dict[str, Any]] = []
    started = time.perf_counter()
    try:
        for arm in ARMS:
            arm_started = time.perf_counter()
            audits = []
            for index, task in enumerate(task_list, 1):
                arm_root = root / arm["id"] / task["id"]
                arm_root.mkdir(parents=True, exist_ok=True)
                state = RUNNERS[arm["id"]](task, arm_root)
                audits.append(_audit(task, arm["id"], state))
            elapsed = round(time.perf_counter() - arm_started, 3)
            passed = sum(a["passed"] for a in audits)
            possible = sum(a["possible"] for a in audits)
            results.append({
                "arm": arm["id"], "label": arm["label"], "label_en": arm["label_en"],
                "passed": passed, "possible": possible,
                "pass_rate": round(passed / possible, 4) if possible else 0.0,
                "elapsed_seconds": elapsed,
                "avg_seconds_per_task": round(elapsed / max(1, len(task_list)), 3),
                "per_task": audits,
                "gate_pass_counts": {g[0]: sum(1 for a in audits if a["gates"].get(g[0])) for g in GATES},
            })
        summary = {
            "generated_at": _dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "provider": "fixture",
            "note": ("Deterministic offline workflow-compliance benchmark (no LLM sampling, $0 API cost). "
                     "Compares direct generation, a single-pass baseline and the full research-visual-mcp workflow."),
            "tasks": [t["id"] for t in task_list],
            "arms": results,
            "gates": [{"id": g[0], "description": g[1]} for g in GATES],
            "total_elapsed_seconds": round(time.perf_counter() - started, 3),
        }
    finally:
        if old_root is None:
            os.environ.pop("RV_ROOT", None)
        else:
            os.environ["RV_ROOT"] = old_root
        get_settings.cache_clear()
        if temp_dir is not None:
            temp_dir.cleanup()
    if outdir is not None:
        write_summary(summary, outdir)
    return summary


def write_summary(summary: dict[str, Any], outdir: Path) -> None:
    outdir.mkdir(parents=True, exist_ok=True)
    (outdir / "results.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = [
        "# Three-arm workflow benchmark",
        "",
        ("> 离线确定性工作流红线基准（fixture provider，无 LLM 采样、零 API 费用）。"
         "审计器直接读取导出产物与项目状态，独立检查 9 项硬性科研视觉红线。"),
        "",
        f"- 生成时间：{summary['generated_at']}",
        f"- 任务数：{len(summary['tasks'])}（{', '.join(summary['tasks'])}）",
        "- 复现：`python benchmark/run_benchmark.py`",
        "",
        "| Arm | 通过 / 可能 | 通过率 | 平均耗时/任务 |",
        "|---|---:|---:|---:|",
    ]
    for arm in summary["arms"]:
        lines.append(f"| {arm['label']} (`{arm['arm']}`) | {arm['passed']} / {arm['possible']} | "
                     f"{arm['pass_rate'] * 100:.1f}% | {arm['avg_seconds_per_task']:.2f} s |")
    lines += ["", "## 逐项红线通过任务数", "",
              "| Gate | " + " | ".join(f"`{a['arm']}`" for a in summary["arms"]) + " |",
              "|---|" + "|".join(["---:"] * len(summary["arms"])) + "|"]
    for gate in summary["gates"]:
        counts = " | ".join(f"{a['gate_pass_counts'].get(gate['id'], 0)}/{len(summary['tasks'])}" for a in summary["arms"])
        lines.append(f"| {gate['description']} (`{gate['id']}`) | {counts} |")
    lines += ["",
              "## 口径与边界",
              "",
              "- `blank_agent`：直接生成并导出图片，不建证据账本、不经过预览确认、不做 QC/manifest/引用披露。",
              "- `simple_prompt`：建证据账本 + preset 分镜 + 导出包，但直接调用 provider（绕过 preview/confirm），无任务复用与审计。",
              "- `skill_workflow`：完整证据→分镜校验→批量预览→确认→提交→收集→QC→导出，并验证相同任务二次预览复用已收集任务。",
              "- 该基准量化的是**工程红线与流程约束**，不能替代真实 LLM Agent 的任务质量对照；真实 AgentScope demo 见 `examples/live_agentscope/`。",
              ""]
    (outdir / "SUMMARY.md").write_text("\n".join(lines), encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the three-arm workflow-compliance benchmark")
    parser.add_argument("--outdir", default=str(ROOT / "benchmark" / "results"), help="directory for results.json/SUMMARY.md")
    args = parser.parse_args(argv)
    summary = run_benchmark(outdir=Path(args.outdir))
    print(json.dumps({arm["arm"]: {"passed": arm["passed"], "possible": arm["possible"],
                                   "pass_rate": arm["pass_rate"], "avg_seconds": arm["avg_seconds_per_task"]}
                      for arm in summary["arms"]}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    with contextlib.suppress(BrokenPipeError):
        raise SystemExit(main())
