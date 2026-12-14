"""
Persian text normalization for AVA TTS pipeline.

Most Persian TTS engines (Edge neural, gTTS) do NOT reliably use Arabic
vowel diacritics. Heavy tashkeel often hurts more than it helps.
We improve pronunciation via: number expansion, loanword hints, pauses,
half-spaces, and slower TTS rate in the audio layer.
"""

from __future__ import annotations

import re

_ARABIC_TO_PERSIAN = str.maketrans({
    "ك": "ک",
    "ي": "ی",
    "ى": "ی",
    "ة": "ه",
    "ؤ": "و",
    "إ": "ا",
    "أ": "ا",
    "ۀ": "ه",
})

_HALF_SPACE_PATTERNS = [
    (r"می\s+([\u0600-\u06FF]+)", r"می‌\1"),
    (r"نمی\s+([\u0600-\u06FF]+)", r"نمی‌\1"),
    (r"(?<!\u200c)ها\b", "‌ها"),
    (r"(?<!\u200c)های\b", "‌های"),
    (r"(?<!\u200c)تر\b", "‌تر"),
    (r"(?<!\u200c)ترین\b", "‌ترین"),
]

_ONES = ["", "یک", "دو", "سه", "چهار", "پنج", "شش", "هفت", "هشت", "نه"]
_TEENS = ["ده", "یازده", "دوازده", "سیزده", "چهارده", "پانزده", "شانزده", "هفده", "هجده", "نوزده"]
_TENS = ["", "ده", "بیست", "سی", "چهل", "پنجاه", "شصت", "هفتاد", "هشتاد", "نود"]
_HUNDREDS = ["", "صد", "دویست", "سیصد", "چهارصد", "پانصد", "ششصد", "هفتصد", "هشتصد", "نهصد"]


def _three_digits(n: int) -> str:
    if n == 0:
        return ""
    h, r = divmod(n, 100)
    t, o = divmod(r, 10)
    parts = []
    if h:
        parts.append(_HUNDREDS[h])
    if t == 1:
        parts.append(_TEENS[o])
    else:
        if t:
            parts.append(_TENS[t])
        if o:
            parts.append(_ONES[o])
    return " و ".join([p for p in parts if p])


def number_to_persian_words(n: int) -> str:
    if n < 0:
        return "منفی " + number_to_persian_words(-n)
    if n == 0:
        return "صفر"
    if n > 999_999_999:
        return str(n)
    parts = []
    millions, rest = divmod(n, 1_000_000)
    thousands, ones = divmod(rest, 1000)
    if millions:
        parts.append(_three_digits(millions) + " میلیون")
    if thousands:
        parts.append(_three_digits(thousands) + " هزار")
    if ones:
        parts.append(_three_digits(ones))
    return " و ".join(parts)


def expand_numbers(text: str) -> str:
    def repl(m: re.Match) -> str:
        raw = m.group(0)
        try:
            val = int(raw)
        except ValueError:
            return raw
        if len(raw) > 6:
            return raw
        return number_to_persian_words(val)

    return re.sub(r"(?<![\w\u0600-\u06FF])\d{1,6}(?![\w\u0600-\u06FF])", repl, text)


_PRONUNCIATION_HINTS = [
    (r"\bAI\b", "ای آی"),
    (r"\bAPI\b", "ای پی آی"),
    (r"\bURL\b", "یو آر ال"),
    (r"\bGPS\b", "جی پی اس"),
    (r"\bCPU\b", "سی پی یو"),
    (r"\bGPT\b", "جی پی تی"),
]


def pronunciation_hints(text: str) -> str:
    for pattern, repl in _PRONUNCIATION_HINTS:
        text = re.sub(pattern, repl, text)
    return text


def normalize_persian(text: str) -> str:
    if not text:
        return text
    text = text.translate(_ARABIC_TO_PERSIAN)
    text = re.sub(r"[\u064B-\u0652\u0670]", "", text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    for pattern, repl in _HALF_SPACE_PATTERNS:
        text = re.sub(pattern, repl, text)
    text = expand_numbers(text)
    text = pronunciation_hints(text)
    text = re.sub(r"([.!?\u061f\u060c\u061b:])([^\s\n])", r"\1 \2", text)
    text = re.sub(r" {2,}", " ", text)
    return text.strip()


def prepare_for_tts(text: str, max_chunk_chars: int = 900) -> list[str]:
    text = normalize_persian(text)
    if len(text) <= max_chunk_chars:
        return [text]
    sentences = re.split(r"(?<=[.!?\u061f])\s+", text)
    chunks: list[str] = []
    current = ""
    for sent in sentences:
        if not sent.strip():
            continue
        if len(current) + len(sent) + 1 <= max_chunk_chars:
            current = (current + " " + sent).strip()
        else:
            if current:
                chunks.append(current)
            if len(sent) > max_chunk_chars:
                words = sent.split()
                buf = ""
                for w in words:
                    if len(buf) + len(w) + 1 > max_chunk_chars:
                        if buf:
                            chunks.append(buf)
                        buf = w
                    else:
                        buf = (buf + " " + w).strip()
                current = buf
            else:
                current = sent
    if current:
        chunks.append(current)
    return chunks or [text]


def estimate_duration_minutes(script: str, wpm: int = 130) -> float:
    words = len((script or "").split())
    return words / max(80, wpm)
