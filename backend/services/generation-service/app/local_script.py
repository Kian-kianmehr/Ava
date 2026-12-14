"""
Local Persian script generator for AVA.

CRITICAL RULE: Never pad duration by repeating paragraphs or sentences.
Respects: duration, format, speakers, tone.
"""

from __future__ import annotations

import re
from typing import Any


def _clean_topic(topic: str) -> str:
    topic = (topic or "").strip()
    topic = re.sub(r"\s+", " ", topic)
    return topic[:300] if topic else "موضوع انتخابی"


def _is_dialogue(req: dict[str, Any]) -> bool:
    speakers = int(req.get("speakers") or 1)
    fmt = (req.get("format") or "").strip()
    voice = (req.get("voice_id") or "").strip()
    return (
        speakers > 1
        or fmt in ("گفتگو", "گفت‌وگو", "dialogue", "گفت‌وگوی دو نفره")
        or voice == "fa-mixed"
    )


def local_persian_script(req: dict[str, Any]) -> str:
    topic = _clean_topic(req.get("topic", ""))
    duration = int(req.get("duration_minutes") or 10)
    speakers = int(req.get("speakers") or 1)
    format_label = (req.get("format") or "مستند").strip()
    tone = (req.get("tone") or "هوشمند و خودمانی").strip()
    dialogue = _is_dialogue(req)

    # Scale sections with duration without repetition
    # ~4–5 min of dense spoken content per section
    max_sections = max(4, min(11, 3 + duration // 5))

    # Format-specific framing
    if format_label in ("آموزشی", "آموزشی و تحلیلی"):
        style_note = "با رویکرد آموزشی و تحلیلی، مفاهیم را گام‌به‌گام باز کن و مثال کاربردی بزن."
        closing = f"در پایان این قسمت آموزشی درباره «{topic}»، یک نکته را با خودتان نگه دارید و در موقعیت واقعی امتحانش کنید."
    elif format_label in ("داستانی",):
        style_note = "با لحن روایی و داستانی پیش برو؛ صحنه بساز، جزئیات حسی بده و قوس روایی داشته باش."
        closing = f"داستان «{topic}» این‌جا تمام نمی‌شود؛ فقط یک فصل از آن را شنیدیم."
    elif format_label in ("گفتگو", "گفت‌وگو", "گفت‌وگوی دو نفره", "dialogue"):
        style_note = "فضای گفت‌وگوی زنده و رفت‌وبرگشتی بساز."
        closing = f"ممنون که در این گفت‌وگو درباره «{topic}» همراه بودید."
    else:  # مستند / default
        style_note = "با لحن مستند و روایی، لایه‌های موضوع را باز کن و از قطعیت بیش از حد پرهیز کن."
        closing = f"تا قسمت بعد درباره «{topic}»، کنجکاو و دقیق بمانید."

    intro_solo = (
        f"سلام. امروز درباره «{topic}» حرف می‌زنیم. "
        f"لحن این قسمت {tone} است. {style_note}"
    )
    intro_a = (
        f"مجری اول: سلام. امروز می‌خواهیم درباره «{topic}» گپ بزنیم. "
        f"لحن‌مان {tone} است. {style_note}"
    )
    intro_b = "مجری دوم: آماده‌ام. از کجا شروع کنیم؟"

    # Distinct content angles — never reused as padding
    angles = [
        (
            "شروع و طرح مسئله",
            f"وقتی به «{topic}» فکر می‌کنیم، اولین تصویر ذهنی‌مان اغلب ترکیبی از تجربه شخصی و شنیده‌هاست. "
            f"اگر کمی مکث کنیم، می‌بینیم بخشی از این تصویر روشن است و بخشی فقط عادت ذهنی. "
            f"همین تمایز نقطه شروع بحث امروز است.",
        ),
        (
            "مرزبندی مفهوم",
            f"یکی از خطاهای رایج درباره «{topic}» قاطی‌کردن چند مفهوم نزدیک است. "
            f"وقتی مرزها را روشن کنیم، سؤال‌های بعدی دقیق‌تر می‌شوند و از نتیجه‌گیری عجولانه فاصله می‌گیریم.",
        ),
        (
            "چرا اهمیت دارد",
            f"اهمیت «{topic}» فقط به کاربرد فوری‌اش محدود نیست. "
            f"گاهی یک ایده کمک می‌کند تجربه‌های روزمره را بهتر بفهمیم یا تصمیم‌هایمان را بازبینی کنیم. "
            f"ارزش این بحث را در پرسش‌هایی می‌بینیم که بعد از شنیدن هنوز می‌مانند.",
        ),
        (
            "یک موقعیت ملموس",
            f"بیایید «{topic}» را از تعریف رسمی بیرون بیاوریم و به یک موقعیت واقعی نزدیک کنیم. "
            f"در لحظه‌ای که پاسخ ساده نداریم، این مفهوم چه کمکی می‌کند و چه چیزی را هنوز مبهم می‌گذارد؟",
        ),
        (
            "برداشت اول و بازنگری",
            f"برداشت اولیه از «{topic}» ممکن است درست، ناقص یا نیازمند اصلاح باشد. "
            f"از خودمان بپرسیم: چه فرض‌هایی پشت این برداشت است؟ آیا مثال مخالفی قابل تصور است؟",
        ),
        (
            "دو زاویه",
            f"می‌توان «{topic}» را هم کاربردی دید و هم عمیق‌تر. "
            f"این دو نگاه دشمن هم نیستند؛ ترکیب‌شان معمولاً تصویر متعادل‌تری می‌سازد.",
        ),
        (
            "سوءبرداشت‌های رایج",
            f"خطر رایج این است که یک مثال جذاب را به کل «{topic}» تعمیم بدهیم. "
            f"هر نتیجه را باید پرسید: دقیقاً درباره چه چیزی است و چه چیزهایی را پوشش نمی‌دهد؟",
        ),
        (
            "پرسش‌های باز",
            f"به جای پاسخ نهایی، چند پرسش را باز می‌گذاریم: چه چیزی را بدیهی فرض کرده‌ایم؟ "
            f"اگر شرایط عوض شود، نتیجه‌مان عوض می‌شود؟ مخالف محتمل چه دلیلی دارد؟",
        ),
        (
            "پیوند با تجربه",
            f"هر شنونده می‌تواند «{topic}» را با تجربه خودش مقایسه کند. "
            f"آیا نگاه امروز با نگاه گذشته تفاوت دارد؟ این مقایسه موضوع را از انتزاع خارج می‌کند.",
        ),
        (
            "محدودیت دانایی",
            f"در بحث جدی درباره «{topic}» جایی برای ندانستن لازم است. "
            f"اگر بخشی نیازمند داده یا تخصص بیشتر است، بهتر است صادقانه مشخص شود.",
        ),
        (
            "جمع‌بندی",
            f"تا اینجا از طرح مسئله، مرزبندی، اهمیت، مثال و بازنگری عبور کردیم. "
            f"هدف رسیدن به یک حکم قطعی نبود؛ هدف صورت‌بندی دقیق‌تر مسئله بود. "
            f"{closing}",
        ),
    ]

    chosen = angles[:max_sections]

    if dialogue:
        parts: list[str] = [intro_a, intro_b]
        for i, (title, body) in enumerate(chosen):
            if i % 2 == 0:
                parts.append(f"مجری دوم: {body}")
                parts.append(
                    f"مجری اول: نکته خوبی بود. اگر از زاویه دیگری به «{topic}» نگاه کنیم، "
                    f"سؤال تازه‌ای پیش می‌آید که قبلاً کمتر دیده می‌شد."
                )
            else:
                parts.append(f"مجری اول: {body}")
                parts.append(
                    f"مجری دوم: موافقم. این تمایز کمک می‌کند از کلی‌گویی فاصله بگیریم."
                )
        parts.append(f"مجری اول: {closing}")
        parts.append("مجری دوم: ممنون که همراه این گفت‌وگو بودید.")
        script = "\n\n".join(parts)
    else:
        blocks = [intro_solo]
        for title, body in chosen:
            blocks.append(f"{title}\n{body}")
        blocks.append(closing)
        script = "\n\n".join(blocks)

    return f"پادکست درباره {topic}\n\n" + script
