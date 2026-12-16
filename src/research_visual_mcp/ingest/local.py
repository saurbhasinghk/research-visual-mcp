#!/usr/bin/env python3
"""Local PDF/text ingestion with PyMuPDF and Poppler fallbacks."""
from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class LocalDocument:
    text: str = ""
    pages: list[str] = field(default_factory=list)
    figures: list[Path] = field(default_factory=list)
    title: str = ""
    authors: list[str] = field(default_factory=list)
    year: int | None = None
    metadata: dict = field(default_factory=dict)


def ingest_path(path: str | Path, figure_dir: Path) -> LocalDocument:
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(p)
    suffix = p.suffix.lower()
    if suffix in {".txt", ".md", ".markdown"}:
        text = p.read_text(encoding="utf-8", errors="replace")
        return LocalDocument(text=text, pages=[text], title=p.stem)
    if suffix == ".pdf":
        try:
            return _ingest_pymupdf(p, figure_dir)
        except Exception:  # noqa: BLE001 - fall back to Poppler for any PyMuPDF failure
            return _ingest_poppler(p, figure_dir)
    raise ValueError(f"unsupported local source type: {suffix}")


def _ingest_pymupdf(path: Path, figure_dir: Path) -> LocalDocument:
    import fitz
    doc = fitz.open(path)
    pages: list[str] = []
    figures: list[Path] = []
    figure_dir.mkdir(parents=True, exist_ok=True)
    for page_index, page in enumerate(doc, 1):
        pages.append(page.get_text("text"))
        for img_index, img in enumerate(page.get_images(full=True), 1):
            xref = img[0]
            try:
                base = doc.extract_image(xref)
                ext = base.get("ext", "png")
                dest = figure_dir / f"{path.stem}_p{page_index}_i{img_index}.{ext}"
                dest.write_bytes(base["image"])
                figures.append(dest)
            except Exception as exc:  # noqa: BLE001 - one bad embedded image must not abort the PDF
                import logging
                logging.getLogger(__name__).warning("skip embedded image %s: %s", xref, exc)
                continue
    meta = doc.metadata or {}
    title = str(meta.get("title") or path.stem)
    authors = [x.strip() for x in str(meta.get("author") or "").split(";") if x.strip()]
    year = None
    creation = str(meta.get("creationDate") or "")
    if len(creation) >= 4 and creation[:4].isdigit():
        year = int(creation[:4])
    return LocalDocument(text="\n\n".join(pages), pages=pages, figures=figures,
                         title=title, authors=authors, year=year, metadata=meta)


def _ingest_poppler(path: Path, figure_dir: Path) -> LocalDocument:
    pdftotext = shutil.which("pdftotext")
    pdftoppm = shutil.which("pdftoppm")
    if not pdftotext:
        raise RuntimeError("PDF ingestion requires PyMuPDF or pdftotext; install research-visual-mcp[pdf]")
    text = subprocess.run([pdftotext, "-layout", str(path), "-"], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", check=True).stdout
    pages = text.split("\f")
    figure_dir.mkdir(parents=True, exist_ok=True)
    if pdftoppm:
        subprocess.run([pdftoppm, "-png", "-r", "110", str(path), str(figure_dir / path.stem)],
                       capture_output=True, check=True)
    figures = sorted(figure_dir.glob(f"{path.stem}-*.png"))
    return LocalDocument(text=text, pages=pages, figures=figures, title=path.stem)
