"""Edge TTS with retries + gTTS fallback for AVA generation service."""
from __future__ import annotations
import asyncio
import io
import uuid
from pathlib import Path

async def synthesize_edge_with_retry(chunk: str, voice: str, audio_dir: Path, retries: int = 6) -> bytes:
    import edge_tts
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
            retryable = any(x in msg for x in ("429", "throttl", "rate", "websocket", "timeout", "connection", "temporarily"))
            if attempt >= retries - 1 or not retryable:
                break
            delay = min(48, 2 ** (attempt + 1))
            if "429" in msg:
                delay = max(delay, 8 + attempt * 4)
            await asyncio.sleep(delay)
    try:
        from gtts import gTTS
        def _sync():
            buf = io.BytesIO()
            gTTS(text=chunk, lang="fa", slow=False).write_to_fp(buf)
            return buf.getvalue()
        data = await asyncio.to_thread(_sync)
        if not data or len(data) < 256:
            raise RuntimeError("gTTS empty")
        return data
    except Exception as gerr:
        raise RuntimeError(
            "سرویس صدا موقتاً شلوغ است. چند دقیقه بعد دوباره تلاش کنید. " + str(last_err)[:160]
        ) from gerr
