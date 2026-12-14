"""
Persian text normalization for AVA TTS pipeline.

Goals:
- Consistent Persian/Arabic characters
- Proper half-spaces (نیم‌فاصله)
- Natural number reading preparation
- Better sentence boundaries for Edge TTS / ElevenLabs
- Avoid common pronunciation pitfalls without changing meaning
"""

from __future__ import annotations

import re

# Arabic → Persian character map for common confusable letters
_ARABIC_TO_PERSIAN = str.maketrans({
    "ك": "ک",
    "ي": "ی",
    "ى": "ی",
    "ة": "ه",
    "ؤ": "و",
    "إ": "ا",
    "أ": "ا",
    "آ": "آ",
    "ۀ": "ه",
})

# Common words that benefit from half-space for natural TTS
_HALF_SPACE_PATTERNS = [
    (r"می\s+([\u0600-\u06FF]+)", r"می‌\1"),
    (r"نمی\s+([\u0600-\u06FF]+)", r"نمی‌\1"),
    (r"ها\b", "‌ها"),
    (r"های\b", "‌های"),
    (r"تر\b", "‌تر"),
    (r"ترین\b", "‌ترین"),
]

# Simple digit to Persian spoken form for short numbers (helps TTS)
_DIGIT_MAP = {
    "0": "صفر", "1": "یک", "2": "دو", "3": "سه", "4": "چهار",
    "5": "پنج", "6": "شش", "7": "هفت", "8": "هشت", "9": "نه",
}


def normalize_persian(text: str) -> str:
    if not text:
        return text

    # 1. Character consistency
    text = text.translate(_ARABIC_TO_PERSIAN)

    # 2. Normalize whitespace
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)

    # 3. Half-space heuristics (safe subset)
    for pattern, repl in _HALF_SPACE_PATTERNS:
        text = re.sub(pattern, repl, text)

    # 4. Ensure space after common punctuation for better segmentation
    text = re.sub(r"([.!?؟،؛:])([^\s\n])", r"\1 \2", text)

    # 5. Protect English terms / abbreviations from being mangled
    # (leave them as-is; Edge TTS handles mixed scripts reasonably)

    # 6. Collapse multiple spaces again
    text = re.sub(r" {2,}", " ", text)

    return text.strip()


def prepare_for_tts(text: str, max_chunk_chars: int = 2400) -> list[str]:
    """
    Normalize + split into TTS-friendly chunks that respect sentence boundaries.
    """
    text = normalize_persian(text)
    if len(text) <= max_chunk_chars:
        return [text]

    # Split on sentence-ending punctuation while keeping the punctuation
    sentences = re.split(r"(?<=[.!?؟])\s+", text)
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
            # If a single sentence is still too long, hard-split by words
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
                if buf:
                    current = buf
                else:
                    current = ""
            else:
                current = sent

    if current:
        chunks.append(current)

    return chunks or [text]
