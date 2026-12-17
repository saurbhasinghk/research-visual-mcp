"""Four research-visual workflow presets."""
from __future__ import annotations

import re

from ..models import Claim, Project, Scene, Storyboard, VisualType
from ..store import new_id


def _clip(text: str, limit: int) -> str:
    """Clip display text at a sentence or word boundary, never inside a number."""
    clean = re.sub(r"\s+", " ", text).strip()
    if len(clean) <= limit:
        return clean
    window = clean[:limit]
    cut = max(window.rfind(p) for p in (". ", "。", "! ", "！", "? ", "？"))
    if cut >= limit // 2:
        return window[:cut + 1].rstrip("。.!！?？ ")
    space = window.rfind(" ")
    if space > 0:
        window = window[:space]
    return window.rstrip(" ,;:，；：") + "…"


def _title(project: Project) -> str:
    if project.evidence.sources:
        return project.evidence.sources[0].title or project.name
    return project.name


def _citation(project: Project, claim: Claim) -> str:
    labels = []
    for sid in claim.source_ids:
        src = next((s for s in project.evidence.sources if s.id == sid), None)
        if src:
            labels.append(f"{src.title or src.id}, {claim.locator}")
    return "; ".join(labels)


def _figure(project: Project, claim: Claim) -> str:
    for sid in claim.source_ids:
        fig = next((f for f in project.evidence.figures if f.source_id == sid and f.path), None)
        if fig:
            return fig.id
    return ""


def _claim_scene(project: Project, claim: Claim, duration: float, *, social: bool = False) -> Scene:
    fig_id = _figure(project, claim)
    visual_type = VisualType.SOURCE_FIGURE if fig_id else (VisualType.TEXT_CARD if social else VisualType.CODE_DIAGRAM)
    prompt = "" if fig_id else (
        "Create a deterministic conceptual diagram explaining the claim with no invented data, no fake chart, no text: "
        + claim.text
    )
    return Scene(
        id=new_id("shot"), title=_clip(claim.text, 60), duration=round(duration, 1),
        narration=claim.text, on_screen_text=_clip(claim.text, 120), claim_ids=[claim.id],
        visual_type=visual_type, visual_prompt=prompt, source_figure_ids=[fig_id] if fig_id else [],
        citation=_citation(project, claim), ai_generated=False,
    )


def _paper_explainer(project: Project, claims: list[Claim], instruction: str) -> list[Scene]:
    scenes = [Scene(id=new_id("shot"), title="Title", duration=4.0,
                    narration=f"这条视频解读：{_title(project)}。", on_screen_text=_title(project),
                    visual_type=VisualType.TITLE, visual_prompt="Clean academic title card, 16:9, no fake data",
                    citation=_title(project), metadata={"instruction": instruction})]
    if claims:
        remaining = max(8.0, project.duration - 8.0)
        per = remaining / len(claims)
        for claim in claims:
            scenes.append(_claim_scene(project, claim, per))
    scenes.append(Scene(id=new_id("shot"), title="Takeaway", duration=4.0,
                        narration="以上是这篇工作的核心结论。完整证据与引用见随附报告。",
                        on_screen_text="结论 · 证据 · 引用", visual_type=VisualType.TEXT_CARD,
                        visual_prompt="Minimal academic closing card", citation=_title(project)))
    return scenes


def _graphical_abstract(project: Project, claims: list[Claim], instruction: str) -> list[Scene]:
    bullets = "\n".join(f"• {_clip(c.text, 120)}" for c in claims[:4]) or "• 待补充证据"
    return [Scene(id=new_id("shot"), title="Graphical abstract", duration=5.0,
                  narration="", on_screen_text=f"{_title(project)}\n\n{bullets}",
                  claim_ids=[c.id for c in claims[:4]], visual_type=VisualType.CODE_DIAGRAM,
                  visual_prompt="Journal-style graphical abstract layout; use only verified claims; no invented data",
                  citation=_title(project), metadata={"layout": "graphical_abstract", "instruction": instruction})]


def _talk_visuals(project: Project, claims: list[Claim], instruction: str) -> list[Scene]:
    scenes = [Scene(id=new_id("shot"), title="Talk title", duration=5.0, narration="",
                    on_screen_text=_title(project), visual_type=VisualType.TITLE,
                    visual_prompt="Conference title slide, 16:9, strong hierarchy, no fake data",
                    citation=_title(project), metadata={"instruction": instruction})]
    for i, claim in enumerate(claims, 1):
        scenes.append(Scene(id=new_id("shot"), title=f"Section {i}", duration=8.0, narration="",
                            on_screen_text=_clip(claim.text, 160), claim_ids=[claim.id],
                            visual_type=VisualType.SOURCE_FIGURE if _figure(project, claim) else VisualType.CODE_DIAGRAM,
                            visual_prompt="" if _figure(project, claim) else "Deterministic conceptual diagram: " + claim.text,
                            source_figure_ids=[_figure(project, claim)] if _figure(project, claim) else [],
                            citation=_citation(project, claim)))
    scenes.append(Scene(id=new_id("shot"), title="Closing", duration=5.0, narration="",
                        on_screen_text="谢谢 · 欢迎交流", visual_type=VisualType.TEXT_CARD,
                        visual_prompt="Minimal closing slide", citation=_title(project)))
    return scenes


def _social_science(project: Project, claims: list[Claim], instruction: str) -> list[Scene]:
    scenes = [Scene(id=new_id("shot"), title="Hook", duration=4.0,
                    narration="一个关于科研的关键发现。", on_screen_text="科研发现 · 30 秒",
                    visual_type=VisualType.AI_BROLL, ai_generated=True,
                    visual_prompt="Decorative conceptual science background only; no data chart, no fake microscopy, no text",
                    citation=_title(project))]
    if claims:
        per = max(5.0, (project.duration - 10.0) / len(claims))
        for claim in claims:
            scenes.append(_claim_scene(project, claim, per, social=True))
    scenes.append(Scene(id=new_id("shot"), title="CTA", duration=4.0, narration="关注我们，了解更多科研进展。",
                        on_screen_text="关注 · 转发 · 讨论", visual_type=VisualType.AI_BROLL, ai_generated=True,
                        visual_prompt="Decorative conceptual science background only; no data chart, no text",
                        citation=_title(project)))
    return scenes


def build_preset(project: Project, *, instruction: str = "", max_claims: int = 6) -> Storyboard:
    claims = project.evidence.claims[:max_claims]
    if project.workflow.value == "paper_explainer":
        scenes = _paper_explainer(project, claims, instruction)
    elif project.workflow.value == "graphical_abstract":
        scenes = _graphical_abstract(project, claims, instruction)
    elif project.workflow.value == "talk_visuals":
        scenes = _talk_visuals(project, claims, instruction)
    elif project.workflow.value == "social_science":
        scenes = _social_science(project, claims, instruction)
    else:
        raise ValueError(project.workflow)
    return Storyboard(scenes=scenes, total_duration=0, aspect_ratio=project.aspect_ratio,
                      language=project.metadata.get("language", "zh-CN"), preset=project.workflow.value)
