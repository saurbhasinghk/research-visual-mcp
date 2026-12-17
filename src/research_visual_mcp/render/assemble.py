"""Render storyboard scenes and assemble a research video with ffmpeg."""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from ..models import Project, Scene, Storyboard, VisualType
from ..store import load_project, load_storyboard, project_dir
from .diagrams import compose_figure_with_citation, render_diagram

RATIO_SIZE = {"16:9": (1280, 720), "9:16": (720, 1280), "1:1": (1080, 1080), "4:3": (960, 720)}


def _run(cmd: list[str]) -> None:
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"command failed: {' '.join(cmd)}\n{proc.stderr[-800:]}")


def render_scene_image(project: Project, scene: Scene, dest: Path) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    image_path = scene.metadata.get("image_path")
    if image_path and Path(image_path).exists():
        src = Path(image_path)
        if src.suffix.lower() == dest.suffix.lower():
            shutil.copy2(src, dest)
        else:
            # Convert raster provider assets (e.g. PNG) when an export requests PDF.
            from PIL import Image
            with Image.open(src) as img:
                if dest.suffix.lower() == ".pdf":
                    img.convert("RGB").save(dest, "PDF", resolution=150.0)
                else:
                    img.save(dest)
        return dest
    if scene.visual_type == VisualType.SOURCE_FIGURE and scene.source_figure_ids:
        fig = next((f for f in project.evidence.figures if f.id == scene.source_figure_ids[0] and f.path), None)
        if fig and Path(fig.path).exists():
            return compose_figure_with_citation(fig.path, scene.citation or fig.caption, dest, RATIO_SIZE.get(project.aspect_ratio, (1280, 720)))
    kind = scene.metadata.get("diagram_kind", "flowchart" if scene.visual_type == VisualType.CODE_DIAGRAM else "text_card")
    payload = scene.metadata.get("diagram", {})
    if not payload:
        if kind == "flowchart":
            kind = "text_card"
        payload = {"kind": kind, "title": scene.title, "body": scene.on_screen_text or scene.narration,
                   "citation": scene.citation, "size": list(RATIO_SIZE.get(project.aspect_ratio, (1280, 720)))}
    else:
        payload = {**payload, "citation": scene.citation}
    return render_diagram(payload, dest)


def render_scene_clip(project: Project, scene: Scene, dest: Path) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    video_path = scene.metadata.get("video_path")
    if video_path and Path(video_path).exists():
        shutil.copy2(video_path, dest)
        return dest
    image = render_scene_image(project, scene, dest.with_suffix(".png"))
    w, h = RATIO_SIZE.get(project.aspect_ratio, (1280, 720))
    _run(["ffmpeg", "-y", "-loop", "1", "-i", str(image), "-t", f"{scene.duration:.3f}",
          "-r", "30", "-vf", f"scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2",
          "-c:v", "libx264", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(dest)])
    return dest


def _srt_time(seconds: float) -> str:
    ms = round(seconds * 1000)
    h, ms = divmod(ms, 3600 * 1000); m, ms = divmod(ms, 60 * 1000); s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def write_srt(storyboard: Storyboard, dest: Path) -> Path:
    lines = []
    t = 0.0
    idx = 1
    for scene in storyboard.scenes:
        text = scene.narration.strip() or scene.on_screen_text.strip()
        if text:
            lines += [str(idx), f"{_srt_time(t)} --> {_srt_time(t + scene.duration)}", text, ""]
            idx += 1
        t += scene.duration
    dest.write_text("\n".join(lines), encoding="utf-8")
    return dest


def assemble(project_id: str, output_path: str | Path, audio_path: str | Path | None = None) -> dict[str, object]:
    project = load_project(project_id)
    board = load_storyboard(project_id)
    if not board or not board.scenes:
        raise ValueError("project has no storyboard")
    if not shutil.which("ffmpeg"):
        raise RuntimeError("ffmpeg is required for assembly")
    pdir = project_dir(project_id)
    render_dir = pdir / "renders"
    render_dir.mkdir(parents=True, exist_ok=True)
    clips: list[Path] = []
    for i, scene in enumerate(board.scenes, 1):
        clip = render_scene_clip(project, scene, render_dir / f"scene_{i:03d}.mp4")
        clips.append(clip)
    concat = render_dir / "concat.txt"
    concat.write_text("".join(f"file '{p.as_posix()}'\n" for p in clips), encoding="utf-8")
    silent = render_dir / "silent.mp4"
    _run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(concat), "-c", "copy", str(silent)])
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    if audio_path:
        _run(["ffmpeg", "-y", "-i", str(silent), "-i", str(audio_path), "-map", "0:v:0", "-map", "1:a:0",
              "-c:v", "copy", "-c:a", "aac", "-shortest", str(output_path)])
    else:
        shutil.copy2(silent, output_path)
    srt = write_srt(board, output_path.with_suffix(".srt"))
    citations = output_path.parent / "citations.md"
    citations.write_text("# Citations\n\n" + "\n\n".join(
        f"- **{s.id}** {s.title}: {s.citation or 'No citation'}" for s in board.scenes if s.citation
    ), encoding="utf-8")
    return {"video": str(output_path), "subtitles": str(srt), "citations": str(citations),
            "duration": board.total_duration, "scenes": len(board.scenes)}


def render_scene_preview(project_id: str, scene_id: str, as_video: bool = False) -> dict[str, object]:
    """Render one storyboard scene to a preview PNG or MP4 without exporting the full project."""
    project = load_project(project_id)
    board = load_storyboard(project_id)
    if not board or not board.scenes:
        raise ValueError("project has no storyboard")
    scene = next((s for s in board.scenes if s.id == scene_id), None)
    if scene is None:
        raise FileNotFoundError(f"scene not found: {scene_id}")
    if as_video and not shutil.which("ffmpeg"):
        raise RuntimeError("ffmpeg is required for video preview")
    dest = project_dir(project_id) / "renders" / "previews" / (f"{scene_id}.mp4" if as_video else f"{scene_id}.png")
    if as_video:
        render_scene_clip(project, scene, dest)
    else:
        render_scene_image(project, scene, dest)
    return {"project_id": project_id, "scene_id": scene_id, "as_video": as_video, "path": str(dest)}
