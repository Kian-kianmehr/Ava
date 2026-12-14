"""Edge TTS with retries + gTTS fallback for AVA generation service.

Render/cloud IPs are frequently rate-limited by Microsoft Edge TTS (429).
Strategy: short Edge retries, then finish the chunk with gTTS so the job completes.
"""
from __future__ import annotations

import asyncio
import io
import uuid
from pathlib import Path


async def _gtts_bytes(chunk: str) -> bytes:
    from gtts import gTTS

    def _sync() -> bytes:
        buf = io.BytesIO()
        text = chunk.strip()
        if len(text) <= 800:
            gTTS(text=text, lang="fa", slow=False).write_to_fp(buf)
            return buf.getvalue()
        parts = []
        words = text.split()
        cur = []
        n = 0
        for w in words:
            cur.append(w)
            n += len(w) + 1
            if n >= 700:
                b = io.BytesIO()
                gTTS(text=" ".join(cur), lang="fa", slow=False).write_to_fp(b)
                parts.append(b.getvalue())
                cur, n = [], 0
        if cur:
            b = io.BytesIO()
            gTTS(text=" ".join(cur), lang="fa", slow=False).write_to_fp(b)
            parts.append(b.getvalue())
        return b"".join(parts)

    data = await asyncio.to_thread(_sync)
    if not data or len(data) < 256:
        raise RuntimeError("gTTS returned empty audio")
    return data


async def synthesize_edge_with_retry(chunk: str, voice: str, audio_dir: Path, retries: int = 3) -> bytes:
    """Try Edge neural voice a few times; on persistent 429 use gTTS so the episode still finishes."""
    import edge_tts
    import os

    prefer_gtts = os.getenv("TTS_PREFER_GTTS", "").lower() in ("1", "true", "yes")
    if prefer_gtts:
        return await _gtts_bytes(chunk)

    last_err = None
    for attempt in range(retries):
        try:
            communicate = edge_tts.Communicate(chunk, voice, rate="+0%", volume="+0%", pitch="+0Hz")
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
        except Exception as exc:
            last_err = exc
            msg = str(exc).lower()
            rate_limited = "429" in msg or "throttl" in msg or "rate" in msg
            retryable = rate_limited or any(
                x in msg for x in ("websocket", "timeout", "connection", "temporarily", "invalid response")
            )
            if not retryable:
                break
            if rate_limited:
                break
            await asyncio.sleep(min(20, 3 * (attempt + 1)))

    try:
        return await _gtts_bytes(chunk)
    except Exception as gerr:
        raise RuntimeError(
            "سرویس صدا موقتاً در دسترس نیست. لطفاً چند دقیقه بعد دوباره تلاش کنید."
        ) from (last_err or gerr)
