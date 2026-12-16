#!/usr/bin/env python3
"""Atomic JSON project store and filesystem helpers."""
from __future__ import annotations

import hashlib
import json
import os
import re
import threading
import uuid
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, TypeVar

from pydantic import BaseModel

from .config import get_settings
from .models import EvidenceLedger, Job, Project, Storyboard, utc_now

T = TypeVar("T", bound=BaseModel)
_LOCK = threading.RLock()
_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


def _safe_id(value: str) -> str:
    if not _ID_RE.fullmatch(value or ""):
        raise ValueError(f"unsafe id: {value!r}")
    return value


def project_dir(project_id: str) -> Path:
    return get_settings().projects_dir / _safe_id(project_id)


def _atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".tmp-{os.getpid()}-{uuid.uuid4().hex[:8]}")
    try:
        with open(tmp, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            tmp.unlink(missing_ok=True)


def atomic_write_json(path: Path, obj: Any) -> None:
    payload = json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=False).encode("utf-8")
    _atomic_write(path, payload)


def read_json(path: Path, default: Any = None) -> Any:
    if not path.exists():
        return default
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def _save_model(path: Path, model: BaseModel) -> None:
    with _LOCK:
        atomic_write_json(path, model.model_dump(mode="json"))


def _load_model(path: Path, cls: type[T]) -> T | None:
    data = read_json(path)
    return cls.model_validate(data) if data is not None else None


def save_project(project: Project) -> None:
    project.updated_at = utc_now()
    _save_model(project_dir(project.id) / "project.json", project)


def load_project(project_id: str) -> Project:
    p = _load_model(project_dir(project_id) / "project.json", Project)
    if p is None:
        raise FileNotFoundError(f"project not found: {project_id}")
    return p


def list_projects() -> list[Project]:
    out: list[Project] = []
    root = get_settings().projects_dir
    if not root.exists():
        return out
    for d in sorted(root.iterdir()):
        if d.is_dir() and (d / "project.json").exists():
            p = _load_model(d / "project.json", Project)
            if p:
                out.append(p)
    return out


def save_evidence(project_id: str, evidence: EvidenceLedger) -> None:
    _save_model(project_dir(project_id) / "evidence.json", evidence)
    project = load_project(project_id)
    project.evidence = evidence
    save_project(project)


def load_evidence(project_id: str) -> EvidenceLedger:
    p = _load_model(project_dir(project_id) / "evidence.json", EvidenceLedger)
    if p is not None:
        return p
    return load_project(project_id).evidence


def save_storyboard(project_id: str, storyboard: Storyboard) -> None:
    _save_model(project_dir(project_id) / "storyboard.json", storyboard)
    project = load_project(project_id)
    project.storyboard = storyboard
    save_project(project)


def load_storyboard(project_id: str) -> Storyboard | None:
    p = _load_model(project_dir(project_id) / "storyboard.json", Storyboard)
    if p is not None:
        return p
    return load_project(project_id).storyboard


def jobs_dir(project_id: str) -> Path:
    return project_dir(project_id) / "jobs"


def save_job(job: Job) -> None:
    _save_model(jobs_dir(job.project_id) / f"{_safe_id(job.id)}.json", job)


def load_job(project_id: str, job_id: str) -> Job:
    job = _load_model(jobs_dir(project_id) / f"{_safe_id(job_id)}.json", Job)
    if job is None:
        raise FileNotFoundError(f"job not found: {project_id}/{job_id}")
    return job


def list_jobs(project_id: str) -> list[Job]:
    out: list[Job] = []
    d = jobs_dir(project_id)
    if not d.exists():
        return out
    for p in sorted(d.glob("*.json")):
        job = _load_model(p, Job)
        if job:
            out.append(job)
    return out


def project_spent_usd(project_id: str) -> float:
    return round(sum(j.spent_usd for j in list_jobs(project_id)), 6)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def canonical_fingerprint(payload: Any) -> str:
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return sha256_bytes(raw)


def append_log(message: str, **fields: Any) -> None:
    path = get_settings().logs_dir / "events.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    record = {"ts": datetime.now(UTC).isoformat(), "message": message, **fields}
    with _LOCK, open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")


def iter_files(root: Path, suffixes: Iterable[str] | None = None) -> list[Path]:
    if not root.exists():
        return []
    allowed = {s.lower() for s in suffixes} if suffixes else None
    out = []
    for p in root.rglob("*"):
        if p.is_file() and (allowed is None or p.suffix.lower() in allowed):
            out.append(p)
    return sorted(out)
