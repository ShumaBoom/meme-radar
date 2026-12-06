import json
import math
import re
import time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

from curl_cffi import requests

ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data"
LATEST_FILE = DATA_DIR / "latest.json"
HISTORY_FILE = DATA_DIR / "tiktok_history.json"

BASE = "https://ads.us.tiktok.com/CreativeOne/Report"
HEADERS = {
    "Origin": "https://ads.tiktok.com",
    "Referer": "https://ads.tiktok.com/",
    "agw-js-conv": "str",
    "Accept": "application/json, text/plain, */*",
}
TIMEOUT = 25
PAUSE_SECONDS = 2.0

# Public Creative Center category IDs observed in its logged-out trend page.
CATEGORIES = [
    ("All categories", ""),
    ("Beauty & Care", "11002"),
    ("Fashion", "11003"),
    ("Food & Beverage", "11010"),
    ("Lifestyle & Leisure", "11013"),
    ("Technology & Finance", "11015"),
]
SORTS = [
    (1, "Views"),
    (2, "Engagement rate"),
    (3, "Six-second views"),
]
COMMON_TAGS = {
    "fyp", "foryou", "foryoupage", "viral", "trending", "tiktok",
    "tiktokviral", "explore", "explorepage", "trend", "video",
    "follow", "like", "funny", "comedy", "entertainment",
}


def iso_now():
    return datetime.now(timezone.utc).isoformat()


def normalize_key(key):
    return re.sub(r"[^a-z0-9]", "", str(key).lower())


def deep_get(obj, aliases, default=None):
    wanted = {normalize_key(x) for x in aliases}
    if isinstance(obj, dict):
        for key, value in obj.items():
            if normalize_key(key) in wanted and value not in (None, ""):
                return value
        for value in obj.values():
            found = deep_get(value, aliases, None)
            if found not in (None, ""):
                return found
    elif isinstance(obj, list):
        for value in obj:
            found = deep_get(value, aliases, None)
            if found not in (None, ""):
                return found
    return default


def number(value):
    if isinstance(value, dict):
        value = value.get("value", value.get("count", value.get("text", 0)))
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value or "").strip().replace(",", "")
    match = re.match(r"^([\d.]+)\s*([KMB])?$", text, re.I)
    if not match:
        return 0.0
    multiplier = {"K": 1_000, "M": 1_000_000, "B": 1_000_000_000}.get((match.group(2) or "").upper(), 1)
    return float(match.group(1)) * multiplier


def as_list(value):
    if value is None:
        return []
    if isinstance(value, list):
        return value
    if isinstance(value, dict):
        return list(value.values())
    return [value]


def clean_text(value):
    if isinstance(value, list):
        value = " ".join(str(x) for x in value)
    if isinstance(value, dict):
        value = value.get("name", value.get("title", value.get("text", "")))
    return re.sub(r"\s+", " ", str(value or "")).strip()


def parse_video(item, category, sort_name, week_end):
    info = deep_get(item, ["itemInfo"], {}) or {}
    author = deep_get(item, ["itemAuthorInfo"], {}) or {}
    metrics = deep_get(item, ["itemMetrics"], {}) or {}

    video_id = clean_text(deep_get(info, ["itemID", "videoID", "id"], deep_get(item, ["itemID", "videoID", "id"], "")))
    handle = clean_text(deep_get(author, ["handlerName", "username", "uniqueId", "authorUsername"], ""))
    if not video_id:
        return None

    title = clean_text(deep_get(info, ["title", "description", "desc", "caption", "text"], deep_get(item, ["title", "description", "caption"], "")))
    supplied_url = clean_text(deep_get(info, ["shareURL", "shareUrl", "videoPageUrl", "webVideoUrl"], deep_get(item, ["shareURL", "shareUrl", "videoPageUrl", "webVideoUrl"], "")))
    video_url = supplied_url if supplied_url.startswith("http") and "tiktok.com" in supplied_url else ""
    if not video_url and handle:
        video_url = f"https://www.tiktok.com/@{handle}/video/{video_id}"

    cover = deep_get(info, ["coverUrl", "coverURL", "cover", "coverImage", "thumbnailURL", "videoCoverUrl"], deep_get(item, ["coverUrl", "coverURL", "coverImage", "thumbnailURL"], ""))
    if isinstance(cover, dict):
        cover = deep_get(cover, ["url", "src", "uri"], "")
    if isinstance(cover, list):
        cover = cover[0] if cover else ""
    cover = clean_text(cover)

    view_count = number(deep_get(metrics, ["videoViews", "views", "weeklyViews", "playCount"], deep_get(item, ["videoViews", "views", "weeklyViews", "playCount"], 0)))
    organic_views = number(deep_get(metrics, ["organicVideoViews", "organicViews", "organicPlayCount"], deep_get(item, ["organicVideoViews", "organicViews"], 0)))
    likes = number(deep_get(metrics, ["likes", "likeCount", "diggCount"], 0))
    comments = number(deep_get(metrics, ["comments", "commentCount"], 0))
    shares = number(deep_get(metrics, ["shares", "shareCount", "repostCount"], 0))
    engagement_rate = number(deep_get(metrics, ["engagementRate", "engagement_rate"], 0))
    if 0 < engagement_rate <= 1:
        engagement_rate *= 100
    six_second_rate = number(deep_get(metrics, ["sixSecondViewRate", "sixSecondViewsRate", "sixSecondViewRate"], 0))
    if 0 < six_second_rate <= 1:
        six_second_rate *= 100

    followers = number(deep_get(author, ["followerCount", "followers", "fans", "follower"], 0))
    sound_id = clean_text(deep_get(info, ["musicId", "musicID", "audioId", "soundId"], deep_get(item, ["musicId", "musicID", "audioId"], "")))
    sound_name = clean_text(deep_get(info, ["musicTitle", "musicName", "audioTitle", "soundTitle"], deep_get(item, ["musicTitle", "musicName", "audioTitle"], "")))

    tags = set(t.lower() for t in re.findall(r"(?<!\w)#([A-Za-z0-9_]{2,40})", title))
    tag_value = deep_get(info, ["hashtags", "hashTags", "tagList"], deep_get(item, ["hashtags", "hashTags"], []))
    for raw in as_list(tag_value):
        if isinstance(raw, dict):
            raw = deep_get(raw, ["name", "hashtagName", "title"], "")
        raw = clean_text(raw).lstrip("#").lower()
        if re.fullmatch(r"[a-z0-9_]{2,40}", raw):
            tags.add(raw)

    is_ad = deep_get(item, ["isAd", "is_ad", "sponsored"], deep_get(info, ["isAd", "is_ad", "sponsored"], False))
    if isinstance(is_ad, str):
        is_ad = is_ad.lower() in {"true", "1", "yes"}

    return {
        "id": video_id,
        "title": title or "TikTok video (caption unavailable)",
        "url": video_url,
        "cover": cover if cover.startswith("http") else "",
        "creator": handle or clean_text(deep_get(author, ["nickname", "displayName"], "Creator")),
        "views": int(view_count),
        "organic_views": int(organic_views),
        "likes": int(likes),
        "comments": int(comments),
        "shares": int(shares),
        "engagement_rate": round(engagement_rate, 2),
        "six_second_rate": round(six_second_rate, 2),
        "followers": int(followers),
        "reach_ratio": round(view_count / max(1, followers), 2) if followers else None,
        "sound_id": sound_id,
        "sound_name": sound_name or ("Original audio" if sound_id else ""),
        "hashtags": sorted(tags),
        "category": category,
        "sorts": [sort_name],
        "week_ending": week_end,
        "is_ad": bool(is_ad),
    }


def get_response(session, path, params=None):
    response = session.get(f"{BASE}/{path}", headers=HEADERS, params=params, timeout=TIMEOUT)
    response.raise_for_status()
    payload = response.json()
    if isinstance(payload, dict) and payload.get("code") not in (None, 0, 200):
        raise RuntimeError(str(payload.get("msg") or payload.get("message") or payload.get("code")))
    return payload


def read_week_end(payload):
    value = deep_get(payload, ["lastWeeklyEndTimestamp", "lastWeekEndTimestamp", "weekEndTimestamp"])
    if value is None:
        raise RuntimeError("TikTok overview did not include a weekly data timestamp")
    return str(value)


def load_history():
    try:
        data = json.loads(HISTORY_FILE.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("weeks"), dict):
            return data
    except Exception:
        pass
    return {"weeks": {}}


def trend_clusters(videos):
    audio_groups = defaultdict(list)
    hashtag_groups = defaultdict(list)
    for video in videos:
        if video["sound_id"]:
            audio_groups[video["sound_id"]].append(video)
        for tag in video["hashtags"]:
            if tag not in COMMON_TAGS:
                hashtag_groups[tag].append(video)

    clusters = []
    for sound_id, group in audio_groups.items():
        creators = {v["creator"] for v in group if v["creator"]}
        if len(group) >= 2 and len(creators) >= 2:
            clusters.append({
                "kind": "Sound",
                "name": group[0]["sound_name"] or "TikTok sound",
                "key": sound_id,
                "posts": len(group),
                "creators": len(creators),
                "videos": group[:5],
            })
    for tag, group in hashtag_groups.items():
        creators = {v["creator"] for v in group if v["creator"]}
        if len(group) >= 3 and len(creators) >= 2:
            clusters.append({
                "kind": "Hashtag",
                "name": "#" + tag,
                "key": tag,
                "posts": len(group),
                "creators": len(creators),
                "videos": group[:5],
            })

    for cluster in clusters:
        repetition = min(45, cluster["posts"] * 9)
        creator_spread = min(30, cluster["creators"] * 7)
        reach = sum(v["reach_ratio"] or 0 for v in cluster["videos"]) / max(1, len(cluster["videos"]))
        reach_score = min(25, round(8 * math.log2(1 + reach)))
        cluster["signal_score"] = min(100, repetition + creator_spread + reach_score)
        cluster["explanation"] = (
            f"Found in {cluster['posts']} sampled organic-trend videos from "
            f"{cluster['creators']} creators. This is a repetition signal, not a prediction."
        )
    return sorted(clusters, key=lambda x: (x["signal_score"], x["posts"], x["creators"]), reverse=True)


def main():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    session = requests.Session(impersonate="chrome124")
    session.headers.update(HEADERS)

    overview = get_response(session, "GetTopContentsOverview")
    week_end = read_week_end(overview)

    by_id = {}
    request_results = []
    for category, category_id in CATEGORIES:
        for sort_id, sort_name in SORTS:
            params = {
                "countryCode": "US",
                "contentLabelIDs": category_id,
                "orderByMetric": sort_id,
                "organicOnly": "true",
                "periodDimension": 3,
                "periodEndTimestamp": week_end,
                "page": 1,
                "limit": 20,
            }
            try:
                payload = get_response(session, "CreativeCenterGetTopContentsList", params=params)
                entity_infos = deep_get(payload, ["entityInfos"], [])
                items = as_list(entity_infos)
                added = 0
                for item in items:
                    parsed = parse_video(item, category, sort_name, week_end)
                    if not parsed or parsed["is_ad"]:
                        continue
                    key = parsed["id"]
                    if key in by_id:
                        existing = by_id[key]
                        existing["categories"] = sorted(set(existing.get("categories", [existing["category"]])) | {category})
                        existing["sorts"] = sorted(set(existing["sorts"]) | {sort_name})
                        for field in ["views", "organic_views", "likes", "comments", "shares", "engagement_rate", "six_second_rate", "followers"]:
                            existing[field] = max(existing.get(field, 0), parsed.get(field, 0))
                        if not existing.get("cover") and parsed.get("cover"):
                            existing["cover"] = parsed["cover"]
                        if not existing.get("sound_id") and parsed.get("sound_id"):
                            existing["sound_id"] = parsed["sound_id"]
                            existing["sound_name"] = parsed.get("sound_name", "")
                        existing["hashtags"] = sorted(set(existing["hashtags"]) | set(parsed["hashtags"]))
                    else:
                        parsed["categories"] = [category]
                        by_id[key] = parsed
                    added += 1
                request_results.append({"category": category, "sort": sort_name, "ok": True, "items": added})
            except Exception as exc:
                request_results.append({"category": category, "sort": sort_name, "ok": False, "error": str(exc)[:180]})
            time.sleep(PAUSE_SECONDS)

    videos = list(by_id.values())
    videos.sort(key=lambda v: (v["engagement_rate"], v["reach_ratio"] or 0, v["views"]), reverse=True)
    clusters = trend_clusters(videos)

    # Compare snapshots only when TikTok advances to a new weekly data window.
    history = load_history()
    prior_week = history["weeks"].get(week_end)
    if prior_week is None:
        history["weeks"][week_end] = {
            "captured_at": iso_now(),
            "video_ids": [v["id"] for v in videos],
            "clusters": [{"kind": c["kind"], "key": c["key"], "posts": c["posts"], "creators": c["creators"]} for c in clusters],
        }
    history["weeks"] = dict(list(history["weeks"].items())[-12:])
    HISTORY_FILE.write_text(json.dumps(history, ensure_ascii=False, indent=2), encoding="utf-8")

    ok_count = sum(1 for r in request_results if r["ok"])
    latest = {
        "schema_version": 3,
        "updated_at": iso_now(),
        "platform": "TikTok",
        "country": "US",
        "data_window": week_end,
        "source": {
            "name": "TikTok Creative Center — public organic trending videos",
            "url": "https://ads.tiktok.com/creative/creativeCenter/trends",
            "status": "ok" if ok_count == len(request_results) else ("partial" if ok_count else "unavailable"),
            "requests_ok": ok_count,
            "requests_total": len(request_results),
            "request_results": request_results,
            "note": "Logged-out public Creative Center sample. Coverage is limited; it is not the full TikTok feed.",
        },
        "videos": videos[:80],
        "clusters": clusters[:30],
        "record_count": len(videos),
        "history_weeks": len(history["weeks"]),
        "instagram": {
            "status": "not_connected",
            "note": "No reliable global public Reels trend feed is available to this no-login, no-key collector. Not represented as monitored.",
        },
        "youtube": {
            "status": "not_in_scope",
            "note": "Omitted by design: short-form meme discovery is the priority.",
        },
        "disclaimer": "TikTok Creative Center's logged-out organic trend sample, US only. These are ranked public videos and repeated sound/hashtag signals, not a complete For You feed or a guarantee of meme virality. Creative Center categories are not meme labels.",
    }
    LATEST_FILE.write_text(json.dumps(latest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({
        "videos": len(videos),
        "clusters": len(clusters),
        "week_end": week_end,
        "requests_ok": ok_count,
        "requests_total": len(request_results),
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
