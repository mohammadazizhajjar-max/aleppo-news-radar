#!/usr/bin/env python3
"""
fetch_telegram.py
يجلب الأخبار تلقائياً من قنوات تيليغرام العامة وGoogle News RSS
مع فلترة جغرافية صارمة لإبقاء أخبار مدينة حلب وريفها فقط (وخصوصاً ريف حلب الشرقي)
وحذف أخبار المحافظات الأخرى تماماً.
"""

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
        "منبج", "مدينة منبج", "ريف منبج", "سد تشرين", "تشرين", "الخفسة",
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

URGENT_WORDS = ["عاجل", "الآن", "انفجار", "حريق", "إغلاق", "تحذير", "طوارئ", "حادث", "انقطاع مفاجئ"]
IMPORTANT_WORDS = ["افتتاح", "مشروع", "قرار", "جولة", "اجتماع", "دعوة", "بيان", "تأهيل", "تخفيض", "توزيع"]

CATEGORY_KEYWORDS = {
    "emergency": ["عاجل", "إغلاق", "تحذير", "حادث", "حريق", "طوارئ", "ضباب", "سيول", "إخلاء"],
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


def find_aleppo_region(text: str):
    """يعيد معرّف المنطقة إذا ذكر النص حلب أو ريفها، وإلا يعيد None."""
    # نبدأ بريف حلب الشرقي أولاً لدقة التوزيع الجغرافي
    for rid in ["al_bab", "manbij", "deir_hafer", "jarabulus", "maskanah", "as_safira", "aleppo"]:
        for word in REGION_KEYWORDS[rid]:
            if word in text:
                return rid
    return None


def mentions_other_gov_only(text: str) -> bool:
    """True إذا ذكر النص محافظة أخرى دون أي ذكر لحلب أو ريفها."""
    has_other = any(g in text for g in OTHER_GOVERNORATES)
    has_aleppo = find_aleppo_region(text) is not None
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
    for cat, words in CATEGORY_KEYWORDS.items():
        if any(w in text for w in words):
            return cat
    return "services"


def detect_urgency(text: str) -> str:
    if any(w in text for w in URGENT_WORDS):
        return "urgent"
    if any(w in text for w in IMPORTANT_WORDS):
        return "important"
    return "normal"


def normalize_text(text: str) -> str:
    text = re.sub(r"https?://\S+", "", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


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
    try:
        resp = requests.get(url, headers=headers, timeout=15)
        if resp.status_code != 200:
            print(f"[WARN] Telegram @{handle}: HTTP {resp.status_code}")
            return []
        soup = BeautifulSoup(resp.text, "html.parser")
        # نوسّع الفحص لآخر 20 منشور من كل قناة حتى نلتقط أخبار حلب حتى لو كان فيها أخبار عامة
        wraps = soup.select(".tgme_widget_message_wrap")[-20:]
        for wrap in wraps:
            text_el = wrap.select_one(".tgme_widget_message_text")
            if not text_el:
                continue
            raw = normalize_text(text_el.get_text(" ", strip=True))
            if len(raw) < 25:
                continue

            region_id = filter_and_detect_region(raw, channel_region)
            if not region_id:
                continue

            ts = int(time.time())
            time_el = wrap.select_one("time[datetime]")
            if time_el and time_el.get("datetime"):
                try:
                    dt = datetime.fromisoformat(time_el["datetime"].replace("Z", "+00:00"))
                    ts = int(dt.timestamp())
                except Exception:
                    pass

            parts = [p.strip() for p in re.split(r"[\n\.!؟]", raw) if p.strip()]
            title = (parts[0] if parts else raw)[:130]
            summary = raw[:260]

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


def fetch_google_news_rss(queries: list, limit: int = 8) -> list:
    results = []
    headers = {"User-Agent": "Mozilla/5.0"}
    for q in queries:
        encoded = urllib.parse.quote(q)
        url = f"https://news.google.com/rss/search?q={encoded}&hl=ar&gl=SY&ceid=SY:ar"
        try:
            resp = requests.get(url, headers=headers, timeout=15)
            if resp.status_code != 200:
                continue
            root = ET.fromstring(resp.content)
            for item in root.findall("./channel/item")[:limit]:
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
                ts = int(time.time())
                if pub_date:
                    try:
                        ts = int(parsedate_to_datetime(pub_date).timestamp())
                    except Exception:
                        pass

                item_link = (item.findtext("link") or "").strip()

                results.append({
                    "id": make_id("gn", clean_title),
                    "title": clean_title[:140],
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
        except Exception as exc:
            print(f"[ERROR] Google News ({q}): {exc}")
    return results


def deduplicate_and_merge(items: list) -> list:
    merged = []
    for item in sorted(items, key=lambda x: x["createdAt"], reverse=True):
        key_words = set(re.findall(r"[\u0600-\u06FF]{4,}", item["title"]))
        duplicate = None
        for existing in merged:
            existing_words = set(re.findall(r"[\u0600-\u06FF]{4,}", existing["title"]))
            if not key_words or not existing_words:
                continue
            overlap = len(key_words & existing_words) / max(1, min(len(key_words), len(existing_words)))
            if overlap >= 0.65:
                duplicate = existing
                break
        if duplicate:
            duplicate["sourcesCount"] += 1
        else:
            merged.append(item)
    return merged


def main():
    if not os.path.exists("channels.json"):
        raise FileNotFoundError("channels.json not found")

    with open("channels.json", "r", encoding="utf-8") as f:
        cfg = json.load(f)

    max_per_source = int(cfg.get("max_items_per_source", 10))
    max_total = int(cfg.get("max_total_items", 120))

    collected = []
    for ch in cfg.get("telegram_channels", []):
        collected.extend(fetch_telegram_channel(ch, limit=max_per_source))

    gn_cfg = cfg.get("google_news_rss", {})
    if gn_cfg.get("enabled", True):
        collected.extend(fetch_google_news_rss(gn_cfg.get("queries", []), limit=10))

    final_items = deduplicate_and_merge(collected)[:max_total]
    now_syria = datetime.now(SYRIA_TZ)
    payload = {
        "updatedAt": now_syria.isoformat(),
        "updatedAtLabel": now_syria.strftime("%Y-%m-%d %H:%M"),
        "count": len(final_items),
        "items": final_items,
    }

    with open("news.json", "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    print(f"[OK] Saved {len(final_items)} Aleppo-only items to news.json at {payload['updatedAtLabel']}")


if __name__ == "__main__":
    main()
