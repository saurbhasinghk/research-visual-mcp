#!/usr/bin/env python3
"""Deterministic scientific diagrams and academic title cards."""
from __future__ import annotations

import textwrap
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager
from PIL import Image, ImageDraw, ImageFont

OKABE_ITO = ["#0072B2", "#D55E00", "#009E73", "#CC79A7", "#E69F00", "#56B4E9", "#000000"]
FONT_CANDIDATES = ["Microsoft YaHei", "SimHei", "Noto Sans CJK SC", "DejaVu Sans"]


def _style() -> None:
    available = {f.name for f in font_manager.fontManager.ttflist}
    plt.rcParams.update({
        "font.sans-serif": [f for f in FONT_CANDIDATES if f in available] + ["DejaVu Sans"],
        "font.family": "sans-serif", "axes.unicode_minus": False,
        "font.size": 10, "axes.titlesize": 14, "axes.labelsize": 11,
        "xtick.labelsize": 9, "ytick.labelsize": 9,
        "axes.spines.top": False, "axes.spines.right": False,
        "pdf.fonttype": 42, "svg.fonttype": "none", "figure.dpi": 120,
    })


def _save(fig, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    kwargs = {"bbox_inches": "tight", "facecolor": "white"}
    if dest.suffix.lower() == ".png":
        kwargs["dpi"] = 300
    fig.savefig(dest, **kwargs)
    plt.close(fig)
    return dest


def render_diagram(payload: dict[str, Any], dest: str | Path) -> Path:
    _style()
    dest = Path(dest)
    kind = payload.get("kind", "text_card")
    if kind == "bar":
        return _bar(payload, dest)
    if kind == "line":
        return _line(payload, dest)
    if kind == "scatter":
        return _scatter(payload, dest)
    if kind == "flowchart":
        return _flowchart(payload, dest)
    return _text_card(payload, dest)


def _bar(p: dict[str, Any], dest: Path) -> Path:
    labels = p.get("labels", [])
    values = [float(x) for x in p.get("values", [])]
    errors = p.get("errors")
    fig, ax = plt.subplots(figsize=tuple(p.get("figsize", [7, 4])))
    x = list(range(len(labels)))
    ax.bar(x, values, yerr=errors, capsize=4, color=[OKABE_ITO[i % len(OKABE_ITO)] for i in x], alpha=0.9)
    ax.set_xticks(x, labels)
    ax.set_ylabel(p.get("ylabel", "Value"))
    ax.set_title(p.get("title", ""))
    if p.get("source"):
        fig.text(0.01, 0.01, f"Source: {p['source']}", fontsize=8, color="#555555")
    return _save(fig, dest)


def _line(p: dict[str, Any], dest: Path) -> Path:
    x = [float(v) for v in p.get("x", [])]
    series = p.get("series", [{"name": "y", "y": p.get("y", [])}])
    fig, ax = plt.subplots(figsize=tuple(p.get("figsize", [7, 4])))
    for i, s in enumerate(series):
        ax.plot(x, s.get("y", []), marker="o", ms=4, lw=1.6, color=OKABE_ITO[i % len(OKABE_ITO)], label=s.get("name", ""))
    ax.set_xlabel(p.get("xlabel", "X")); ax.set_ylabel(p.get("ylabel", "Y")); ax.set_title(p.get("title", ""))
    ax.legend(frameon=False)
    if p.get("source"):
        fig.text(0.01, 0.01, f"Source: {p['source']}", fontsize=8, color="#555555")
    return _save(fig, dest)


def _scatter(p: dict[str, Any], dest: Path) -> Path:
    x = [float(v) for v in p.get("x", [])]; y = [float(v) for v in p.get("y", [])]
    fig, ax = plt.subplots(figsize=tuple(p.get("figsize", [6, 4.5])))
    ax.scatter(x, y, s=42, color=OKABE_ITO[0], alpha=0.85, edgecolors="white", linewidths=0.4)
    ax.set_xlabel(p.get("xlabel", "X")); ax.set_ylabel(p.get("ylabel", "Y")); ax.set_title(p.get("title", ""))
    if p.get("source"):
        fig.text(0.01, 0.01, f"Source: {p['source']}", fontsize=8, color="#555555")
    return _save(fig, dest)


def _flowchart(p: dict[str, Any], dest: Path) -> Path:
    nodes = p.get("nodes", [])
    edges = p.get("edges", [])
    fig, ax = plt.subplots(figsize=tuple(p.get("figsize", [8, 5])))
    ax.set_xlim(0, 10); ax.set_ylim(0, 6); ax.axis("off")
    pos = {}
    for i, node in enumerate(nodes):
        x = float(node.get("x", 1.5 + (i % 3) * 3.2)); y = float(node.get("y", 4.5 - (i // 3) * 2.5))
        pos[node["id"]] = (x, y)
        ax.text(x, y, "\n".join(textwrap.wrap(str(node.get("label", node["id"])), 22)), ha="center", va="center",
                fontsize=10, color="white", bbox={"boxstyle": "round,pad=0.55", "fc": OKABE_ITO[i % len(OKABE_ITO)], "ec": "none"})
    for edge in edges:
        a = pos.get(edge.get("source")); b = pos.get(edge.get("target"))
        if a and b:
            ax.annotate("", xy=b, xytext=a, arrowprops={"arrowstyle": "->", "color": "#555555", "lw": 1.3})
    ax.set_title(p.get("title", ""))
    return _save(fig, dest)


def _font(size: int) -> ImageFont.FreeTypeFont:
    for name in ("msyh.ttc", "simhei.ttf", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def _wrap_px(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont, max_width: int) -> list[str]:
    lines: list[str] = []
    for para in text.split("\n"):
        current = ""
        for ch in para:
            test = current + ch
            if draw.textbbox((0, 0), test, font=font)[2] <= max_width or not current:
                current = test
            else:
                lines.append(current); current = ch
        lines.append(current)
    return lines


def _text_card(p: dict[str, Any], dest: Path) -> Path:
    size = tuple(int(x) for x in p.get("size", [1600, 900]))
    img = Image.new("RGB", size, p.get("background", "#F4F7FB"))
    draw = ImageDraw.Draw(img)
    margin = int(size[0] * 0.07)
    accent = p.get("accent", OKABE_ITO[0])
    draw.rectangle((margin, margin, margin + 12, size[1] - margin), fill=accent)
    title_font = _font(int(size[1] * 0.075)); body_font = _font(int(size[1] * 0.038)); small_font = _font(int(size[1] * 0.025))
    y = margin + int(size[1] * 0.05)
    for line in _wrap_px(draw, p.get("title", ""), title_font, size[0] - margin * 3):
        draw.text((margin * 2, y), line, font=title_font, fill="#16202A"); y += int(size[1] * 0.10)
    y += int(size[1] * 0.04)
    for line in _wrap_px(draw, p.get("body", p.get("text", "")), body_font, size[0] - margin * 3):
        draw.text((margin * 2, y), line, font=body_font, fill="#333333"); y += int(size[1] * 0.055)
    if p.get("citation"):
        citation = "\n".join(_wrap_px(draw, p["citation"], small_font, size[0] - margin * 3)[:2])
        draw.text((margin * 2, size[1] - margin - int(size[1] * 0.08)), citation, font=small_font, fill="#666666")
    dest.parent.mkdir(parents=True, exist_ok=True)
    img.save(dest)
    return dest


def compose_figure_with_citation(source: str | Path, citation: str, dest: str | Path,
                                 size: tuple[int, int] = (1600, 900)) -> Path:
    src = Image.open(source).convert("RGB")
    canvas = Image.new("RGB", size, "white")
    max_w, max_h = int(size[0] * 0.92), int(size[1] * 0.78)
    src.thumbnail((max_w, max_h), Image.Resampling.LANCZOS)
    canvas.paste(src, ((size[0] - src.width) // 2, (size[1] - src.height) // 2 - 20))
    draw = ImageDraw.Draw(canvas)
    font = _font(22)
    lines = _wrap_px(draw, citation, font, int(size[0] * 0.9))[:2]
    y = size[1] - 70
    for line in lines:
        draw.text(((size[0] - draw.textbbox((0, 0), line, font=font)[2]) // 2, y), line, font=font, fill="#555555")
        y += 28
    dest = Path(dest); dest.parent.mkdir(parents=True, exist_ok=True); canvas.save(dest)
    return dest
