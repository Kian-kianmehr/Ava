"""Persian normalization with preservation and validation of native tashkeel."""
from __future__ import annotations
import re
from difflib import SequenceMatcher

_ARABIC_TO_PERSIAN = str.maketrans({"ك":"ک","ي":"ی","ى":"ی","ة":"ه","ؤ":"و","إ":"ا","أ":"ا","ۀ":"ه"})
DIACRITICS_RE = re.compile(r"[\u064B-\u0652\u0670]")
PERSIAN_RE = re.compile(r"[\u0600-\u06FF]")
_TASHKEEL = set("\u064b\u064c\u064d\u064e\u064f\u0650\u0651\u0652\u0670")
_HALF_SPACE_PATTERNS = [
 (r"می\s+([\u0600-\u06FF]+)", r"می‌\1"),
 (r"نمی\s+([\u0600-\u06FF]+)", r"نمی‌\1"),
 # Join only a separated suffix. Never split real words such as دختر، بهتر، دفتر.
 (r"([^\s\u200c])\s+ها\b", r"\1‌ها"),
 (r"([^\s\u200c])\s+های\b", r"\1‌های"),
 (r"([^\s\u200c])\s+تر\b", r"\1‌تر"),
 (r"([^\s\u200c])\s+ترین\b", r"\1‌ترین"),
]
_ONES=["","یک","دو","سه","چهار","پنج","شش","هفت","هشت","نه"]
_TEENS=["ده","یازده","دوازده","سیزده","چهارده","پانزده","شانزده","هفده","هجده","نوزده"]
_TENS=["","ده","بیست","سی","چهل","پنجاه","شصت","هفتاد","هشتاد","نود"]
_HUNDREDS=["","صد","دویست","سیصد","چهارصد","پانصد","ششصد","هفتصد","هشتصد","نهصد"]
def _three_digits(n:int)->str:
 if not n:return ""
 h,r=divmod(n,100);t,o=divmod(r,10);parts=[]
 if h:parts.append(_HUNDREDS[h])
 if t==1:parts.append(_TEENS[o])
 else:
  if t:parts.append(_TENS[t])
  if o:parts.append(_ONES[o])
 return " و ".join(p for p in parts if p)
def number_to_persian_words(n:int)->str:
 if n<0:return "منفی "+number_to_persian_words(-n)
 if n==0:return "صفر"
 if n>999_999_999:return str(n)
 m,rest=divmod(n,1_000_000);th,ones=divmod(rest,1000);parts=[]
 if m:parts.append(_three_digits(m)+" میلیون")
 if th:parts.append(_three_digits(th)+" هزار")
 if ones:parts.append(_three_digits(ones))
 return " و ".join(parts)
def expand_numbers(text:str)->str:
 def repl(m):
  raw=m.group(0)
  return number_to_persian_words(int(raw)) if len(raw)<=6 else raw
 return re.sub(r"(?<![\w\u0600-\u06FF])\d{1,6}(?![\w\u0600-\u06FF])",repl,text)
_DIGIT_TRANSLATION = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
_PRONUNCIATION_HINTS = [
    (r"(?i)\bChatGPT\b", "چت جی‌پی‌تی"),
    (r"(?i)\bOpenAI\b", "اوپن اِی‌آی"),
    (r"(?i)\bYouTube\b", "یوتیوب"),
    (r"(?i)\bSpotify\b", "اسپاتیفای"),
    (r"(?i)\bGitHub\b", "گیت‌هاب"),
    (r"(?i)\bRender\b", "رِندِر"),
    (r"(?i)\bElevenLabs\b", "اِلِوِن لَبز"),
    (r"(?i)\bAPI\b", "اِی‌پی‌آی"),
    (r"(?i)\bURL\b", "یو‌آر‌اِل"),
    (r"(?i)\bHTTP\b", "اِچ‌تی‌تی‌پی"),
    (r"(?i)\bHTTPS\b", "اِچ‌تی‌تی‌پی‌اِس"),
    (r"(?i)\bHTML\b", "اِچ‌تی‌اِم‌اِل"),
    (r"(?i)\bCSS\b", "سی‌اِس‌اِس"),
    (r"(?i)\bJavaScript\b", "جاوااسکریپت"),
    (r"(?i)\bTypeScript\b", "تایپ‌اسکریپت"),
    (r"(?i)\bPython\b", "پایتون"),
    (r"(?i)\bCPU\b", "سی‌پی‌یو"),
    (r"(?i)\bGPU\b", "جی‌پی‌یو"),
    (r"(?i)\bRAM\b", "رَم"),
    (r"(?i)\bSQL\b", "اِس‌کیو‌اِل"),
    (r"(?i)\bJSON\b", "جِیسون"),
    (r"(?i)\bLLM\b", "اِل‌اِل‌اِم"),
    (r"(?i)\bTTS\b", "تی‌تی‌اِس"),
    (r"(?i)\bAI\b", "اِی‌آی"),
    (r"(?i)\bGPT\b", "جی‌پی‌تی"),
    (r"(?i)\bGPS\b", "جی‌پی‌اِس"),
    (r"(?i)\bGoogle\b", "گوگل"),
    (r"(?i)\bMicrosoft\b", "مایکروسافت"),
    (r"(?i)\bApple\b", "اَپِل"),
    (r"(?i)\bAmazon\b", "اَمِزون"),
    (r"(?i)\bMeta\b", "مِتا"),
    (r"(?i)\bClaude\b", "کلاود"),
    (r"(?i)\bGemini\b", "جِمِنای"),
    (r"(?i)\bLlama\b", "لاما"),
    (r"(?i)\bDeepSeek\b", "دیپ‌سیک"),
    (r"(?i)\bMidjourney\b", "میدجرنی"),
    (r"(?i)\bDALL[- ]?E\b", "دالی"),
    (r"(?i)\bSora\b", "سورا"),
    (r"(?i)\bNLP\b", "اِن‌اِل‌پی"),
    (r"(?i)\bML\b", "اِم‌اِل"),
    (r"(?i)\bIoT\b", "آی‌اوتی"),
    (r"(?i)\bURL\b", "یو‌آر‌اِل"),
    (r"(?i)\bSSH\b", "اِس‌اِس‌اِچ"),
    (r"(?i)\bTCP\b", "تی‌سی‌پی"),
    (r"(?i)\bIP\b", "آی‌پی"),
    (r"(?i)\bDNS\b", "دی‌اِن‌اِس"),
    (r"(?i)\bOAuth\b", "اُاُث"),
    (r"(?i)\bSDK\b", "اِس‌دی‌کِی"),
    (r"(?i)\bCLI\b", "سی‌اِل‌آی"),
    (r"(?i)\bUI\b", "یو‌آی"),
    (r"(?i)\bUX\b", "یو‌اِکس"),
    (r"(?i)\bIDE\b", "آی‌دی‌اِی"),
    (r"(?i)\bDevOps\b", "دِوآپس"),
    (r"(?i)\bDocker\b", "داکِر"),
    (r"(?i)\bKubernetes\b", "کوبِرنِتیز"),
    (r"(?i)\bPostgreSQL\b", "پُستگرِس‌کیو‌اِل"),
    (r"(?i)\bMySQL\b", "مای‌اِس‌کیو‌اِل"),
    (r"(?i)\bSQLite\b", "اِس‌کیو‌لایت"),
    (r"(?i)\bSupabase\b", "سوپابِیس"),
    (r"(?i)\bFirebase\b", "فایربِیس"),
    (r"(?i)\bFastAPI\b", "فَست‌اِی‌پی‌آی"),
    (r"(?i)\bDjango\b", "جَنگو"),
    (r"(?i)\bFlask\b", "فِلَسک"),
    (r"(?i)\bReact\b", "ری‌اَکت"),
    (r"(?i)\bNext\.js\b", "نِکست جی‌اِس"),
    (r"(?i)\bNode\.js\b", "نود جی‌اِس"),
    (r"(?i)\bnpm\b", "اِن‌پی‌اِم"),
    (r"(?i)\bGitLab\b", "گیت‌لَب"),
    (r"(?i)\bLinux\b", "لینوکس"),
    (r"(?i)\bWindows\b", "ویندوز"),
    (r"(?i)\bmacOS\b", "مَک‌اواس"),
    (r"(?i)\bAndroid\b", "اَندروید"),
    (r"(?i)\biOS\b", "آی‌اواس"),
    (r"(?i)\bTransformer\b", "ترَنسفورمِر"),
    (r"(?i)\bNeural Network\b", "شبکه عصبی"),
    (r"(?i)\bMachine Learning\b", "یادگیری ماشین"),
    (r"(?i)\bDeep Learning\b", "یادگیری عمیق"),
    (r"(?i)\bDataset\b", "دِیتاسِت"),
    (r"(?i)\bPrompt\b", "پرامپت"),
    (r"(?i)\bToken\b", "توکِن"),
    (r"(?i)\bEmbedding\b", "اِمبِدینگ"),
    (r"(?i)\bVector\b", "وِکتور"),
    (r"(?i)\bDatabase\b", "دِیتابِیس"),
    (r"(?i)\bCloud\b", "کلاود"),
    (r"(?i)\bServer\b", "سِروِر"),
    (r"(?i)\bFrontend\b", "فرانت‌اند"),
    (r"(?i)\bBackend\b", "بَک‌اند"),
    (r"(?i)\bPodcast\b", "پادکَست"),
    (r"(?i)\bSpotify\b", "اسپاتیفای"),
    (r"(?i)\bYouTube\b", "یوتیوب"),
    (r"(?i)\bElevenLabs\b", "اِلِوِن لَبز"),
    (r"(?i)\bRender\b", "رِندِر"),
    (r"(?i)\bSupabase\b", "سوپابِیس"),
]


def lexicon_size() -> int:
    """Number of supported English technical/product pronunciation rules."""
    return len(_PRONUNCIATION_HINTS)

def _expand_spoken_numbers(text: str) -> str:
    text = (text or "").translate(_DIGIT_TRANSLATION)

    def percent(match):
        value = match.group(1)
        return number_to_persian_words(int(value)) + " درصد"

    text = re.sub(r"(?<![\w\u0600-\u06FF])(\d{1,6})\s*%", percent, text)

    def decimal(match):
        whole, fraction = match.group(1), match.group(2)
        return number_to_persian_words(int(whole)) + " ممیز " + " ".join(
            number_to_persian_words(int(digit)) for digit in fraction
        )

    text = re.sub(r"(?<![\w\u0600-\u06FF])(\d{1,6})[٫.](\d{1,4})(?![\w\u0600-\u06FF])", decimal, text)
    return expand_numbers(text)
def _base_normalize(text:str)->str:
 text=text.translate(_ARABIC_TO_PERSIAN)
 text=re.sub(r"[ \t]+"," ",text);text=re.sub(r"\n{3,}","\n\n",text)
 for pattern,repl in _HALF_SPACE_PATTERNS:text=re.sub(pattern,repl,text)
 text=re.sub(r"([!?؟،؛:]|(?<!\d)\.)([^\s\n])",r"\1 \2",text)
 return re.sub(r" {2,}"," ",text).strip()
def normalize_persian(text:str)->str:
 """Normalize Persian typography but NEVER strip vowel marks."""
 return _base_normalize(text or "")
def normalize_display_script(text:str)->str:
 """Create readable transcript with tashkeel removed, without changing words."""
 return DIACRITICS_RE.sub("",_base_normalize(text or ""))
def normalize_tts_script(text:str)->str:
 """Normalize TTS text while preserving all LLM-authored diacritics."""
 if not text:return text
 text=_base_normalize(text)
 text=_expand_spoken_numbers(text)
 for pattern,repl in _PRONUNCIATION_HINTS:text=re.sub(pattern,repl,text)
 return text
def has_persian_diacritics(text:str)->bool:
 return bool(text and DIACRITICS_RE.search(text))
def diacritic_coverage(text:str)->float:
 words=re.findall(r"[\u0600-\u06FF]+",text or "")
 words=[w for w in words if any(ch.isalpha() for ch in w)]
 if not words:return 0.0
 return sum(any(ch in _TASHKEEL for ch in w) for w in words)/len(words)
def validate_script_pair(display_script:str,tts_script:str,min_coverage:float=0.55)->dict:
 if not isinstance(display_script,str) or len(display_script.strip())<100:raise ValueError("display_script is missing or too short")
 if not isinstance(tts_script,str) or len(tts_script.strip())<100:raise ValueError("tts_script is missing or too short")
 if not has_persian_diacritics(tts_script):raise ValueError("tts_script contains no Persian diacritics")
 coverage=diacritic_coverage(tts_script)
 if coverage<min_coverage:raise ValueError(f"tts_script diacritic coverage too low: {coverage:.1%}")
 def compact(s):
  s=DIACRITICS_RE.sub("",s).translate(_ARABIC_TO_PERSIAN)
  return re.sub(r"[^\u0600-\u06FF\w]","",s).casefold()
 a,b=compact(display_script),compact(tts_script)
 similarity=SequenceMatcher(None,a,b).ratio()
 if similarity<0.985:raise ValueError(f"display_script and tts_script content mismatch ({similarity:.1%})")
 return {"diacritic_coverage":coverage,"content_similarity":similarity}
def prepare_for_tts(text:str,max_chunk_chars:int=900)->list[str]:
 text=normalize_tts_script(text)
 if len(text)<=max_chunk_chars:return [text]
 sentences=re.split(r"(?<=[.!?؟])\s+",text);chunks=[];current=""
 for sent in sentences:
  if not sent.strip():continue
  if len(current)+len(sent)+1<=max_chunk_chars:current=(current+" "+sent).strip()
  else:
   if current:chunks.append(current)
   if len(sent)>max_chunk_chars:
    buf=""
    for word in sent.split():
     if len(buf)+len(word)+1>max_chunk_chars:
      if buf:chunks.append(buf)
      buf=word
     else:buf=(buf+" "+word).strip()
    current=buf
   else:current=sent
 if current:chunks.append(current)
 return chunks or [text]
def estimate_duration_minutes(script:str,wpm:int=130)->float:
 return len((script or "").split())/max(80,wpm)


def apply_basic_tashkeel(text: str) -> str:
    """Lightweight free-path diacritizer for offline/demo TTS."""
    if not text:
        return text
    replacements = [
        (r'(?<![\u064B-\u0652])\bو\b', 'وَ'),
        (r'(?<![\u064B-\u0652])\bدر\b', 'دَر'),
        (r'(?<![\u064B-\u0652])\bاز\b', 'اَز'),
        (r'(?<![\u064B-\u0652])\bبه\b', 'بِه'),
        (r'(?<![\u064B-\u0652])\bکه\b', 'کِه'),
        (r'(?<![\u064B-\u0652])\bبرای\b', 'بَرای'),
        (r'(?<![\u064B-\u0652])\bیک\b', 'یِک'),
        (r'(?<![\u064B-\u0652])\bهم\b', 'هَم'),
        (r'(?<![\u064B-\u0652])\bاگر\b', 'اَگَر'),
        (r'(?<![\u064B-\u0652])\bولی\b', 'وَلی'),
        (r'(?<![\u064B-\u0652])\bاما\b', 'اَمّا'),
        (r'(?<![\u064B-\u0652])\bچرا\b', 'چِرا'),
        (r'(?<![\u064B-\u0652])\bچه\b', 'چِه'),
    ]
    out = text
    for pat, rep in replacements:
        out = re.sub(pat, rep, out)
    return out


def free_paired_scripts(display: str) -> dict[str, str]:
    """Build a free-mode paired script: clean display + lightly marked TTS variant."""
    display_n = normalize_display_script(display)
    tts_n = normalize_tts_script(apply_basic_tashkeel(display_n))
    return {"display_script": display_n, "tts_script": tts_n}
