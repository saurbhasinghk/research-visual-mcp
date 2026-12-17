"""Source ingestion and evidence-ledger construction."""
from __future__ import annotations

import html
import json
import re
import shutil
from pathlib import Path
from typing import Any

import httpx

from ..models import Claim, EvidenceLedger, FigureAsset, Source
from ..store import load_project, new_id, project_dir, save_evidence
from .local import LocalDocument, ingest_path


def _strip_html(text: str) -> str:
    text = re.sub(r"(?is)<(script|style).*?>.*?</\1>", " ", text)
    text = re.sub(r"(?s)<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


def _crossref(doi: str) -> dict[str, Any]:
    url = f"https://api.crossref.org/works/{doi}"
    with httpx.Client(timeout=30, follow_redirects=True, headers={"User-Agent": "research-visual-mcp/0.1"}) as client:
        resp = client.get(url)
    resp.raise_for_status()
    return resp.json()["message"]


def _bohr_text(obj: dict[str, Any]) -> str:
    if isinstance(obj.get("content"), str):
        return obj["content"]
    if isinstance(obj.get("text"), str):
        return obj["text"]
    chunks: list[str] = []

    def walk(x: Any) -> None:
        if isinstance(x, dict):
            for k, v in x.items():
                if k.lower() in {"text", "content", "markdown"} and isinstance(v, str):
                    chunks.append(v)
                else:
                    walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)

    walk(obj)
    return "\n\n".join(chunks)


def _paragraphs(text: str) -> list[str]:
    out = []
    for block in re.split(r"\n\s*\n+", text):
        block = re.sub(r"\s+", " ", block).strip()
        if block:
            out.append(block)
    return out


def _sentences(text: str) -> list[str]:
    """Split sentences without breaking decimal numbers such as 0.003 or 12.5."""
    parts = re.split(r"(?<=[。！？])|(?<=[.!?])(?=\s|$)", text)
    return [p.strip() for p in parts if p.strip()]


def _claim_score(sentence: str) -> int:
    s = sentence.lower()
    score = 0
    if re.search(r"\d", sentence):
        score += 3
    if re.search(r"\b(p|ci|mean|sd|n)\s*[=<>]|%\s*[=+]", s):
        score += 3
    for kw in ("significant", "show", "demonstrate", "result", "conclusion", "propose", "method",
               "increase", "decrease", "improve", "reduce", "we ", "our ", "表明", "结果", "结论",
               "提出", "方法", "提高", "降低", "增加", "减少", "显著", "优于", "首次"):
        if kw in s:
            score += 2
    if 20 <= len(sentence) <= 500:
        score += 1
    return score


def _build_claims(source: Source, text: str, pages: list[str], max_claims: int) -> list[Claim]:
    candidates = []
    if pages and len(pages) > 1:
        for page_no, page in enumerate(pages, 1):
            for para_no, para in enumerate(_paragraphs(page), 1):
                for sent in _sentences(para):
                    candidates.append((_claim_score(sent), sent, f"page {page_no}, paragraph {para_no}"))
    else:
        for para_no, para in enumerate(_paragraphs(text), 1):
            for sent in _sentences(para):
                candidates.append((_claim_score(sent), sent, f"paragraph {para_no}"))
    candidates = [c for c in candidates if c[0] > 0]
    candidates.sort(key=lambda x: -x[0])
    selected = candidates[:max_claims]
    # restore source order by locator where possible
    def _loc_key(item):
        m = re.search(r"page (\d+), paragraph (\d+)", item[2])
        if m:
            return (0, int(m.group(1)), int(m.group(2)))
        m = re.search(r"paragraph (\d+)", item[2])
        return (1, int(m.group(1)) if m else 0, 0)
    selected.sort(key=_loc_key)
    return [Claim(id=f"claim_{source.id}_{i:03d}", text=sent, source_ids=[source.id],
                  locator=locator, quote=sent, confidence=0.75)
            for i, (_, sent, locator) in enumerate(selected, 1)]


def ingest_sources(project_id: str, sources: list[dict[str, Any]], *, allow_paid: bool = False,
                   max_claims: int = 16) -> EvidenceLedger:
    project = load_project(project_id)
    pdir = project_dir(project_id)
    source_dir = pdir / "sources"
    figure_dir = source_dir / "figures"
    source_dir.mkdir(parents=True, exist_ok=True)
    figure_dir.mkdir(parents=True, exist_ok=True)
    ledger = project.evidence.model_copy(deep=True)

    for spec in sources:
        stype = spec.get("type", "file")
        doc: LocalDocument | None = None
        bridge_figure: tuple[Path, str] | None = None
        if stype == "file":
            doc = ingest_path(spec["path"], figure_dir)
            source = Source(id=new_id("src"), type="file", path=str(Path(spec["path"]).resolve()),
                            title=doc.title or Path(spec["path"]).stem, authors=doc.authors,
                            year=doc.year, license=spec.get("license"), rights_note=spec.get("rights_note"),
                            metadata=doc.metadata)
            text = doc.text
            pages = doc.pages
        elif stype == "text":
            text = str(spec["content"])
            pages = [text]
            source = Source(id=new_id("src"), type="text", title=spec.get("title", "Untitled text"),
                            authors=spec.get("authors", []), license=spec.get("license"),
                            rights_note=spec.get("rights_note"))
        elif stype == "doi":
            doi = str(spec["value"]).strip()
            meta = _crossref(doi)
            title = (meta.get("title") or [doi])[0]
            authors = [" ".join(filter(None, [a.get("given"), a.get("family")])) for a in meta.get("author", [])]
            year = None
            for key in ("published-print", "published-online", "issued"):
                parts = (meta.get(key) or {}).get("date-parts", [])
                if parts and parts[0]:
                    year = int(parts[0][0])
                    break
            abstract = re.sub(r"<[^>]+>", " ", str(meta.get("abstract", "")))
            text = f"{title}\n\n{abstract}".strip()
            pages = [text]
            source = Source(id=new_id("src"), type="doi", title=title, authors=authors, year=year,
                            doi=doi, url=spec.get("url") or f"https://doi.org/{doi}",
                            license=meta.get("license", [None])[0] if meta.get("license") else None,
                            rights_note="Verify publisher rights before reusing figures or full text", metadata=meta)
        elif stype == "url":
            url = str(spec["value"])
            with httpx.Client(timeout=40, follow_redirects=True, headers={"User-Agent": "research-visual-mcp/0.1"}) as client:
                resp = client.get(url)
            resp.raise_for_status()
            text = _strip_html(resp.text)
            pages = [text]
            source = Source(id=new_id("src"), type="url", url=url, title=spec.get("title", url),
                            license=spec.get("license"), rights_note=spec.get("rights_note"))
        elif stype == "bohr_pdf":
            if not allow_paid:
                raise ValueError("bohr_pdf source requires allow_paid=true")
            from .bohr import parse_pdf, pdf_result
            parsed = parse_pdf(spec["path"], allow_paid=True)
            token = parsed.get("token") or parsed.get("task_id") or parsed.get("id")
            if not token:
                raise RuntimeError("Bohrium PDF parse returned no token")
            result = pdf_result(str(token))
            text = _bohr_text(result)
            pages = [text]
            doc = LocalDocument(text=text, pages=pages, title=spec.get("title", Path(spec["path"]).stem))
            source = Source(id=new_id("src"), type="bohr_pdf", path=str(Path(spec["path"]).resolve()),
                            title=doc.title, metadata={"bohr_token": token}, rights_note=spec.get("rights_note"))
        elif stype == "paper_ready":
            results_path = Path(str(spec.get("path") or spec.get("value") or "")).expanduser()
            if not results_path.is_file():
                raise FileNotFoundError(f"paper_ready results.json not found: {results_path}")
            try:
                data = json.loads(results_path.read_text(encoding="utf-8"))
            except json.JSONDecodeError as exc:
                raise ValueError(f"paper_ready source is not valid JSON: {results_path}") from exc
            if not isinstance(data, dict) or not (
                (data.get("meta") or {}).get("tool") == "paper-ready"
                or "primary_test" in data or "design" in data
            ):
                raise ValueError("paper_ready source must be a results.json produced by paper-ready")
            meta = data.get("meta") or {}
            title = str(spec.get("title") or meta.get("title") or f"paper-ready analysis: {results_path.stem}")
            rt = data.get("report_text") or {}
            parts = [title]
            zh = str(rt.get("results_zh") or "").strip()
            en = str(rt.get("results_en") or "").strip()
            if zh:
                parts.append(zh)
            if en:
                parts.append(en)
            if not zh and not en:
                pt = data.get("primary_test") or {}
                es = data.get("effect_size") or {}
                design = data.get("design") or {}
                bits: list[str] = []
                if pt.get("name"):
                    bits.append(f"Primary test: {pt['name']}")
                if pt.get("statistic") is not None:
                    bits.append(f"statistic = {pt['statistic']}")
                if pt.get("p_value") is not None:
                    bits.append(f"p = {pt['p_value']}")
                if es.get("name"):
                    bits.append(f"{es['name']} = {es.get('value')}")
                if es.get("ci_low") is not None and es.get("ci_high") is not None:
                    bits.append(f"95% CI [{es.get('ci_low')}, {es.get('ci_high')}]")
                if design.get("n_total") is not None:
                    bits.append(f"n = {design['n_total']}")
                if bits:
                    parts.append("; ".join(bits) + ".")
            caveats = [str(c) for c in (data.get("caveats") or []) if c]
            if caveats:
                parts.append("Caveats: " + " ".join(caveats[:3]))
            figure = data.get("figure") or {}
            caption = str(figure.get("caption") or "").strip()
            if caption:
                parts.append(caption)
            text = "\n\n".join(parts)
            pages = [text]
            source = Source(
                id=new_id("src"), type="paper_ready", path=str(results_path.resolve()), title=title,
                license=spec.get("license"),
                rights_note=spec.get("rights_note") or "Derived from user-owned paper-ready output",
                metadata={
                    "paper_ready_version": meta.get("version"),
                    "design": (data.get("design") or {}).get("type"),
                    "traceability_rate": (data.get("traceability") or {}).get("rate"),
                    "caveats": caveats[:3],
                },
            )
            png = str((figure.get("files") or {}).get("png") or "").strip()
            if png:
                candidates = [Path(png), results_path.parent / png, results_path.parent / Path(png).name]
                for candidate in candidates:
                    if candidate.is_file():
                        bridge_figure = (candidate.resolve(), caption)
                        break
        else:
            raise ValueError(f"unknown source type: {stype}")

        text_path = source_dir / f"{source.id}.txt"
        text_path.write_text(text, encoding="utf-8")
        source.path = source.path or str(text_path)
        ledger.sources.append(source)
        ledger.claims.extend(_build_claims(source, text, pages, max_claims=max_claims))

        if doc:
            for idx, fig in enumerate(doc.figures, 1):
                dest = figure_dir / f"{source.id}_{idx}{fig.suffix or '.png'}"
                shutil.copy2(fig, dest)
                page_no = None
                m = re.search(r"_p(\d+)_", fig.name)
                if m:
                    page_no = int(m.group(1))
                ledger.figures.append(FigureAsset(id=new_id("fig"), source_id=source.id, path=str(dest),
                                                  page=page_no, caption=f"Figure extracted from {source.title}"
                                                  + (f", page {page_no}" if page_no else ""),
                                                  rights=source.rights_note))
        if bridge_figure:
            fig_path, fig_caption = bridge_figure
            dest = figure_dir / f"{source.id}_paper_ready{fig_path.suffix or '.png'}"
            shutil.copy2(fig_path, dest)
            ledger.figures.append(FigureAsset(
                id=new_id("fig"), source_id=source.id, path=str(dest), page=None,
                caption=fig_caption or f"paper-ready figure for {source.title}",
                rights=source.rights_note,
            ))

    save_evidence(project_id, ledger)
    return ledger


def rebuild_evidence(project_id: str, max_claims: int = 16) -> dict[str, Any]:
    """Rebuild claims from stored source text files, preserving sources and figures.

    Useful after changing max_claims or when source text was edited. Sources whose
    stored text file is missing keep their existing claims and are reported.
    """
    project = load_project(project_id)
    ledger = project.evidence.model_copy(deep=True)
    source_dir = project_dir(project_id) / "sources"
    new_claims = []
    rebuilt = 0
    missing = []
    for src in ledger.sources:
        text_path = source_dir / f"{src.id}.txt"
        if not text_path.exists():
            missing.append(src.id)
            new_claims.extend([c for c in ledger.claims if c.source_ids == [src.id]])
            continue
        text = text_path.read_text(encoding="utf-8")
        new_claims.extend(_build_claims(src, text, [text], max_claims=max_claims))
        rebuilt += 1
    ledger.claims = new_claims
    save_evidence(project_id, ledger)
    return {"project_id": project_id, "rebuilt_sources": rebuilt, "missing_text": missing,
            "claims": len(new_claims), "evidence": ledger.model_dump(mode="json")}
