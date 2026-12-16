#!/usr/bin/env python3
"""Bohrium CLI wrappers for literature search and structured PDF parsing."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

from ..config import get_settings


def _run(args: list[str], timeout: int = 180) -> dict[str, Any]:
    cmd = [get_settings().bohr_bin, *args, "-o", "json", "--no-interactive", "--yes"]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                              timeout=timeout, check=True)
    except FileNotFoundError as exc:
        raise RuntimeError("Bohrium CLI not found; set BOHR_BIN or install bohr") from exc
    except subprocess.CalledProcessError as exc:
        raise RuntimeError(f"Bohrium CLI failed: {exc.stderr[:500] or exc.stdout[:500]}") from exc
    try:
        return json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"Bohrium CLI returned non-JSON output: {proc.stdout[:300]}") from exc


def search_papers(question: str, words: list[str], *, allow_paid: bool = False) -> dict[str, Any]:
    if not allow_paid:
        raise ValueError("Bohrium paper search is a paid operation; pass allow_paid=true explicitly")
    args = ["paper", "search", question]
    for word in words:
        args += ["--word", word]
    return _run(args)


def parse_pdf(path: str | Path, *, allow_paid: bool = False) -> dict[str, Any]:
    if not allow_paid:
        raise ValueError("Bohrium PDF parsing is a paid operation; pass allow_paid=true explicitly")
    return _run(["pdf", "parse", "--file", str(Path(path).resolve()), "--figure", "1", "--chart", "1",
                 "--equation", "1", "--table", "2", "--sync"], timeout=600)


def pdf_result(token: str) -> dict[str, Any]:
    return _run(["pdf", "result", token, "--objects", "--pages-dict", "--pages-tree",
                 "--formatted", "markdown"], timeout=300)
