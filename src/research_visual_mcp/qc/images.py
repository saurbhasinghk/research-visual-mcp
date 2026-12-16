#!/usr/bin/env python3
"""Image integrity, corner-artifact and contact-sheet QC."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps


def check_image(path: str | Path) -> dict[str, Any]:
    p = Path(path)
    result: dict[str, Any] = {"path": str(p), "passed": True, "checks": []}
    try:
        with Image.open(p) as img:
            img.verify()
        with Image.open(p) as img:
            result["size"] = list(img.size)
            result["mode"] = img.mode
            rgb = img.convert("RGB")
            w, h = rgb.size
            cw, ch = max(8, int(w * 0.12)), max(8, int(h * 0.12))
            corners = {"top_left": (0, 0, cw, ch), "top_right": (w - cw, 0, w, ch),
                       "bottom_left": (0, h - ch, cw, h), "bottom_right": (w - cw, h - ch, w, h)}
            edge_scores = {}
            for name, box in corners.items():
                crop = rgb.crop(box).convert("L").filter(ImageFilter.FIND_EDGES)
                hist = crop.histogram()
                mean = sum(i * n for i, n in enumerate(hist)) / max(1, sum(hist))
                edge_scores[name] = round(mean, 2)
            result["corner_edge_means"] = edge_scores
            risky = [k for k, v in edge_scores.items() if v > 18.0]
            result["checks"].append({"name": "png_integrity", "pass": True, "detail": "decoded successfully"})
            result["checks"].append({"name": "minimum_size", "pass": min(w, h) >= 256,
                                     "detail": f"{w}x{h}"})
            result["checks"].append({"name": "corner_artifact_screen", "pass": not risky,
                                     "detail": "no high-edge corner region" if not risky else f"review corners: {risky}"})
    except Exception as exc:  # noqa: BLE001 - invalid images are reported as QC failures
        result["passed"] = False
        result["checks"].append({"name": "png_integrity", "pass": False, "detail": str(exc)})
    result["passed"] = all(c["pass"] for c in result["checks"])
    return result


def contact_sheet(paths: list[str | Path], dest: str | Path, columns: int = 3) -> Path:
    paths = [Path(p) for p in paths if Path(p).exists()]
    if not paths:
        raise ValueError("no images for contact sheet")
    thumb_w, thumb_h, label_h = 360, 220, 34
    rows = (len(paths) + columns - 1) // columns
    sheet = Image.new("RGB", (columns * thumb_w, rows * (thumb_h + label_h)), "white")
    draw = ImageDraw.Draw(sheet)
    font = ImageFont.load_default()
    for i, p in enumerate(paths):
        with Image.open(p) as img:
            thumb = ImageOps.contain(img.convert("RGB"), (thumb_w - 12, thumb_h - 12))
        x = (i % columns) * thumb_w + (thumb_w - thumb.width) // 2
        y = (i // columns) * (thumb_h + label_h) + 6
        sheet.paste(thumb, (x, y))
        draw.text(((i % columns) * thumb_w + 8, (i // columns + 1) * (thumb_h + label_h) - 26),
                  p.name[:48], fill="black", font=font)
    dest = Path(dest); dest.parent.mkdir(parents=True, exist_ok=True); sheet.save(dest)
    return dest
