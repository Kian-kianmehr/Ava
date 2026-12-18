"""Robust TTS for AVA: Edge neural first, gTTS fallback, clear errors."""

from __future__ import annotations

import asyncio
import io
import os
import re
import uuid
from pathlib import Path

# Arabic/Persian combining marks (tashkeel) — gTTS often chokes on these
_DIACRITICS = re.compile(r"[\u064B-\u065F\u0670\u06D6-\u06ED]")


def _gtts_available() -> bool:
    try:
        import gtts  # noqa: F401
        return True
    except Exception:
        return False


def _strip_for_gtts(text: str) -> str:
    text = _DIACRITICS.sub("", text or "")
    text = re.sub(r"\s+", " ", text).strip()
    return text


def _strip_leading_id3(data: bytes) -> bytes:
    if len(data) < 10 or data[:3] != b"ID3":
        return data
    size = ((data[6] & 0x7F) << 21) | ((data[7] & 0x7F) << 14) | ((data[8] & 0x7F) << 7) | (data[9] & 0x7F)
    end = 10 + size + (10 if data[5] & 0x10 else 0)
    if end <= 0 or end >= len(data):
        return data
    return data[end:]


def _join_mp3(parts: list[bytes]) -> bytes:
    if not parts:
        return b""
    merged = parts[0]
    for part in parts[1:]:
        merged += _strip_leading_id3(part)
    return merged


async def _gtts_bytes(chunk: str) -> bytes:
    from gtts import gTTS

    def _one(text: str) -> bytes:
        buf = io.BytesIO()
        # Try fa then ar as last-resort language tag if fa is blocked
        last = None
        for lang in ("fa", "ar"):
            try:
                buf = io.BytesIO()
                gTTS(text=text, lang=lang, slow=False).write_to_fp(buf)
                data = buf.getvalue()
                if data and len(data) >= 128:
                    return data
            except Exception as exc:
                last = exc
                continue
        raise RuntimeError(f"gTTS failed: {last}")

    def _sync() -> bytes:
        text = _strip_for_gtts(chunk)
        if not text:
            raise RuntimeError("empty TTS chunk")
        if len(text) <= 180:
            return _one(text)
        parts: list[bytes] = []
        words = text.split()
        cur: list[str] = []
        n = 0
        for w in words:
            cur.append(w)
            n += len(w) + 1
            if n >= 160:
                parts.append(_one(" ".join(cur)))
                cur, n = [], 0
                import time as _t
                _t.sleep(0.4)
        if cur:
            parts.append(_one(" ".join(cur)))
        return _join_mp3(parts)

    data = await asyncio.to_thread(_sync)
    if not data or len(data) < 128:
        raise RuntimeError("gTTS returned empty audio")
    return data


async def _edge_bytes(chunk: str, voice: str, audio_dir: Path) -> bytes:
    import edge_tts

    text = (chunk or "").strip()
    if not text:
        raise RuntimeError("empty TTS chunk")
    communicate = edge_tts.Communicate(
        text, voice, rate="-10%", volume="+0%", pitch="+0Hz"
    )
    audio_path = audio_dir / (str(uuid.uuid4()) + ".mp3")
    await communicate.save(str(audio_path))
    if not audio_path.exists() or audio_path.stat().st_size < 512:
        raise RuntimeError("Edge TTS empty segment")
    data = audio_path.read_bytes()
    try:
        audio_path.unlink(missing_ok=True)
    except Exception:
        pass
    return data


async def synthesize_edge_with_retry(
    chunk: str, voice: str, audio_dir: Path, retries: int = 6
) -> bytes:
    """Edge neural first; gTTS only as fallback. Prefer Edge for Persian quality."""
    prefer_gtts = os.getenv("TTS_PREFER_GTTS", "").lower() in ("1", "true", "yes")
    last_err: Exception | None = None

    # Soft preference only: one quick gTTS attempt, then always Edge
    if prefer_gtts and _gtts_available():
        try:
            return await _gtts_bytes(chunk)
        except Exception as exc:
            last_err = exc

    for attempt in range(retries):
        try:
            return await _edge_bytes(chunk, voice, audio_dir)
        except Exception as exc:
            last_err = exc
            msg = str(exc).lower()
            rate_limited = any(x in msg for x in ("429", "throttl", "rate", "too many"))
            retryable = rate_limited or any(
                x in msg
                for x in (
                    "websocket",
                    "timeout",
                    "connection",
                    "temporarily",
                    "invalid response",
                    "503",
                    "502",
                    "ssl",
                    "network",
                )
            )
            if not retryable and attempt >= 1:
                break
            if attempt >= retries - 1:
                break
            delay = min(40, 2 ** (attempt + 1))
            if rate_limited:
                delay = max(delay, 12 + attempt * 6)
            await asyncio.sleep(delay)

    if _gtts_available():
        try:
            return await _gtts_bytes(chunk)
        except Exception as gerr:
            last_err = gerr

    detail = str(last_err)[:180] if last_err else "unknown"
    raise RuntimeError(
        "سرویس صدا موقتاً در دسترس نیست. لطفاً چند دقیقه بعد دوباره تلاش کنید. "
        f"({detail})"
    )
