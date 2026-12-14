"""Shared settings interpretation for AVA generation."""

from __future__ import annotations

from typing import Any


def wants_dialogue(req: dict[str, Any]) -> bool:
    speakers = int(req.get("speakers") or 1)
    fmt = (req.get("format") or "").strip()
    voice = (req.get("voice_id") or "").strip()
    return (
        speakers > 1
        or fmt in ("گفتگو", "گفت‌وگو", "گفت‌وگوی دو نفره", "dialogue")
        or voice == "fa-mixed"
    )


def normalize_format(fmt: str) -> str:
    fmt = (fmt or "مستند").strip()
    mapping = {
        "گفتگو": "گفتگو",
        "گفت‌وگو": "گفتگو",
        "گفت‌وگوی دو نفره": "گفتگو",
        "dialogue": "گفتگو",
        "آموزشی": "آموزشی",
        "آموزشی و تحلیلی": "آموزشی",
        "داستانی": "داستانی",
        "مستند": "مستند",
        "مستند و روایی": "مستند",
    }
    return mapping.get(fmt, fmt)


def edge_voice_for(speaker: int, voice_id: str, dialogue: bool) -> str:
    """Map AVA voice_id + speaker turn to Edge neural voice."""
    voice_id = voice_id or "fa-default"
    if voice_id == "fa-male":
        return "fa-IR-FaridNeural"
    if voice_id == "fa-female":
        return "fa-IR-DilaraNeural"
    if voice_id == "fa-mixed" or dialogue:
        return "fa-IR-FaridNeural" if speaker == 2 else "fa-IR-DilaraNeural"
    # fa-default → female host
    return "fa-IR-DilaraNeural"


def format_style_instruction(fmt: str) -> str:
    fmt = normalize_format(fmt)
    if fmt == "آموزشی":
        return (
            "Style: educational and analytical. Explain step by step, define terms simply, "
            "give practical examples, and avoid pure storytelling fluff."
        )
    if fmt == "داستانی":
        return (
            "Style: narrative storytelling. Build scenes, sensory detail, a clear arc, "
            "and emotional continuity. Still stay factual to the topic."
        )
    if fmt == "گفتگو":
        return (
            "Style: natural two-host conversation with reactions, questions, and turn-taking."
        )
    return (
        "Style: documentary narration. Layered explanation, careful claims, "
        "and a reflective tone without heavy fiction."
    )
