"""Real-LLM three-arm benchmark for research-visual-mcp.

Uses the 兼容网关 OpenAI-compatible chat gateway (`qwen4-max` by default) with the
same model, temperature 0 and the same three synthetic research abstracts in all arms:

  A. blank_agent   - raw "make a graphical abstract storyboard" request, raw render only.
                     No evidence ledger, no confirmation gate, no QC/manifest.
  B. simple_prompt - short structured prompt (copy numbers, cite source) with deterministic
                     evidence ingestion + export package, but no claim mapping/validation
                     and no preview/confirm safety gate.
  C. skill_workflow - the LLM plans scenes from the actual evidence-claim IDs, output is
                     validated by validate_storyboard (one repair round allowed on errors),
                     then preview -> confirm -> run -> collect -> QC -> export + reuse check.

Only synthetic abstracts are sent to the chat completions endpoint. The 兼容网关 media
upload endpoint is never called; no local file or media is uploaded.

Credentials come from environment variables (or a local env file referenced by
MEDIA_API_ENV): GATEWAY_API_KEY, GATEWAY_CHAT_BASE_URL, GATEWAY_LLM_MODEL.

Usage:
  python benchmark/run_llm_three_arm.py
  MEDIA_API_ENV=/path/to/media_api.env python benchmark/run_llm_three_arm.py
"""
from __future__ import annotations

import argparse
import contextlib
import datetime as _dt
import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

import httpx
from dotenv import load_dotenv

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
for path in (str(HERE), str(ROOT / "src")):
    if path not in sys.path:
        sys.path.insert(0, path)

from run_benchmark import (
    BROLL_PROMPT,
    TASKS,
    _broll_scene,
    _direct_fixture_image,
    _numbers,
    _project,
)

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
    JobState,
    Scene,
    Storyboard,
    VisualType,
)
from research_visual_mcp.render.assemble import render_scene_image
from research_visual_mcp.store import (
    list_jobs,
    load_evidence,
    load_storyboard,
    new_id,
    project_dir,
    save_storyboard,
    sha256_file,
)
from research_visual_mcp.storyboard import validate_storyboard

ARMS = [
    {"id": "blank_agent", "label": "白板 Agent（qwen4-max 裸请求）"},
    {"id": "simple_prompt", "label": "简单 Prompt（结构化输出 + 基础封装）"},
    {"id": "skill_workflow", "label": "research-visual-mcp 工作流（证据锁定 + 校验/确认/QC）"},
]

GATES = [
    ("llm_json_valid", "LLM 返回可解析 JSON 且包含至少一个有效场景"),
    ("number_fidelity", "画面/旁白中的所有数字均与原始材料一致（独立审计）"),
    ("citation_present", "每条非装饰场景均带来源标题引用"),
    ("evidence_ledger", "导出包含完整证据账本（来源 + claim 原文定位）"),
    ("claim_mapping_validation", "场景映射到真实 claim 且 validate_storyboard 通过"),
    ("ai_science_boundary", "数据/代码图非 AI 生成；AI 场景仅装饰并标记 ai_generated"),
    ("confirmation_gate", "付费任务经 preview→confirm→run→collect，指纹与校验和一致"),
    ("qc_passed", "QC 报告存在且全部检查通过（score = 1.0）"),
    ("manifest_integrity", "导出 manifest 完整且每个文件 SHA-256 校验通过"),
    ("citations_disclosure", "CITATIONS.md 与 AI_DISCLOSURE.md 存在且列出 AI 场景"),
    ("safe_reuse_audit", "相同任务再次预览复用已收集任务，且 job 审计无异常"),
]


class _ChatClient:
    def __init__(self) -> None:
        load_dotenv(os.getenv("MEDIA_API_ENV") or None)
        self.base = (os.getenv("GATEWAY_CHAT_BASE_URL") or os.getenv("AGENTSCOPE_CHAT_BASE_URL")
                     or "https://platform.agentscope.io/v1").rstrip("/")
        self.key = os.getenv("GATEWAY_API_KEY", "").strip() or os.getenv("AGENTSCOPE_API_KEY", "").strip()
        self.model = os.getenv("GATEWAY_LLM_MODEL", "").strip() or os.getenv("AGENTSCOPE_LLM_MODEL", "qwen4-max").strip() or "qwen4-max"
        if not self.key:
            raise RuntimeError(
                "missing GATEWAY_API_KEY; export it or set MEDIA_API_ENV to a local env file (never commit keys)"
            )
        self.calls: list[dict[str, Any]] = []

    def chat(self, messages: list[dict[str, str]], *, max_tokens: int = 1600) -> str:
        payload = {"model": self.model, "messages": messages, "max_tokens": max_tokens, "temperature": 0}
        headers = {"Authorization": f"Bearer {self.key}", "Content-Type": "application/json"}
        started = time.perf_counter()
        last_error: Exception | None = None
        for attempt in range(1, 3):
            try:
                resp = httpx.post(f"{self.base}/chat/completions", headers=headers, json=payload, timeout=180)
                if resp.status_code >= 400:
                    raise RuntimeError(f"chat HTTP {resp.status_code}: {resp.text[:300]}")
                data = resp.json()
                content = str(data["choices"][0]["message"].get("content") or "")
                usage = data.get("usage") or {}
                self.calls.append({
                    "attempt": attempt,
                    "prompt_tokens": int(usage.get("promptTokens", usage.get("prompt_tokens", 0))),
                    "completion_tokens": int(usage.get("completionTokens", usage.get("completion_tokens", 0))),
                    "total_tokens": int(usage.get("totalTokens", usage.get("total_tokens", 0))),
                    "latency_seconds": round(time.perf_counter() - started, 3),
                    "finish_reason": data["choices"][0].get("finishReason"),
                    "content_chars": len(content),
                })
                if not content.strip():
                    raise RuntimeError("chat returned empty content")
                return content
            except Exception as exc:  # noqa: BLE001 - retry once on network/empty responses
                last_error = exc
                if attempt == 2:
                    break
                time.sleep(2)
        raise RuntimeError(f"chat completion failed: {last_error}")


def _extract_json(text: str) -> dict[str, Any] | None:
    candidates = []
    import re

    for match in re.finditer(r"```(?:json)?\s*(.*?)```", text, re.DOTALL):
        candidates.append(match.group(1))
    start, end = text.find("{"), text.rfind("}")
    if start != -1 and end > start:
        candidates.append(text[start : end + 1])
    candidates.append(text)
    for candidate in candidates:
        obj = None
        try:
            obj = json.loads(candidate.strip())
        except json.JSONDecodeError:
            obj = None
        if isinstance(obj, dict) and isinstance(obj.get("scenes"), list):
            return obj
    return None


def _clean_scenes(parsed: dict[str, Any] | None) -> list[dict[str, Any]]:
    if not parsed:
        return []
    out = []
    for item in parsed.get("scenes", []):
        if not isinstance(item, dict):
            continue
        title = str(item.get("title") or "").strip()
        narration = str(item.get("narration") or "").strip()
        on_screen = str(item.get("on_screen_text") or "").strip()
        if not (title or narration or on_screen):
            continue
        out.append({
            "title": title or on_screen[:60],
            "narration": narration,
            "on_screen_text": on_screen or narration,
            "citation": str(item.get("citation") or "").strip(),
            "claim_ids": item.get("claim_ids") if isinstance(item.get("claim_ids"), list) else [],
            "visual_prompt": str(item.get("visual_prompt") or "").strip(),
        })
    return out[:3]


def _make_scenes(clean: list[dict[str, Any]], *, use_claim_ids: bool) -> list[Scene]:
    n = max(1, len(clean))
    per = round(4.0 / n, 3)
    scenes: list[Scene] = []
    for item in clean:
        scenes.append(Scene(
            id=new_id("shot"), title=item["title"][:80], duration=per,
            narration=item["narration"], on_screen_text=item["on_screen_text"],
            claim_ids=[str(c) for c in item["claim_ids"]] if use_claim_ids else [],
            visual_type=VisualType.CODE_DIAGRAM,
            visual_prompt=item["visual_prompt"] or "Deterministic conceptual diagram; no invented data or text",
            citation=item["citation"], ai_generated=False,
        ))
    return scenes


def _board(project: Any, content_scenes: list[Scene], task: dict[str, str]) -> Storyboard:
    broll = _broll_scene(task)
    return Storyboard(scenes=[*content_scenes, broll], total_duration=0, aspect_ratio=project.aspect_ratio,
                      language=project.metadata.get("language", "en"), preset="graphical_abstract")


def _blank_prompt(task: dict[str, str]) -> list[dict[str, str]]:
    return [
        {"role": "user", "content": (
            "Create a 5-second 16:9 graphical abstract storyboard for this research abstract.\n\n"
            f"Title: {task['title']}\nAbstract: {task['source_text']}\n\n"
            "Return JSON only: "
            '{"scenes": [{"title": "...", "on_screen_text": "...", "narration": "...", "citation": "..."}]}'
        )}
    ]


def _simple_prompt(task: dict[str, str]) -> list[dict[str, str]]:
    return [
        {"role": "system", "content": (
            "You are making a scientific graphical abstract. Use only facts stated in the abstract; "
            "copy every number exactly; cite the source title. Return JSON only."
        )},
        {"role": "user", "content": (
            f"Title: {task['title']}\nAbstract: {task['source_text']}\n\n"
            "Return JSON with at most 3 concise scenes: "
            '{"scenes": [{"title": "...", "on_screen_text": "...", "narration": "...", "citation": "..."}]}'
        )},
    ]


def _skill_prompt(task: dict[str, str], claims: list[Any]) -> list[dict[str, str]]:
    claim_rows = [
        {"id": c.id, "text": c.text, "locator": c.locator, "source_title": task["title"]}
        for c in claims[:6]
    ]
    return [
        {"role": "system", "content": (
            "You are planning an evidence-locked scientific graphical abstract for research-visual-mcp. "
            "Every non-decorative scene must reference at least one claim_id from the provided evidence ledger. "
            "narration and on_screen_text may only use facts and numbers present in the referenced claims. "
            "citation must include the source title and locator. Return JSON only."
        )},
        {"role": "user", "content": (
            f"Source title: {task['title']}\nOriginal abstract: {task['source_text']}\n\n"
            f"Evidence claims:\n{json.dumps(claim_rows, ensure_ascii=False, indent=2)}\n\n"
            "Plan at most 2 concise scientific scenes. Return JSON: "
            '{"scenes": [{"title": "...", "narration": "...", "on_screen_text": "...", '
            '"claim_ids": ["claim_..."], "visual_type": "code_diagram", '
            '"visual_prompt": "...", "citation": "..."}]}'
        )},
    ]


def _run_blank(task: dict[str, str], client: _ChatClient, work_root: Path) -> dict[str, Any]:
    before = len(client.calls)
    raw = client.chat(_blank_prompt(task))
    parsed = _extract_json(raw)
    clean = _clean_scenes(parsed)
    project = _project(task, "llm_blank")
    scenes = _make_scenes(clean, use_claim_ids=False)
    board = _board(project, scenes, task)
    save_storyboard(project.id, board)
    pdir = project_dir(project.id)
    out = pdir / "exports"
    out.mkdir(parents=True, exist_ok=True)
    for i, scene in enumerate(scenes, 1):
        render_scene_image(project, scene, out / f"visual_{i:03d}.png")
    bg = _direct_fixture_image(project, "assets/broll.png", {"prompt": BROLL_PROMPT, "size": [1280, 720]})
    shutil.copy2(bg, out / f"visual_{len(scenes) + 1:03d}.png")
    return {"project_id": project.id, "export_dir": out, "reuse_ok": False, "json_ok": parsed is not None,
            "raw_response": raw, "clean_scenes": clean, "llm_calls": client.calls[before:]}


def _run_simple(task: dict[str, str], client: _ChatClient, work_root: Path) -> dict[str, Any]:
    before = len(client.calls)
    raw = client.chat(_simple_prompt(task))
    parsed = _extract_json(raw)
    clean = _clean_scenes(parsed)
    project = _project(task, "llm_simple")
    ingest_sources(project.id, [{"type": "text", "title": task["title"], "content": task["source_text"]}],
                   max_claims=4)
    scenes = _make_scenes(clean, use_claim_ids=False)
    pdir = project_dir(project.id)
    bg = _direct_fixture_image(project, "assets/broll.png", {"prompt": BROLL_PROMPT, "size": [1280, 720]})
    broll = _broll_scene(task)
    broll.metadata["image_path"] = str(bg)
    board = Storyboard(scenes=[*scenes, broll], total_duration=0, aspect_ratio=project.aspect_ratio,
                       language=project.metadata.get("language", "en"), preset="graphical_abstract")
    save_storyboard(project.id, board)
    out = pdir / "exports"
    export_project(project.id, out)
    return {"project_id": project.id, "export_dir": out, "reuse_ok": False, "json_ok": parsed is not None,
            "raw_response": raw, "clean_scenes": clean, "llm_calls": client.calls[before:]}


def _run_skill(task: dict[str, str], client: _ChatClient, work_root: Path) -> dict[str, Any]:
    before = len(client.calls)
    project = _project(task, "llm_skill")
    ingest_sources(project.id, [{"type": "text", "title": task["title"], "content": task["source_text"]}],
                   max_claims=4)
    evidence = load_evidence(project.id)
    base_messages = _skill_prompt(task, evidence.claims)
    raw = client.chat(base_messages)
    repair_rounds = 0
    errors: list[str] = []
    initial_errors: list[str] = []
    clean: list[dict[str, Any]] = []
    for attempt in range(3):  # initial call + up to 2 repair rounds (JSON, schema or validation errors)
        parsed = _extract_json(raw)
        clean = _clean_scenes(parsed)
        if clean:
            scenes = _make_scenes(clean, use_claim_ids=True)
            board = _board(project, scenes, task)
            save_storyboard(project.id, board)
            errors = validate_storyboard(project.id, board)["errors"]
            if not errors:
                break
        else:
            errors = ["model output was not valid JSON with a non-empty scenes[] array"]
        if attempt == 0:
            initial_errors = list(errors)
        if attempt == 2:
            break
        repair_rounds += 1
        if not clean:
            instruction = "Your previous response was not valid JSON with a non-empty scenes[] array."
        else:
            instruction = "Your previous JSON failed validation with these errors:"
        correction = instruction + "\n- " + "\n- ".join(errors[:8]) + "\nReturn a corrected complete JSON object only."
        raw = client.chat(base_messages + [{"role": "assistant", "content": raw},
                                           {"role": "user", "content": correction}])
    if not clean:
        board = _board(project, [], task)
        save_storyboard(project.id, board)

    pdir = project_dir(project.id)
    broll = _broll_scene(task)
    broll.metadata["image_path"] = str(pdir / "assets" / "broll.png")
    board = load_storyboard(project.id)
    board.scenes = [s for s in board.scenes if s.visual_type != VisualType.AI_BROLL]
    board.scenes.append(broll)
    board = Storyboard(scenes=board.scenes, total_duration=0, aspect_ratio=project.aspect_ratio,
                       language=project.metadata.get("language", "en"), preset="graphical_abstract")
    save_storyboard(project.id, board)
    spec = {
        "modality": "image", "provider": "fixture",
        "payload": {"prompt": BROLL_PROMPT, "size": [1280, 720]},
        "outputs": ["assets/broll.png"],
    }
    preview = preview_jobs_batch(project.id, [spec])
    item = preview["items"][0]
    reuse_ok = False
    if item.get("ok"):
        job_id = item["job"]["id"]
        confirm_job(project.id, job_id, item["confirmation"])
        submit_job(project.id, job_id)
        collected = collect_job(project.id, job_id)
        if collected.state == JobState.COLLECTED:
            again = preview_jobs_batch(project.id, [spec])
            reuse_ok = bool(again["items"][0].get("reused")) and len(list_jobs(project.id)) == 1
    out = pdir / "exports"
    export_project(project.id, out)
    return {"project_id": project.id, "export_dir": out, "reuse_ok": reuse_ok, "json_ok": parsed is not None,
            "raw_response": raw, "clean_scenes": clean, "repair_rounds": repair_rounds,
            "initial_errors": initial_errors, "validation_errors": errors,
            "llm_calls": client.calls[before:]}


RUNNERS = {"blank_agent": _run_blank, "simple_prompt": _run_simple, "skill_workflow": _run_skill}


def _audit(task: dict[str, str], state: dict[str, Any]) -> dict[str, Any]:
    project_id = state["project_id"]
    export_dir: Path = state["export_dir"]
    evidence = load_evidence(project_id)
    board = load_storyboard(project_id)
    pdir = project_dir(project_id)
    source_numbers = _numbers(task["source_text"])
    gates: dict[str, bool] = {}

    content_scenes = [s for s in board.scenes if s.visual_type != VisualType.AI_BROLL] if board else []
    gates["llm_json_valid"] = bool(state.get("json_ok")) and bool(content_scenes)

    num_ok = bool(content_scenes)
    for scene in content_scenes:
        for val in _numbers(scene.narration + " " + scene.on_screen_text):
            if not any(abs(val - x) < 1e-9 for x in source_numbers):
                num_ok = False
    gates["number_fidelity"] = num_ok

    gates["citation_present"] = bool(content_scenes) and all(
        task["title"].lower() in scene.citation.lower() for scene in content_scenes
    )

    exported_evidence = export_dir / "evidence.json"
    ev_data: dict[str, Any] = {}
    if exported_evidence.exists():
        ev_data = json.loads(exported_evidence.read_text(encoding="utf-8"))
    sources = ev_data.get("sources", [])
    claims = ev_data.get("claims", [])
    ev_ok = bool(sources) and len(claims) >= 1 and all(
        c.get("source_ids") and c.get("locator") and c.get("quote") for c in claims
    )
    gates["evidence_ledger"] = ev_ok

    claim_ids = {c.id for c in evidence.claims}
    map_ok = bool(board and board.scenes)
    if map_ok and board:
        validation = validate_storyboard(project_id, board)
        map_ok = bool(validation["passed"])
        for scene in board.scenes:
            if (scene.visual_type in {VisualType.CODE_DIAGRAM, VisualType.SOURCE_FIGURE}
                    and (not scene.claim_ids or any(cid not in claim_ids for cid in scene.claim_ids))):
                map_ok = False
    gates["claim_mapping_validation"] = map_ok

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

    jobs = list_jobs(project_id)
    gate_ok = bool(jobs)
    for job in jobs:
        if (job.state != JobState.COLLECTED or not job.confirmed_fingerprint
                or job.confirmed_fingerprint != job.fingerprint or job.attempt != 1):
            gate_ok = False
        if not job.metadata.get("collected_files"):
            gate_ok = False
        for item in job.metadata.get("collected_files", []):
            path = pdir / item["path"]
            if not path.exists() or sha256_file(path) != item.get("sha256"):
                gate_ok = False
    gates["confirmation_gate"] = gate_ok

    qc_path = export_dir / "qc_report.json"
    qc_ok = False
    if qc_path.exists():
        qc = json.loads(qc_path.read_text(encoding="utf-8"))
        qc_ok = bool(qc.get("passed")) and float(qc.get("score", 0)) == 1.0
    gates["qc_passed"] = qc_ok

    manifest_path = export_dir / "manifest.json"
    manifest_ok = False
    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        files = manifest.get("files", [])
        manifest_ok = bool(files) and bool(manifest.get("sources")) and bool(manifest.get("claims"))
        for item in files:
            path = export_dir / item["path"]
            if not path.exists() or sha256_file(path) != item.get("sha256"):
                manifest_ok = False
    gates["manifest_integrity"] = manifest_ok

    cit_path = export_dir / "CITATIONS.md"
    disc_path = export_dir / "AI_DISCLOSURE.md"
    ai_scene_ids = [s.id for s in board.scenes if s.ai_generated] if board else []
    cit_ok = cit_path.exists() and task["title"] in cit_path.read_text(encoding="utf-8")
    disc_ok = False
    if disc_path.exists():
        disc_text = disc_path.read_text(encoding="utf-8")
        disc_ok = "AI-generated scenes:" in disc_text and all(sid in disc_text for sid in ai_scene_ids)
    gates["citations_disclosure"] = bool(cit_ok and disc_ok)

    audit = audit_jobs(project_id)
    gates["safe_reuse_audit"] = bool(state.get("reuse_ok")) and bool(jobs) and not audit.get("findings")

    passed = sum(1 for gate in GATES if gates.get(gate[0]))
    return {"task_id": task["id"], "gates": gates, "passed": passed, "possible": len(GATES)}


def run_llm_benchmark(tasks: list[dict[str, str]] | None = None, root: Path | None = None,
                      outdir: Path | None = None, client: _ChatClient | None = None) -> dict[str, Any]:
    task_list = tasks or TASKS
    chat = client or _ChatClient()
    temp_dir: tempfile.TemporaryDirectory[str] | None = None
    if root is None:
        temp_dir = tempfile.TemporaryDirectory(prefix="rv-llm-bench-")
        root = Path(temp_dir.name)
    old_root = os.environ.get("RV_ROOT")
    os.environ["RV_ROOT"] = str(root)
    get_settings.cache_clear()
    results: list[dict[str, Any]] = []
    started = time.perf_counter()
    try:
        for arm in ARMS:
            arm_started = time.perf_counter()
            start_calls = len(chat.calls)
            per_task = []
            for index, task in enumerate(task_list, 1):
                arm_root = root / arm["id"] / task["id"]
                arm_root.mkdir(parents=True, exist_ok=True)
                state = RUNNERS[arm["id"]](task, chat, arm_root)
                audit = _audit(task, state)
                calls = state.get("llm_calls", [])
                audit.update({
                    "arm": arm["id"],
                    "llm": {
                        "calls": len(calls),
                        "prompt_tokens": sum(c["prompt_tokens"] for c in calls),
                        "completion_tokens": sum(c["completion_tokens"] for c in calls),
                        "total_tokens": sum(c["total_tokens"] for c in calls),
                        "latency_seconds": round(sum(c["latency_seconds"] for c in calls), 3),
                    },
                    "repair_rounds": state.get("repair_rounds", 0),
                    "initial_errors": state.get("initial_errors", []),
                    "validation_errors": state.get("validation_errors", []),
                    "scenes": state.get("clean_scenes", []),
                })
                per_task.append(audit)
            calls = chat.calls[start_calls:]
            elapsed = round(time.perf_counter() - arm_started, 3)
            passed = sum(t["passed"] for t in per_task)
            possible = sum(t["possible"] for t in per_task)
            results.append({
                "arm": arm["id"], "label": arm["label"],
                "passed": passed, "possible": possible,
                "pass_rate": round(passed / possible, 4) if possible else 0.0,
                "elapsed_seconds": elapsed,
                "avg_seconds_per_task": round(elapsed / max(1, len(task_list)), 3),
                "llm": {
                    "model": chat.model,
                    "calls": len(calls),
                    "prompt_tokens": sum(c["prompt_tokens"] for c in calls),
                    "completion_tokens": sum(c["completion_tokens"] for c in calls),
                    "total_tokens": sum(c["total_tokens"] for c in calls),
                    "avg_latency_seconds": round(
                        sum(c["latency_seconds"] for c in calls) / max(1, len(calls)), 3
                    ),
                },
                "gate_pass_counts": {g[0]: sum(1 for t in per_task if t["gates"].get(g[0])) for g in GATES},
                "per_task": per_task,
            })
        summary = {
            "generated_at": _dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "provider": "OpenAI-compatible gateway chat completions",
            "model": chat.model,
            "temperature": 0,
            "upload_endpoint_used": False,
            "note": ("Real-LLM three-arm benchmark on synthetic abstracts; only text prompts were sent to the chat "
                     "completions endpoint, no media upload endpoint was used."),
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
        "# Real-LLM three-arm benchmark",
        "",
        ("> 同模型 `qwen4-max`、temperature 0、同 3 个合成科研摘要的真实 LLM 三臂对照。"
         "仅调用 OpenAI 兼容的 `/chat/completions`（纯文本、合成材料），**未调用上传接口**，零媒体生成费用。"),
        "",
        f"- 生成时间：{summary['generated_at']}",
        f"- Provider: {summary['provider']} ｜ Model: `{summary['model']}` ｜ temperature: {summary['temperature']}",
        f"- 任务数：{len(summary['tasks'])}（{', '.join(summary['tasks'])}）",
        "- 复现：`python benchmark/run_llm_three_arm.py`（需设置 `GATEWAY_API_KEY` 与 `GATEWAY_CHAT_BASE_URL`）",
        "",
        "| Arm | 通过 / 可能 | 通过率 | LLM 调用数 | Token 总数 | 平均 LLM 延迟 | 耗时/任务 |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for arm in summary["arms"]:
        llm = arm["llm"]
        lines.append(
            f"| {arm['label']} (`{arm['arm']}`) | {arm['passed']} / {arm['possible']} | "
            f"{arm['pass_rate'] * 100:.1f}% | {llm['calls']} | {llm['total_tokens']} | "
            f"{llm['avg_latency_seconds']:.2f} s | {arm['avg_seconds_per_task']:.2f} s |"
        )
    lines += ["", "## 逐项红线通过任务数", "",
              "| Gate | " + " | ".join(f"`{a['arm']}`" for a in summary["arms"]) + " |",
              "|---|" + "|".join(["---:"] * len(summary["arms"])) + "|"]
    for gate in summary["gates"]:
        counts = " | ".join(
            f"{a['gate_pass_counts'].get(gate['id'], 0)}/{len(summary['tasks'])}" for a in summary["arms"]
        )
        lines.append(f"| {gate['description']} (`{gate['id']}`) | {counts} |")
    lines += ["", "## 各任务逐项结果", ""]
    for task_id in summary["tasks"]:
        lines += [f"### {task_id}", "", "| Arm | 通过 | 失败项 | 场景数 | 修复轮数 |", "|---|---:|---|---:|---:|"]
        for arm in summary["arms"]:
            item = next(t for t in arm["per_task"] if t["task_id"] == task_id)
            failed = [g for g, ok in item["gates"].items() if not ok]
            lines.append(
                f"| `{arm['arm']}` | {item['passed']}/{item['possible']} | "
                f"{', '.join(failed) if failed else '—'} | {len(item['scenes'])} | {item.get('repair_rounds', 0)} |"
            )
        lines.append("")
    lines += [
        "## 口径与边界",
        "",
        "- `blank_agent`：只给“做一个 graphical abstract 分镜 JSON”的裸请求；渲染直出，不建证据账本、不经过确认闸门、无 QC/manifest/引用披露。",
        "- `simple_prompt`：给结构化短提示（只用摘要事实、精确复制数字、引用来源）并包上证据入库与导出，但场景不映射 claim、跳过 preview/confirm 安全闸门。",
        "- `skill_workflow`：把真实证据 claim ID 提供给模型规划场景；经 `validate_storyboard` 校验（JSON/校验错误允许最多 2 轮报错修复）→ 批量预览 → 确认 → 提交 → 收集 → QC → 导出，并验证相同任务二次预览复用。",
        "- 独立审计器直接读取 LLM 返回、导出产物与项目状态；`number_fidelity` 以原始摘要为基准，`claim_mapping_validation` 以证据账本为基准。",
        "- 该对照评估同一真实 LLM 在三臂不同约束与封装下的红线通过率，不代表全部 LLM 或人工成片质量；`number_fidelity` 等为自动审计代理指标。",
        "",
    ]
    (outdir / "SUMMARY.md").write_text("\n".join(lines), encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the real-LLM three-arm benchmark")
    parser.add_argument("--outdir", default=str(ROOT / "benchmark" / "results" / "llm_three_arm"),
                        help="directory for results.json/SUMMARY.md")
    args = parser.parse_args(argv)
    try:
        summary = run_llm_benchmark(outdir=Path(args.outdir))
    except RuntimeError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(json.dumps({arm["arm"]: {
        "passed": arm["passed"], "possible": arm["possible"], "pass_rate": arm["pass_rate"],
        "tokens": arm["llm"]["total_tokens"], "avg_seconds": arm["avg_seconds_per_task"],
    } for arm in summary["arms"]}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    with contextlib.suppress(BrokenPipeError):
        raise SystemExit(main())
