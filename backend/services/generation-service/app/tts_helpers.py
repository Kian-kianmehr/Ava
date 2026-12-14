"""Robust TTS for AVA: Edge neural first, gTTS fallback, clear errors."""

from __future__ import annotations

import asyncio
import io
import os
import uuid
from pathlib import Path


def _gtts_available() -> bool:
    try:
        import gtts  # noqa: F401
        return True
    except Exception:
        return False


async def _gtts_bytes(chunk: str) -> bytes:
    from gtts import gTTS

    def _one(text: str) -> bytes:
        buf = io.BytesIO()
        gTTS(text=text, lang="fa", slow=False).write_to_fp(buf)
        return buf.getvalue()

    def _sync() -> bytes:
        text = (chunk or "").strip()
        if not text:
            raise RuntimeError("empty TTS chunk")
        if len(text) <= 200:
            return _one(text)
        parts: list[bytes] = []
        words = text.split()
        cur: list[str] = []
        n = 0
        for w in words:
            cur.append(w)
            n += len(w) + 1
            if n >= 180:
                parts.append(_one(" ".join(cur)))
                cur, n = [], 0
                import time as _t
                _t.sleep(0.35)
        if cur:
            parts.append(_one(" ".join(cur)))
        return b"".join(parts)

    data = await asyncio.to_thread(_sync)
    if not data or len(data) < 128:
        raise RuntimeError("gTTS returned empty audio")
    return data


async def _edge_bytes(chunk: str, voice: str, audio_dir: Path) -> bytes:
    import edge_tts

    communicate = edge_tts.Communicate(
        chunk, voice, rate="-10%", volume="+0%", pitch="+0Hz"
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
    chunk: str, voice: str, audio_dir: Path, retries: int = 4
) -> bytes:
    prefer_gtts = os.getenv("TTS_PREFER_GTTS", "").lower() in ("1", "true", "yes")
    last_err: Exception | None = None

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
                    "websocket", "timeout", "connection", "temporarily",
                    "invalid response", "503", "502",
                )
            )
            if not retryable or attempt >= retries - 1:
                break
            delay = min(30, 2 ** (attempt + 1))
            if rate_limited:
                delay = max(delay, 10 + attempt * 5)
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
