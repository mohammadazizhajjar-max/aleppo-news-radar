#!/usr/bin/env python3
"""
fetch_telegram.py
يجلب الأخبار تلقائياً من قنوات تيليغرام العامة وGoogle News RSS
مع فلترة جغرافية صارمة لإبقاء أخبار مدينة حلب وريفها فقط (وخصوصاً ريف حلب الشرقي)
وحذف أخبار المحافظات الأخرى تماماً.
"""

from concurrent.futures import ThreadPoolExecutor, as_completed
import hashlib
import json
import os
import re
import time
import urllib.parse
import xml.etree.ElementTree as ET
from datetime import datetime, timezone, timedelta
from email.utils import parsedate_to_datetime
import requests
from bs4 import BeautifulSoup

SYRIA_TZ = timezone(timedelta(hours=3))

# كلمات ريف حلب الشرقي (أولوية قصوى)
REGION_KEYWORDS = {
    "al_bab": [
        "الباب", "مدينة الباب", "ريف الباب", "قباسين", "بزاعة", "تادف", "الراعي",
        "العريمة", "سوسيان", "قبتان"
    ],
    "manbij": [
        "منبج", "مدينة منبج", "ريف منبج", "سد تشرين", "الخفسة",
        "أبو قلقل", "أبو كهف", "جسر قرقوزاق", "قرقوزاق"
    ],
    "deir_hafer": [
        "دير حافر", "كويرس", "مطار كويرس", "رسم الحرمل", "تل أيوب", "حميمة"
    ],
    "jarabulus": [
        "جرابلس", "معبر جرابلس", "ريف جرابلس", "غندورة", "الشيوخ", "الحلوانية"
    ],
    "maskanah": [
        "مسكنة", "مدينة مسكنة", "دبسي", "سهل مسكنة", "المسكنة"
    ],
    "as_safira": [
        "السفيرة", "ريف السفيرة", "خناصر", "طريق خناصر", "تل عرن", "تل حاصل", "جبل الحص"
    ],
    "aleppo": [
        "حلب", "مدينة حلب", "ريف حلب", "الريف الحلبي", "محافظة حلب", "شهباء",
        "الشيخ نجار", "قلعة حلب", "الحمدانية", "الجميلية", "الشعار", "سيف الدولة",
        "الأعظمية", "صلاح الدين", "السكرية", "الراموسة", "النيرب", "مطار حلب",
        "الشيخ مقصود", "الأشرفية", "السليمانية", "حلب الجديدة", "الفرقان", "الشهباء",
        "أعزاز", "اعزاز", "عفرين", "مارع", "صوران", "أخترين", "اخترين", "تل رفعت",
        "دارة عزة", "الأتارب", "الاتارب", "جنديرس", "راجو", "شران", "عين العرب", "كوباني"
    ],
}

# أسماء المحافظات الأخرى لاستبعاد أخبارها غير المرتبطة بحلب
OTHER_GOVERNORATES = [
    "دمشق", "ريف دمشق", "حمص", "حماة", "اللاذقية", "طرطوس",
    "درعا", "السويداء", "القنيطرة", "دير الزور", "الرقة", "الحسكة", "القامشلي", "إدلب", "ادلب"
]

# القنوات المحلية الخاصة بحلب وريفها (يُقبل منها أي خبر ما لم يتحدث فقط عن محافظة أخرى)
LOCAL_ALEPPO_REGIONS = {"aleppo", "al_bab", "manbij", "deir_hafer", "jarabulus", "maskanah", "as_safira"}

URGENT_WORDS = [
    "عاجل", "انفجار", "قصف", "غارة", "حريق", "إغلاق طريق", "إغلاق مؤقت",
    "تحذير عاجل", "طوارئ", "حادث سير", "حادث مروري", "انقطاع مفاجئ",
    "سيول", "فيضانات", "إخلاء", "انهيار", "ألغام"
]
IMPORTANT_WORDS = ["افتتاح", "مشروع", "قرار", "جولة", "اجتماع", "دعوة", "بيان", "تأهيل", "تخفيض", "توزيع"]

CATEGORY_KEYWORDS = {
    "emergency": ["عاجل", "إغلاق", "تحذير", "حادث", "حريق", "طوارئ", "ضباب", "سيول", "إخلاء", "انفجار", "قصف", "ألغام"],
    "stories": [
        "قصة", "حكاية", "إنسانية", "انسانية", "مبادرة", "متطوع", "تطوع", "ملهم", "موهبة",
        "حرفة", "حرفي", "حرفيون", "حرفية", "مهنة", "تراث", "تراثي", "يدوية", "صناعة يدوية",
        "صابون الغار", "الغار", "نول", "حياكة", "نحاس", "نحاسيات", "فخار", "خزف", "نجارة",
        "تطريز", "شرقيات", "صناعة تقليدية", "أسواق قديمة", "السوق القديم", "خياطة", "خباز",
        "حلواني", "فنان", "رسام", "خطاط", "مصور", "مسن", "إعاقة", "ذوي الهمم", "حكايات"
    ],
    "events": ["دعوة", "افتتاح", "معرض", "ملتقى", "فعالية", "مؤتمر", "مهرجان", "ندوة", "احتفال"],
    "health_edu": ["مشفى", "مستشفى", "صحة", "مدرسة", "مدارس", "جامعة", "تربية", "إسعاف", "امتحانات", "لقاح"],
    "economy": ["أسعار", "سوق", "صناعة", "صناعيين", "تجارة", "محاصيل", "زراعة", "ليرة", "دولار", "تصدير", "مصانع"],
    "services": ["كهرباء", "مياه", "محطة", "بلدية", "طريق", "طرق", "صيانة", "إنارة", "نظافة", "خبز", "فرن", "مواصلات"],
}


# أسماء القرى (من ويكيبيديا العربية). الأسماء المفردة تُحتسب فقط بعد: قرية/بلدة/ضيعة/مزرعة
VILLAGES = {
    "al_bab": """أعبد،بزاعة،سرجة كبيرة،البرج،حدث،حزوان،المقري،مران،النيربية،نعمان،عولان،قباسين،قديران،قمة داغلباش،قبة الشيخ،سفلانية،شعالة،شدود،شيخ علوان،شيخ جراح،الشيخ كيف،سوسيان،سوسنباط،صوران،تل جرجي،تل رحال،أم العمد،وقاح،
أبو جبار،أبو طلطل،عران،برلهين،عمية كبيرة،فيخة كبيرة،دير قاق،عين الذهب،عيشة،خربة كيار،الكيطة،مغارة أبو جبار،عويشية،قصر البريج،سرحان،شيخ دن،تادف،طومان،
الراعي،العامرية،الأثرية،عياشة،باب ليمون،هضبات،حاجي كوسة،حاجي ولي،حليصة،جبين،كرسنلي،المتمنة،صندي،شاوة،تل عطية،تل عيشة،تل الهوى،تل ميزاب،تليلة،طويران،أم الثدايا،
عريمة،العجمي،برشايا،نباتة كبيرة،سكرية كبيرة،تفريعة كبيرة،الحجيلة،حوتة،الشيخ ناصر،جبلة الحمرة،جب الدم،جب نعسان،جب سلطان،الجرنية،الكريدية،سكرية صغيرة،تفريعة صغيرة،المزروفة،أولاشة،العميانة،شويحة،ترحين،الثعلبية،أم عدسة عجمي،أم شكيف،البويهج،قنافذة""",
    "manbij": """أبو جرين،عنزاوية،أرنبية،عسلية،عرب حسن كبير،حية كبيرة،جب الكلب كبير،جرن كبير،كابر كبير،خاروفية كبيرة،مدنة كبيرة،مقطع حجر كبير،محترق كبير،عوسجلي كبير،طحنة كبيرة،بئر خللو،قرعة كبيرة،بوير،بطوشية،دادات،دندنية،عين النخيل،الفارات،الحجر الأبيض،الحمدونية،الحمران،
منلا أسعد،مشرفة البوير،مغيرات،ميلويران،معيصرة،قلعة نجم،أوشرية،قبر إيمو،قناة الغرة،رسم الأخضر،راطونية،سعن الغزال،صيادة،شنهصة،
شويحة خزناوي،تل أخضر،تل رفيع،تل ياسطي،أم عدسة الفارات،أم عظام،أم السطح،أم جلال،أم جلود،أم ميال جفتلك،زونقل،الدويحة،أم الصفا،أم عدس فرس،خريجة،مشرفة زكريا،نواجة شمالي كبير""",
    "maskanah": """بابيري،ردة كبيرة،جب الحمام،خان الشعر،خربة صليب،مدينة الغار،المفتاحية،مجمع حطين،رجم الأقرع،رأس العين البومانع،رسم البوخر،سموقة،جنوب جديعة،تل توتون،المخروم،بير سالم،تل العبر""",
    "jarabulus": """عين البيضا،الحلوانية،حلونجي،الحجلية،جرابلس تحتاني،أم روثة تحتاني،مرمى الحجر،قيراطة،صريصات،تل العمارة،ظهر المغاير""",
    "deir_hafer": """عاكولة،حميمة كبيرة،حميمة صغيرة،مبعوجة،رسم الحرمل،تل أيوب،أم المرة،أم زليلة،كويرس شرقي،الجبول""",
    "as_safira": """عبدة موسى،حجارة كبيرة،شلالة كبيرة،هربكية،جب العلي،جب الأعمى،جب جاسم،خناصر،رسم النفل،رسم السيالة،بطحة أم ميال،روضة الفطامي،قرباطية""",
}

AR_DIACRITICS_RE = re.compile(r"[\u064B-\u065F\u0670\u0640]")
DOOR_IDIOM_RE = re.compile(
    r"(?:فتح|يفتح|تفتح|نفتح|أغلق|اغلق|يغلق|تغلق|إغلاق|اغلاق|سد|يسد|طرق|يطرق|وراء|خلف|أمام|امام|من\s+هذا|في\s+هذا|على\s+هذا)\s+الباب(?![ء-ي])"
)


def _strip_diacritics(text: str) -> str:
    return AR_DIACRITICS_RE.sub("", text or "")


def _build_word_pattern(words: list) -> re.Pattern:
    """يبني نمط Regex بحدود كلمات عربية دقيقة مع دعم السوابق (و/ب/ف/ل/ك و للـ) لمنع المطابقة الجزئية مثل الباب/البابا."""
    parts = []
    for w in words:
        w = _strip_diacritics(w.strip())
        if not w:
            continue
        if w.startswith("ال") and len(w) > 2:
            rest = re.escape(w[2:])
            parts.append(rf"(?:[وبفك]?ال|لل){rest}")
        else:
            parts.append(rf"[وبفلك]?{re.escape(w)}")
    return re.compile(rf"(?<![ء-ي])(?:{'|'.join(parts)})(?![ء-ي])")


REGION_PATTERNS = {rid: _build_word_pattern(words) for rid, words in REGION_KEYWORDS.items()}
OTHER_GOV_PATTERN = _build_word_pattern(OTHER_GOVERNORATES)
URGENT_PATTERN = _build_word_pattern(URGENT_WORDS)
IMPORTANT_PATTERN = _build_word_pattern(IMPORTANT_WORDS)
CATEGORY_PATTERNS = {cat: _build_word_pattern(words) for cat, words in CATEGORY_KEYWORDS.items()}


def _village_pattern(names):
    names = [_strip_diacritics(n.strip()) for n in names.replace("\n", "").split("،") if n.strip()]
    multi = "|".join(re.escape(n) for n in names if " " in n)
    single = "|".join(re.escape(n) for n in names if " " not in n)
    end = r"(?![ء-ي])"
    return re.compile(rf"(?<![ء-ي])[وبل]?(?:{multi or '(?!)'}){end}|(?:قرية|قرى|بلدة|ضيعة|مزرعة)\s+(?:{single or '(?!)'}){end}")


VILLAGE_PATTERNS = {rid: _village_pattern(v) for rid, v in VILLAGES.items()}


def find_aleppo_region(text: str):
    """يعيد معرّف المنطقة إذا ذكر النص حلب أو ريفها، وإلا يعيد None."""
    clean = _strip_diacritics(text)
    clean_no_door = DOOR_IDIOM_RE.sub(" ", clean)
    # نبدأ بريف حلب الشرقي أولاً لدقة التوزيع الجغرافي
    for rid in ["al_bab", "manbij", "deir_hafer", "jarabulus", "maskanah", "as_safira", "aleppo"]:
        if rid == "aleppo":  # القرى قبل مدينة حلب، حتى لا يضيع "قرية كذا بريف حلب"
            for vid, pattern in VILLAGE_PATTERNS.items():
                if pattern.search(clean):
                    return vid
        target_text = clean_no_door if rid == "al_bab" else clean
        if REGION_PATTERNS[rid].search(target_text):
            return rid
    return None


def mentions_other_gov_only(text: str) -> bool:
    """True إذا ذكر النص محافظة أخرى دون أي ذكر لحلب أو ريفها."""
    clean = _strip_diacritics(text)
    has_other = OTHER_GOV_PATTERN.search(clean) is not None
    has_aleppo = find_aleppo_region(clean) is not None
    return has_other and not has_aleppo


def filter_and_detect_region(text: str, channel_region: str):
    """
    فلترة صارمة:
    - للقنوات العامة (auto): يُقبل الخبر فقط إذا ذكر صراحةً حلب أو إحدى مناطق ريفها.
    - للقنوات المحلية الخاصة بحلب/الريف: يُقبل الخبر ما لم يتحدث فقط عن محافظة أخرى.
    """
    matched = find_aleppo_region(text)
    if matched:
        return matched

    if channel_region in LOCAL_ALEPPO_REGIONS:
        if mentions_other_gov_only(text):
            return None
        return channel_region

    # قناة عامة ولم يذكر النص حلب أو ريفها -> يُستبعد الخبر تماماً
    return None


def detect_category(text: str) -> str:
    clean = _strip_diacritics(text)
    for cat, pattern in CATEGORY_PATTERNS.items():
        if pattern.search(clean):
            return cat
    return "services"


def detect_urgency(text: str) -> str:
    clean = _strip_diacritics(text)
    if URGENT_PATTERN.search(clean):
        return "urgent"
    if IMPORTANT_PATTERN.search(clean):
        return "important"
    return "normal"


def normalize_text(text: str) -> str:
    text = re.sub(r"https?://\S+", "", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def _smart_truncate(text: str, max_len: int) -> str:
    text = text.strip()
    if len(text) <= max_len:
        return text
    cut = text[:max_len].rsplit(" ", 1)[0].strip()
    return (cut if len(cut) >= max_len // 2 else text[:max_len].strip()) + "…"


def extract_clean_title(raw_with_newlines: str, fallback_raw: str) -> str:
    """يستخرج عنواناً متكاملاً دون قصّ العبارات القصيرة أو التوقف عند الوسوم (#حلب، بحضور رسمي)."""
    lines = []
    for ln in raw_with_newlines.splitlines():
        cleaned = normalize_text(ln)
        if not cleaned:
            continue
        # تجاهل السطور التي تتكون من وسوم فقط أو رموز تعبيرية فقط
        without_tags = re.sub(r"#[\w\u0600-\u06FF_]+", "", cleaned).strip(" |•-–—:📌🔴🚨⚡📱🎬📷")
        if len(without_tags) < 6:
            continue
        lines.append(cleaned)

    candidate = ""
    for ln in lines:
        sentences = [s.strip() for s in re.split(r"[\.!؟]+(?:\s+|$)", ln) if s.strip()]
        for sent in sentences:
            if not candidate:
                candidate = sent
            elif len(candidate) < 38:
                candidate = f"{candidate} — {sent}"
            else:
                break
        if len(candidate) >= 38:
            break

    if len(candidate) < 20:
        candidate = fallback_raw
    return _smart_truncate(candidate, 130)


def make_id(prefix: str, text: str) -> str:
    digest = hashlib.md5(text.encode("utf-8")).hexdigest()[:10]
    return f"{prefix}_{digest}"


def format_relative_time(ts: int) -> str:
    diff = max(0, int(time.time()) - ts)
    if diff < 120:
        return "الآن"
    if diff < 3600:
        return f"منذ {diff // 60} دقيقة"
    if diff < 86400:
        hours = diff // 3600
        return "منذ ساعة" if hours == 1 else f"منذ {hours} ساعات"
    days = diff // 86400
    return "منذ يوم" if days == 1 else f"منذ {days} أيام"


def fetch_telegram_channel(ch: dict, limit: int = 12) -> list:
    handle = str(ch.get("handle", "")).strip().lstrip("@")
    channel_region = str(ch.get("regionId", "auto")).strip()
    if not handle or handle.startswith("PUT_CHANNEL") or not ch.get("enabled", True):
        return []

    url = f"https://t.me/s/{handle}"
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
    results = []
    now_ts = time.time()
    try:
        resp = requests.get(url, headers=headers, timeout=12)
        if resp.status_code != 200:
            print(f"[WARN] Telegram @{handle}: HTTP {resp.status_code}")
            return []
        soup = BeautifulSoup(resp.text, "html.parser")
        # نوسّع الفحص لآخر 20 منشور من كل قناة (الأحدث أولاً) حتى نلتقط أخبار حلب خلال آخر 24 ساعة
        wraps = list(reversed(soup.select(".tgme_widget_message_wrap")[-20:]))
        for wrap in wraps:
            text_el = wrap.select_one(".tgme_widget_message_text")
            if not text_el:
                continue
            raw_lines = text_el.get_text("\n", strip=True)
            raw = normalize_text(raw_lines)
            if len(raw) < 25:
                continue

            ts = int(now_ts)
            time_el = wrap.select_one("time[datetime]")
            if time_el and time_el.get("datetime"):
                try:
                    dt = datetime.fromisoformat(time_el["datetime"].replace("Z", "+00:00"))
                    ts = int(dt.timestamp())
                except Exception:
                    pass
            # استبعاد منشورات تيليغرام الأقدم من 24 ساعة لتوحيد الحداثة وتوفير حصة Gemini
            if now_ts - ts > 86400:
                continue

            region_id = filter_and_detect_region(raw, channel_region)
            if not region_id:
                continue

            title = extract_clean_title(raw_lines, raw)
            summary = _smart_truncate(raw, 260)

            date_link = wrap.select_one("a.tgme_widget_message_date")
            post_url = (date_link.get("href") or "").strip() if date_link else ""
            if not post_url.startswith("http"):
                post_url = f"https://t.me/{handle}"

            results.append({
                "id": make_id(f"tg_{handle}", title),
                "title": title,
                "summary": summary,
                "regionId": region_id,
                "category": detect_category(raw),
                "urgency": detect_urgency(raw),
                "sourceName": (ch.get("label") or f"@{handle}") + " (تيليغرام)",
                "sourceType": "تيليغرام",
                "sourcesCount": 1,
                "timestampLabel": format_relative_time(ts),
                "createdAt": ts,
                "url": post_url,
                "saved": False,
            })
            if len(results) >= limit:
                break
    except Exception as exc:
        print(f"[ERROR] Telegram @{handle}: {exc}")
    return results


def _fetch_single_google_news(q: str, limit: int = 8) -> list:
    results = []
    headers = {"User-Agent": "Mozilla/5.0"}
    encoded = urllib.parse.quote(q + " when:1d")
    url = f"https://news.google.com/rss/search?q={encoded}&hl=ar&gl=SY&ceid=SY:ar"
    try:
        resp = requests.get(url, headers=headers, timeout=12)
        if resp.status_code != 200:
            return []
        root = ET.fromstring(resp.content)
        for item in root.findall("./channel/item"):
            title_raw = (item.findtext("title") or "").strip()
            if not title_raw:
                continue
            source_el = item.find("source")
            source_name = source_el.text.strip() if (source_el is not None and source_el.text) else "Google News"
            clean_title = title_raw.rsplit(" - ", 1)[0].strip()

            # فلترة صارمة: نعتمد على عنوان الخبر فقط (وليس نص البحث) لمنع تسرب أخبار محافظات أخرى
            region_id = find_aleppo_region(clean_title)
            if not region_id:
                continue

            pub_date = item.findtext("pubDate") or ""
            try:
                ts = int(parsedate_to_datetime(pub_date).timestamp())
            except Exception:
                continue  # بلا تاريخ: لا نعتبره جديداً
            if time.time() - ts > 86400:
                continue

            item_link = (item.findtext("link") or "").strip()

            results.append({
                "id": make_id("gn", clean_title),
                "title": _smart_truncate(clean_title, 140),
                "summary": f"خبر مرصود عبر {source_name} (حلب وريفها).",
                "regionId": region_id,
                "category": detect_category(clean_title),
                "urgency": detect_urgency(clean_title),
                "sourceName": source_name,
                "sourceType": "موقع إخباري",
                "sourcesCount": 1,
                "timestampLabel": format_relative_time(ts),
                "createdAt": ts,
                "url": item_link,
                "saved": False,
            })
            if len(results) >= limit:
                break
    except Exception as exc:
        print(f"[ERROR] Google News ({q}): {exc}")
    return results


def fetch_google_news_rss(queries: list, limit: int = 8) -> list:
    if not queries:
        return []
    results = []
    with ThreadPoolExecutor(max_workers=6) as pool:
        futures = [pool.submit(_fetch_single_google_news, q, limit) for q in queries]
        for fut in as_completed(futures):
            try:
                results.extend(fut.result())
            except Exception as exc:
                print(f"[ERROR] Google News worker: {exc}")
    return results


def _feed_urls(site: str) -> list:
    """عناوين RSS المحتملة لموقع: المعلنة في صفحته ثم المسارات الشائعة (مع التوقف السريع عند فشل الاتصال)."""
    found = []
    try:
        page = requests.get(site, headers={"User-Agent": "Mozilla/5.0"}, timeout=7)
        if page.status_code >= 400:
            return []
        for tag in re.findall(r"<link\b[^>]*>", page.text):
            href = re.search(r"""href=["']([^"']+)""", tag)
            if href and re.search(r"(rss|atom)\+xml", tag):
                found.append(urllib.parse.urljoin(page.url, href.group(1)))
    except Exception:
        return []
    root = "{0.scheme}://{0.netloc}".format(urllib.parse.urlparse(site))
    seen = set()
    urls = []
    for u in found[:2] + [root + "/feed", root + "/rss"]:
        if u not in seen:
            seen.add(u)
            urls.append(u)
    return urls


def _fetch_single_rss_site(site: str) -> list:
    results = []
    atom = "{http://www.w3.org/2005/Atom}"
    name = urllib.parse.urlparse(site).netloc.replace("www.", "")
    entries = []
    for url in _feed_urls(site):
        try:
            resp = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=7)
            if resp.status_code != 200:
                continue
            root = ET.fromstring(resp.content)
            entries = root.findall("./channel/item") or root.findall(atom + "entry")
        except Exception:
            continue
        if entries:
            break
    kept = 0
    for item in entries:
        title = (item.findtext("title") or item.findtext(atom + "title") or "").strip()
        region_id = find_aleppo_region(title) if title else None
        if not region_id:
            continue
        try:
            date = item.findtext("pubDate")
            if date:
                ts = int(parsedate_to_datetime(date).timestamp())
            else:
                date = item.findtext(atom + "published") or item.findtext(atom + "updated")
                ts = int(datetime.fromisoformat(date.replace("Z", "+00:00")).timestamp())
        except Exception:
            continue
        if time.time() - ts > 86400:
            continue
        link = (item.findtext("link") or "").strip()
        if not link:
            el = item.find(atom + "link")
            link = el.get("href", "") if el is not None else ""
        kept += 1
        results.append({
            "id": make_id("rss", title), "title": _smart_truncate(title, 140),
            "summary": f"خبر مرصود من {name}.", "regionId": region_id,
            "category": detect_category(title), "urgency": detect_urgency(title),
            "sourceName": name, "sourceType": "موقع إخباري", "sourcesCount": 1,
            "timestampLabel": format_relative_time(ts), "createdAt": ts,
            "url": link, "saved": False,
        })
    print(f"[RSS] {name}: {len(entries)} entries, {kept} kept")
    return results


def fetch_direct_rss(sites: list) -> list:
    """سحب مباشر متوازي من RSS المواقع: آخر 24 ساعة وأخبار مناطق حلب فقط."""
    if not sites:
        return []
    results = []
    with ThreadPoolExecutor(max_workers=6) as pool:
        futures = [pool.submit(_fetch_single_rss_site, site) for site in sites]
        for fut in as_completed(futures):
            try:
                results.extend(fut.result())
            except Exception as exc:
                print(f"[ERROR] Direct RSS worker: {exc}")
    return results


DEDUP_STOPWORDS = {
    "حلب", "مدينه", "محافظه", "ريف", "الريف", "وريفها", "سوريا", "سوريه", "سوري", "السوري", "السوريه",
    "اليوم", "يوم", "امس", "غدا", "عاجل", "الان", "فيديو", "صوره", "صور", "شاهد", "مراسلنا", "مصدر",
    "خبر", "مرصود", "عبر", "موقع", "قناه", "منصه", "اخبار", "صحيفه", "وكاله", "تلفزيون",
    "جمعه", "سبت", "احد", "اثنين", "ثلاثاء", "اربعاء", "خميس", "قريه", "بلده",
    "شمالي", "شرقي", "غربي", "جنوبي", "حول", "خلال", "حيث", "التي", "الذي",
    "الذين", "علي", "الي", "هذا", "هذه", "ذلك", "تلك", "كانون", "اول", "ثاني", "بحضور",
    "مزيد", "تفاصيل", "تصميم", "البوم", "بشان", "ضمن", "بين", "بعد", "قبل", "تحت", "امام",
}


def _dedup_tokens(text: str) -> set:
    clean = _strip_diacritics(text)
    clean = re.sub(r"[أإآ]", "ا", clean).replace("ة", "ه").replace("ى", "ي")
    tokens = set()
    for w in re.findall(r"[ء-ي]{3,}", clean):
        stem = re.sub(r"^[وبفلك](?=ال)", "", w)
        if stem.startswith("ال") and len(stem) > 4:
            stem = stem[2:]
        elif stem.startswith("لل") and len(stem) > 4:
            stem = stem[2:]
        elif stem.startswith("و") and len(stem) > 3:
            stem = stem[1:]
        if len(stem) < 3 or stem in DEDUP_STOPWORDS:
            continue
        tokens.add(stem)
    return tokens


def deduplicate_and_merge(items: list) -> list:
    merged = []
    cached_tokens = []
    for item in sorted(items, key=lambda x: x["createdAt"], reverse=True):
        title_toks = _dedup_tokens(item.get("title", ""))
        raw_summary = item.get("summary", "") or ""
        real_summary = "" if raw_summary.startswith("خبر مرصود") else raw_summary[:200]
        body_toks = _dedup_tokens(f"{item.get('title', '')} {real_summary}") if real_summary else set()
        duplicate = None
        for idx, existing in enumerate(merged):
            ex_title_toks, ex_body_toks = cached_tokens[idx]
            if title_toks and ex_title_toks:
                shared_t = len(title_toks & ex_title_toks)
                overlap_t = shared_t / max(1, min(len(title_toks), len(ex_title_toks)))
                if shared_t >= 3 and overlap_t >= 0.60:
                    duplicate = existing
                    break
            same_region = item.get("regionId") == existing.get("regionId")
            within_day = abs(item.get("createdAt", 0) - existing.get("createdAt", 0)) <= 86400
            if same_region and within_day and body_toks and ex_body_toks:
                shared_b = len(body_toks & ex_body_toks)
                overlap_b = shared_b / max(1, min(len(body_toks), len(ex_body_toks)))
                if (shared_b >= 5 and overlap_b >= 0.38) or (shared_b >= 4 and overlap_b >= 0.50):
                    duplicate = existing
                    break
        src = {"id": item.get("id"), "name": item.get("sourceName", ""), "url": item.get("url", "")}
        if duplicate:
            existing_urls = {s.get("url") for s in duplicate["sources"] if s.get("url")}
            existing_names = {s.get("name") for s in duplicate["sources"]}
            if (src["url"] and src["url"] not in existing_urls) or (src["name"] not in existing_names):
                duplicate["sources"].append(src)
            duplicate["sourcesCount"] = len({s["name"] for s in duplicate["sources"] if s.get("name")})
        else:
            item["sources"] = [src]
            item["sourcesCount"] = 1
            merged.append(item)
            cached_tokens.append((title_toks, body_toks))
    return merged


ALLOWED_AI_FORMATS = {
    "service_report",
    "human_report",
    "news_report",
    "aesthetic_reel",
    "aesthetic_photos",
}

EASTERN_ALEPPO_REGIONS = {
    "al_bab",
    "manbij",
    "deir_hafer",
    "jarabulus",
    "maskanah",
    "as_safira",
}

DEFAULT_GEMINI_MODELS = [
    "gemini-3.5-flash-lite",
    "gemini-2.5-flash",
    "gemini-3.6-flash",
    "gemini-3.8-flash",
]


def load_existing_ai_cache(news_path: str = "news.json") -> dict:
    cache = {}
    if not os.path.exists(news_path):
        return cache
    try:
        with open(news_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        raw_items = data.get("items", []) if isinstance(data, dict) else (data if isinstance(data, list) else [])
        for row in raw_items:
            if isinstance(row, dict) and row.get("id") and row.get("aiAnalyzed"):
                cache[row["id"]] = {
                    "aiSummary": row.get("aiSummary", ""),
                    "aiCaption": row.get("aiCaption", ""),
                    **({"aiUrgency": row["aiUrgency"], "urgency": row["aiUrgency"]} if row.get("aiUrgency") else {}),
                    "aiFormat": row.get("aiFormat", ""),
                    "aiAngle": row.get("aiAngle", ""),
                    "aiShots": row.get("aiShots", []),
                    "aiAnalyzed": True,
                    "aiModel": row.get("aiModel", ""),
                }
    except Exception as exc:
        print(f"[WARN] Could not load existing AI cache: {exc}")
    return cache


def _extract_json_array(text: str):
    if not text:
        return None
    cleaned = text.strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        parsed = json.loads(cleaned)
        if isinstance(parsed, list):
            return parsed
        if isinstance(parsed, dict) and isinstance(parsed.get("items"), list):
            return parsed["items"]
    except Exception:
        pass
    m = re.search(r"\[.*\]", cleaned, flags=re.S)
    if m:
        try:
            parsed = json.loads(m.group(0))
            if isinstance(parsed, list):
                return parsed
        except Exception:
            pass
    return None


def enrich_items_with_gemini(items: list, ai_cache: dict) -> tuple[list, str]:
    reused = 0
    for item in items:
        cached = ai_cache.get(item["id"])
        if cached:
            item.update(cached)
            reused += 1
    if reused:
        print(f"[AI] Reused cached Gemini analysis for {reused} items.")

    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        print("[AI] GEMINI_API_KEY not set — skipping Gemini analysis.")
        return items, ""

    max_batch = int(os.environ.get("GEMINI_MAX_ITEMS", "15"))
    unanalyzed = [x for x in items if not x.get("aiAnalyzed") or not x.get("aiCaption") or not x.get("aiUrgency")]
    if not unanalyzed:
        print("[AI] All items already have Gemini analysis.")
        return items, ""

    unanalyzed.sort(
        key=lambda x: (1 if x.get("regionId") in EASTERN_ALEPPO_REGIONS else 0, x.get("createdAt", 0)),
        reverse=True,
    )
    batch = unanalyzed[:max_batch]

    compact_input = [
        {
            "id": it["id"],
            "region": it.get("regionId", "aleppo"),
            "title": it.get("title", "")[:140],
            "summary": it.get("summary", "")[:260],
        }
        for it in batch
    ]

    prompt = (
        "أنت منتج ومخرج أخبار ومصوّر صحفي خبير تعمل في مدينة حلب وريفها الشرقي (الباب، منبج، دير حافر، جرابلس، مسكنة، السفيرة).\n"
        "حلّل قائمة الأخبار التالية وأعد مصفوفة JSON فقط (بدون أي شرح إضافي) تحتوي على كائن لكل خبر بالحقول التالية:\n"
        "- id: نفس معرف الخبر بالضبط\n"
        "- aiSummary: ملخص صحفي عربي دقيق ومختصر بسطرين (بحد أقصى 170 حرفاً) يبرز المعلومة الأهم أو البعد الإنساني\n"
        "- aiFormat: اختر قيمة واحدة فقط من القيم التالية: service_report (تقرير خدمي), human_report (تقرير إنساني), news_report (تقرير إخباري), aesthetic_reel (ريلز جمالي), aesthetic_photos (صور جمالية)\n"
        "- aiAngle: زاوية تصوير صحفية عملية ومحددة لهذا الخبر بالذات (بحد أقصى 170 حرفاً)\n"
        "- aiShots: مصفوفة من 3 لقطات تصوير ميدانية ملموسة ومناسبة لهذا الخبر بالذات\n\n"
        "- aiUrgency: urgent فقط لحدث جارٍ يمس سلامة الناس أو خدمة أساسية (قصف، انفجار، حريق، حادث خطير، سيول، انقطاع واسع)؛ important لشأن خدمي أو معيشي مهم؛ normal لغير ذلك، ومنه زيارات المسؤولين واجتماعاتهم وتصريحاتهم وجولاتهم\n"
        "- aiCaption: كابشن للنشر بأسلوب خبري: سطر عنوان ثم سطر أو سطرين، من معلومات الخبر فقط دون أي إضافة أو تخمين\n\n"
        "الأخبار:\n"
        + json.dumps(compact_input, ensure_ascii=False)
    )

    custom_model = os.environ.get("GEMINI_MODEL", "").strip()
    models_to_try = ([custom_model] if custom_model else []) + [
        m for m in DEFAULT_GEMINI_MODELS if m != custom_model
    ]

    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.2,
            "responseMimeType": "application/json",
        },
    }
    headers = {
        "Content-Type": "application/json",
        "x-goog-api-key": api_key,
    }

    used_model = ""
    ai_rows = None
    for model in models_to_try:
        endpoint = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        try:
            resp = requests.post(endpoint, headers=headers, json=payload, timeout=25)
            if resp.status_code == 200:
                data = resp.json()
                candidates = data.get("candidates") or []
                parts = (candidates[0].get("content", {}).get("parts") or []) if candidates else []
                raw_text = "".join(p.get("text", "") for p in parts if isinstance(p, dict))
                parsed = _extract_json_array(raw_text)
                if parsed:
                    ai_rows = parsed
                    used_model = model
                    print(f"[AI] Gemini ({model}) analyzed {len(parsed)} items successfully.")
                    break
                else:
                    print(f"[AI] Model {model} returned non-JSON output; trying next model.")
            else:
                print(f"[AI] Model {model} HTTP {resp.status_code}: {resp.text[:160]}")
        except Exception as exc:
            print(f"[AI] Model {model} request failed: {exc}")

    if not ai_rows:
        print("[AI] No Gemini model succeeded; falling back to rule-based analysis.")
        return items, ""

    by_id = {it["id"]: it for it in items}
    applied = 0
    for row in ai_rows:
        if not isinstance(row, dict):
            continue
        rid = str(row.get("id", "")).strip()
        target = by_id.get(rid)
        if not target:
            continue
        ai_summary = str(row.get("aiSummary", "")).strip()
        ai_format = str(row.get("aiFormat", "")).strip()
        ai_angle = str(row.get("aiAngle", "")).strip()
        raw_shots = row.get("aiShots")
        ai_shots = [str(s).strip() for s in raw_shots if str(s).strip()][:4] if isinstance(raw_shots, list) else []

        if ai_format not in ALLOWED_AI_FORMATS:
            ai_format = ""

        ai_urgency = str(row.get("aiUrgency", "")).strip()
        if ai_urgency in ("urgent", "important", "normal"):
            target["aiUrgency"] = target["urgency"] = ai_urgency
        target["aiCaption"] = str(row.get("aiCaption", "")).strip()[:400]

        if ai_summary or ai_angle or ai_format:
            target["aiSummary"] = ai_summary[:240]
            target["aiFormat"] = ai_format
            target["aiAngle"] = ai_angle[:240]
            target["aiShots"] = ai_shots
            target["aiAnalyzed"] = True
            target["aiModel"] = used_model
            applied += 1

    print(f"[AI] Applied Gemini enrichment to {applied} items.")
    return items, used_model


REGION_NAMES_AR = {
    "aleppo": "مدينة حلب",
    "al_bab": "الباب",
    "manbij": "منبج",
    "deir_hafer": "دير حافر",
    "jarabulus": "جرابلس",
    "maskanah": "مسكنة",
    "as_safira": "السفيرة",
}

AI_FORMAT_LABELS_AR = {
    "service_report": "🛠️ تقرير خدمي",
    "human_report": "❤️ تقرير إنساني",
    "news_report": "📰 تقرير إخباري",
    "aesthetic_reel": "🎬 ريلز جمالي",
    "aesthetic_photos": "📷 صور جمالية",
}


def load_notified_ids(news_path: str = "news.json") -> list:
    if not os.path.exists(news_path):
        return []
    try:
        with open(news_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict) and isinstance(data.get("notifiedIds"), list):
            return [str(x) for x in data["notifiedIds"]]
    except Exception:
        pass
    return []


def load_existing_urls(news_path: str = "news.json") -> set:
    urls = set()
    if not os.path.exists(news_path):
        return urls
    try:
        with open(news_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        raw_items = data.get("items", []) if isinstance(data, dict) else (data if isinstance(data, list) else [])
        for row in raw_items:
            if not isinstance(row, dict):
                continue
            u = str(row.get("url", "")).strip()
            if u.startswith("http"):
                urls.add(u)
            for s in row.get("sources", []) or []:
                su = str(s.get("url", "")).strip()
                if su.startswith("http"):
                    urls.add(su)
    except Exception:
        pass
    return urls


def _tg_escape(text: str) -> str:
    return (
        str(text or "")
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def send_telegram_alerts(items: list, prev_notified_ids: list, prev_urls: set | None = None) -> list:
    bot_token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    notified_set = set(prev_notified_ids)
    seen_urls = prev_urls or set()

    if not bot_token or not chat_id:
        print("[BOT] TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID not set — skipping alerts.")
        return list(prev_notified_ids)[-500:]

    is_first_run = len(notified_set) == 0
    max_alerts = 5 if is_first_run else int(os.environ.get("TELEGRAM_MAX_ALERTS", "30"))

    def _already_seen(it: dict) -> bool:
        if it.get("id") in notified_set:
            return True
        if any(s.get("id") in notified_set for s in it.get("sources", [])):
            return True
        if it.get("url") and it["url"] in seen_urls:
            notified_set.add(it["id"])
            return True
        if any(s.get("url") and s["url"] in seen_urls for s in it.get("sources", [])):
            notified_set.add(it["id"])
            return True
        return False

    # إرسال كل الأخبار الجديدة المرصودة لحلب والريف الشرقي بدون تصفية وبدون تكرار
    new_items = [
        it for it in items
        if it.get("id") and not _already_seen(it)
        and time.time() - it.get("createdAt", 0) <= 86400
    ]
    new_items.sort(key=lambda x: x.get("createdAt", 0), reverse=True)
    to_send = new_items[:max_alerts]

    endpoint = f"https://api.telegram.org/bot{bot_token}/sendMessage"
    sent_count = 0
    for idx, it in enumerate(to_send):
        reg_ar = REGION_NAMES_AR.get(it.get("regionId", "aleppo"), "حلب")
        fmt_ar = AI_FORMAT_LABELS_AR.get(it.get("aiFormat", ""), "")
        if it.get("urgency") == "urgent":
            badge = "🚨 <b>عاجل</b>"
        elif fmt_ar:
            badge = fmt_ar
        elif it.get("urgency") == "important":
            badge = "⚡ <b>مهم</b>"
        else:
            badge = "📡 <b>رصد حلب</b>"

        title_h = _tg_escape(it.get("title", ""))
        summary_txt = it.get("aiSummary") or it.get("summary") or ""
        summary_h = _tg_escape(summary_txt[:280])
        angle_h = _tg_escape(it.get("aiAngle", ""))
        source_h = _tg_escape(it.get("sourceName", ""))
        url = str(it.get("url", "")).strip()

        lines = [
            f"{badge} • 📍 <b>{_tg_escape(reg_ar)}</b>",
            "",
            f"<b>{title_h}</b>",
        ]
        if summary_h:
            lines.append(f"📝 {summary_h}")
        if angle_h:
            lines.append(f"🎥 <b>زاوية التصوير:</b> {angle_h}")
        lines.append(f"📣 المصدر: {source_h}")
        if url.startswith("http"):
            lines.append(f"🔗 <a href=\"{_tg_escape(url)}\">فتح المنشور الأصلي</a>")

        if it.get("aiCaption"):
            lines.append(f"✍️ <b>كابشن (اضغط للنسخ):</b>\n<code>{_tg_escape(it['aiCaption'])}</code>")

        sources = it.get("sources", [])
        if len(sources) > 1:
            rows = []
            for s in sources[:8]:
                name = _tg_escape(s.get("name", ""))
                link = str(s.get("url", ""))
                rows.append(f'• <a href="{_tg_escape(link)}">{name}</a>' if link.startswith("http") else f"• {name}")
            lines.append(f"<blockquote expandable><b>المصادر ({len(sources)}) — اضغط للعرض</b>\n\n\n" + "\n".join(rows) + "</blockquote>")

        msg_text = "\n".join(lines)
        try:
            resp = requests.post(
                endpoint,
                json={
                    "chat_id": chat_id,
                    "text": msg_text,
                    "parse_mode": "HTML",
                    "disable_web_page_preview": True,
                },
                timeout=15,
            )
            if resp.status_code == 200:
                sent_count += 1
                notified_set.add(it["id"])
                notified_set.update(s["id"] for s in it.get("sources", []))
            else:
                print(f"[BOT] Telegram API HTTP {resp.status_code}: {resp.text[:160]}")
        except Exception as exc:
            print(f"[BOT] Send failed: {exc}")

        if idx < len(to_send) - 1:
            time.sleep(0.35)

    # في التشغيل الأول فقط نعلّم الأخبار القديمة كمقروءة لمنع إغراق الهاتف دفعة واحدة
    if is_first_run:
        for it in items:
            if it.get("id"):
                notified_set.add(it["id"])

    print(f"[BOT] Sent {sent_count} Telegram alert(s) out of {len(new_items)} new item(s).")
    merged_ids = list(prev_notified_ids)
    existing_set = set(merged_ids)
    for nid in notified_set:
        if nid not in existing_set:
            merged_ids.append(nid)
    return merged_ids[-500:]


def main():
    if not os.path.exists("channels.json"):
        raise FileNotFoundError("channels.json not found")

    with open("channels.json", "r", encoding="utf-8") as f:
        raw_cfg = json.load(f)

    cfg = {"telegram_channels": raw_cfg} if isinstance(raw_cfg, list) else raw_cfg
    max_per_source = int(cfg.get("max_items_per_source", 10))
    max_total = int(cfg.get("max_total_items", 120))

    collected = []
    tg_channels = cfg.get("telegram_channels", [])
    if tg_channels:
        with ThreadPoolExecutor(max_workers=8) as pool:
            futures = [pool.submit(fetch_telegram_channel, ch, max_per_source) for ch in tg_channels]
            for fut in as_completed(futures):
                try:
                    collected.extend(fut.result())
                except Exception as exc:
                    print(f"[ERROR] Telegram worker: {exc}")

    collected.extend(fetch_direct_rss(cfg.get("rss_sites", [])))

    gn_cfg = cfg.get("google_news_rss", {})
    if gn_cfg.get("enabled", True):
        collected.extend(fetch_google_news_rss(gn_cfg.get("queries", []), limit=10))

    ai_cache = load_existing_ai_cache("news.json")
    prev_notified = load_notified_ids("news.json")
    prev_urls = load_existing_urls("news.json")
    final_items = deduplicate_and_merge(collected)[:max_total]
    final_items, used_model = enrich_items_with_gemini(final_items, ai_cache)
    updated_notified = send_telegram_alerts(final_items, prev_notified, prev_urls)
    ai_count = sum(1 for x in final_items if x.get("aiAnalyzed"))
    now_syria = datetime.now(SYRIA_TZ)
    payload = {
        "updatedAt": now_syria.isoformat(),
        "updatedAtLabel": now_syria.strftime("%Y-%m-%d %H:%M"),
        "count": len(final_items),
        "aiAnalyzedCount": ai_count,
        "aiModel": used_model,
        "notifiedIds": updated_notified,
        "items": final_items,
    }

    with open("news.json", "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    print(f"[OK] Saved {len(final_items)} Aleppo-only items to news.json at {payload['updatedAtLabel']}")


if __name__ == "__main__":
    main()
