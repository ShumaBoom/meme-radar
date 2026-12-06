import html
import json
import re
import time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

from curl_cffi import requests

ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data"
LATEST_FILE = DATA_DIR / "latest.json"
HISTORY_FILE = DATA_DIR / "shortform_history.json"
TIMEOUT = 25
MAX_SNAPSHOTS = 120

TIKTOK_TOPICS = [
    "meme", "memes", "brainrot", "shitpost", "reaction meme",
    "italian brainrot", "six seven meme", "tung tung tung sahur",
    "viral meme format",
]
STOP_TAGS = {
    "fyp", "foryou", "foryoupage", "viral", "trending", "trend",
    "tiktok", "reels", "instagram", "explore", "explorepage",
    "follow", "like", "funny", "comedy", "video", "memes", "meme",
}
AD_TAGS = {"ad", "sponsored", "paid", "partner", "partnership", "affiliate", "brandpartner"}
AD_TEXT = re.compile(
    r"(?i)(paid partnership|sponsored (?:by|post)|partnered with|"
    r"\buse (?:my )?(?:code|link)\b|promo(?:tion)? code|discount code|"
    r"affiliate link|brand ambassador|#ad\b|#sponsored\b|#paidpartnership\b)"
)


def now_iso():
    return datetime.now(timezone.utc).isoformat()


def make_session():
    session = requests.Session(impersonate="chrome124")
    session.headers.update({
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
        "Cache-Control": "no-cache",
        "Pragma": "no-cache",
    })
    return session


def clean_text(value):
    value = html.unescape(str(value or ""))
    value = re.sub(r"<[^>]+>", " ", value)
    return re.sub(r"\s+", " ", value).strip()


def safe_url(value):
    value = clean_text(value)
    return value if value.startswith(("https://", "http://")) else ""


def json_from_html(page):
    results = []
    patterns = [
        r'<script[^>]+id=["\']__UNIVERSAL_DATA_FOR_REHYDRATION__["\'][^>]*>(.*?)</script>',
        r'<script[^>]+id=["\']SIGI_STATE["\'][^>]*>(.*?)</script>',
        r'<script[^>]+type=["\']application/json["\'][^>]*>(.*?)</script>',
        r'window\.__INITIAL_STATE__\s*=\s*(\{.*?\})\s*;?\s*</script>',
    ]
    for pattern in patterns:
        for match in re.finditer(pattern, page, re.I | re.S):
            raw = match.group(1).strip()
            try:
                results.append(json.loads(raw))
            except Exception:
                continue
    return results


def walk_dicts(value):
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from walk_dicts(child)
    elif isinstance(value, list):
        for child in value:
            yield from walk_dicts(child)


def deep_value(obj, keys, default=None):
    wanted = {re.sub(r"[^a-z0-9]", "", k.lower()) for k in keys}
    for node in walk_dicts(obj):
        for key, value in node.items():
            normalized = re.sub(r"[^a-z0-9]", "", str(key).lower())
            if normalized in wanted and value not in (None, ""):
                return value
    return default


def media_url(obj, keys):
    value = deep_value(obj, keys, "")
    if isinstance(value, dict):
        value = deep_value(value, ["url", "src", "uri"], "")
    if isinstance(value, list):
        value = value[0] if value else ""
        if isinstance(value, dict):
            value = deep_value(value, ["url", "src", "uri"], "")
    return safe_url(value)


def extract_hashtags(caption, extra=None):
    tags = set(x.lower() for x in re.findall(r"(?<!\w)#([A-Za-z0-9_]{2,50})", caption or ""))
    for item in (extra or []):
        if isinstance(item, dict):
            item = item.get("hashtagName", item.get("name", item.get("title", "")))
        tag = clean_text(item).lstrip("#").lower()
        if re.fullmatch(r"[a-z0-9_]{2,50}", tag):
            tags.add(tag)
    return sorted(tags)


def is_promotional(caption, tags, flags=False):
    if flags:
        return True
    tag_set = set(tags)
    if tag_set & AD_TAGS or any(any(x in tag for x in ("partner", "sponsor", "affiliate", "paid")) for tag in tag_set):
        return True
    if AD_TEXT.search(caption or ""):
        return True
    return False


def tiktok_post(item, topic):
    video_id = str(item.get("id") or item.get("itemId") or "")
    author = item.get("author") or {}
    if isinstance(author, str):
        handle = author
    else:
        handle = author.get("uniqueId") or author.get("username") or author.get("nickname") or ""
    if not video_id:
        return None
    caption = clean_text(item.get("desc") or item.get("title") or "")
    text_extra = item.get("textExtra") or []
    tag_names = []
    for obj in text_extra:
        if isinstance(obj, dict) and obj.get("hashtagName"):
            tag_names.append(obj.get("hashtagName"))
    tags = extract_hashtags(caption, tag_names)
    stats = item.get("stats") or item.get("statistics") or {}
    music = item.get("music") or {}
    if not isinstance(music, dict):
        music = {}
    video = item.get("video") or {}
    is_ad = bool(item.get("isAd") or item.get("is_ads") or item.get("adLabel"))
    if is_promotional(caption, tags, is_ad):
        return None
    views = int(stats.get("playCount") or stats.get("viewCount") or 0)
    likes = int(stats.get("diggCount") or stats.get("likeCount") or 0)
    comments = int(stats.get("commentCount") or stats.get("comments") or 0)
    shares = int(stats.get("shareCount") or stats.get("shares") or 0)
    followers = int((item.get("authorStats") or {}).get("followerCount") or 0)
    sound_id = str(music.get("id") or music.get("musicId") or "")
    sound_name = clean_text(music.get("title") or music.get("musicName") or "")
    cover = video.get("cover") or video.get("originCover") or video.get("dynamicCover") or ""
    return {
        "id": "tt:" + video_id, "platform": "TikTok", "topic": topic,
        "caption": caption or "Caption unavailable",
        "url": f"https://www.tiktok.com/@{handle}/video/{video_id}" if handle else f"https://www.tiktok.com/video/{video_id}",
        "cover": safe_url(cover), "creator": handle or "Creator",
        "views": views, "likes": likes, "comments": comments, "shares": shares,
        "followers": followers, "reach_ratio": round(views / max(1, followers), 2) if followers else None,
        "sound_id": sound_id, "sound_name": sound_name,
        "hashtags": tags, "created_at": item.get("createTime") or "",
    }


def instagram_post(item):
    shortcode = item.get("shortcode") or item.get("code") or ""
    if not shortcode:
        return None
    caption = ""
    edges = item.get("edge_media_to_caption", {}).get("edges", [])
    if edges:
        caption = edges[0].get("node", {}).get("text", "")
    caption_obj = item.get("caption")
    if isinstance(caption_obj, dict):
        caption = caption_obj.get("text") or caption
    elif isinstance(caption_obj, str):
        caption = caption_obj
    caption = clean_text(caption)
    owner = item.get("owner") or item.get("user") or {}
    creator = owner.get("username") or owner.get("full_name") or "Creator"
    likes = (item.get("edge_media_preview_like") or {}).get("count") or item.get("like_count") or item.get("likes") or 0
    comments = (item.get("edge_media_to_comment") or {}).get("count") or item.get("comment_count") or 0
    views = item.get("video_view_count") or item.get("play_count") or item.get("view_count") or 0
    audio = item.get("clips_music_attribution_info") or item.get("music_metadata") or {}
    if not isinstance(audio, dict):
        audio = {}
    sound_id = str(audio.get("audio_id") or audio.get("music_id") or "")
    sound_name = clean_text(audio.get("song_name") or audio.get("original_sound_name") or audio.get("artist_name") or "")
    tags = extract_hashtags(caption)
    if is_promotional(caption, tags, item.get("is_paid_partnership") is True):
        return None
    cover = item.get("display_url") or item.get("thumbnail_src") or ""
    return {
        "id": "ig:" + shortcode, "platform": "Instagram Reels", "topic": "Public Reels feed",
        "caption": caption or "Caption unavailable",
        "url": f"https://www.instagram.com/reel/{shortcode}/",
        "cover": safe_url(cover), "creator": creator,
        "views": int(views or 0), "likes": int(likes or 0), "comments": int(comments or 0),
        "shares": 0, "followers": 0, "reach_ratio": None,
        "sound_id": sound_id, "sound_name": sound_name,
        "hashtags": tags, "created_at": item.get("taken_at_timestamp") or item.get("taken_at") or "",
    }


def fetch_tiktok(session, topic):
    url = "https://www.tiktok.com/discover/" + quote(topic.replace(" ", "-"), safe="-")
    response = session.get(url, timeout=TIMEOUT, allow_redirects=True)
    if response.status_code != 200:
        raise RuntimeError(f"HTTP {response.status_code}")
    page = response.text
    if len(page) < 5000 or "captcha" in page[:50000].lower() or "verify to continue" in page[:50000].lower():
        raise RuntimeError("TikTok returned a verification or empty page")
    roots = json_from_html(page)
    candidates = {}
    for root in roots:
        for node in walk_dicts(root):
            if node.get("id") and isinstance(node.get("stats"), dict) and isinstance(node.get("video"), dict):
                parsed = tiktok_post(node, topic)
                if parsed:
                    candidates[parsed["id"]] = parsed
    if not candidates:
        raise RuntimeError("Page loaded, but no public video records could be parsed")
    return list(candidates.values()), len(page)


def fetch_instagram(session):
    response = session.get("https://www.instagram.com/reels/", timeout=TIMEOUT, allow_redirects=True,
                           headers={"Referer": "https://www.instagram.com/"})
    if response.status_code != 200:
        raise RuntimeError(f"HTTP {response.status_code}")
    page = response.text
    roots = json_from_html(page)
    candidates = {}
    for root in roots:
        for node in walk_dicts(root):
            if node.get("shortcode") and (
                "display_url" in node or "video_view_count" in node or "edge_media_to_caption" in node
            ):
                parsed = instagram_post(node)
                if parsed:
                    candidates[parsed["id"]] = parsed
    if not candidates:
        lower = page[:500000].lower()
        if "login" in lower or "accounts/login" in lower or "log in" in lower:
            raise RuntimeError("Instagram returned its logged-out login wall, not the Reels feed")
        raise RuntimeError("Reels page loaded, but no public Reel records could be parsed")
    return list(candidates.values()), len(page)


def load_history():
    try:
        data = json.loads(HISTORY_FILE.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("snapshots"), list):
            return data
    except Exception:
        pass
    return {"snapshots": []}


def apply_view_velocity(posts, history, scanned_at):
    previous = history.get("snapshots", [])[-1] if history.get("snapshots") else None
    previous_map = previous.get("videos", {}) if previous else {}
    current_map = {}
    now = datetime.fromisoformat(scanned_at)
    for post in posts:
        old = previous_map.get(post["id"])
        rate = None
        if old:
            try:
                then = datetime.fromisoformat(old["at"])
                hours = max(0.25, (now - then).total_seconds() / 3600)
                delta = max(0, post["views"] - int(old.get("views", 0)))
                rate = round(delta / hours)
            except Exception:
                rate = None
        post["views_per_hour"] = rate
        current_map[post["id"]] = {"views": post["views"], "at": scanned_at}
    history.setdefault("snapshots", []).append({"at": scanned_at, "videos": current_map})
    history["snapshots"] = history["snapshots"][-MAX_SNAPSHOTS:]
    return history


def build_clusters(posts):
    audio = defaultdict(list)
    tags = defaultdict(list)
    for post in posts:
        if post.get("sound_id"):
            audio[post["platform"] + ":" + post["sound_id"]].append(post)
        for tag in post.get("hashtags", []):
            if tag not in STOP_TAGS and tag not in AD_TAGS and not any(x in tag for x in ("partner", "sponsor", "affiliate")):
                tags[post["platform"] + ":" + tag].append(post)

    clusters = []
    for key, group in audio.items():
        creators = {p["creator"] for p in group if p["creator"]}
        if len(group) >= 2 and len(creators) >= 2:
            clusters.append({"kind": "Sound", "name": group[0]["sound_name"] or "Repeated sound",
                             "platform": group[0]["platform"], "key": key, "posts": len(group),
                             "creators": len(creators), "videos": group[:4]})
    for key, group in tags.items():
        creators = {p["creator"] for p in group if p["creator"]}
        if len(group) >= 3 and len(creators) >= 2:
            tag = key.split(":", 1)[1]
            clusters.append({"kind": "Hashtag", "name": "#" + tag, "platform": group[0]["platform"],
                             "key": key, "posts": len(group), "creators": len(creators), "videos": group[:4]})

    for cluster in clusters:
        velocity = [p["views_per_hour"] for p in cluster["videos"] if p.get("views_per_hour") is not None]
        spread_score = min(30, cluster["creators"] * 6)
        repeat_score = min(40, cluster["posts"] * 8)
        velocity_score = min(30, round(6 * sum(velocity) ** 0.25)) if velocity and sum(velocity) > 0 else 0
        cluster["signal_score"] = min(100, spread_score + repeat_score + velocity_score)
        cluster["explanation"] = (
            f"Repeated across {cluster['posts']} posts by {cluster['creators']} creators. "
            "The score combines repetition, creator spread, and observed view growth when available."
        )
    return sorted(clusters, key=lambda c: (c["signal_score"], c["posts"], c["creators"]), reverse=True)


def main():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    session = make_session()
    posts_by_id = {}
    sources = []

    tiktok_ok = 0
    tiktok_pages = []
    for topic in TIKTOK_TOPICS:
        try:
            posts, page_bytes = fetch_tiktok(session, topic)
            for post in posts:
                posts_by_id[post["id"]] = post
            tiktok_ok += 1
            tiktok_pages.append({"topic": topic, "ok": True, "posts": len(posts), "page_bytes": page_bytes})
        except Exception as exc:
            tiktok_pages.append({"topic": topic, "ok": False, "error": str(exc)[:160]})
        time.sleep(1.0)
    tiktok_posts = [p for p in posts_by_id.values() if p["platform"] == "TikTok"]
    sources.append({
        "name": "TikTok public topic pages",
        "status": "ok" if tiktok_ok == len(TIKTOK_TOPICS) else ("partial" if tiktok_ok else "unavailable"),
        "items": len(tiktok_posts), "pages_ok": tiktok_ok, "pages_total": len(TIKTOK_TOPICS),
        "details": tiktok_pages,
        "note": "Public topic-page samples seeded by meme-related phrases; not TikTok's logged-in search or full For You feed.",
    })

    try:
        ig_posts, page_bytes = fetch_instagram(session)
        for post in ig_posts:
            posts_by_id[post["id"]] = post
        sources.append({
            "name": "Instagram public Reels feed",
            "status": "ok", "items": len(ig_posts), "page_bytes": page_bytes,
            "note": "Public logged-out Reels page parsed successfully.",
        })
    except Exception as exc:
        sources.append({
            "name": "Instagram public Reels feed",
            "status": "unavailable", "items": 0, "error": str(exc)[:220],
            "note": "Anonymous public Reels page could not be read by this scheduled scanner.",
        })

    posts = list(posts_by_id.values())
    scanned_at = now_iso()
    history = apply_view_velocity(posts, load_history(), scanned_at)
    for post in posts:
        engagement = post["likes"] + post["comments"] + post["shares"]
        post["engagement_rate"] = round(100 * engagement / max(1, post["views"]), 2) if post["views"] else None
    posts.sort(key=lambda p: (
        p.get("views_per_hour") or 0,
        p.get("engagement_rate") or 0,
        p["views"],
    ), reverse=True)
    clusters = build_clusters(posts)

    source_status = {s["name"]: s["status"] for s in sources}
    latest = {
        "schema_version": 4,
        "updated_at": scanned_at,
        "sources": sources,
        "videos": posts[:100],
        "clusters": clusters[:40],
        "record_count": len(posts),
        "history_snapshots": len(history["snapshots"]),
        "platform_status": source_status,
        "disclaimer": (
            "Only public short-form posts successfully read by the scheduled scanner are shown. "
            "Topic-page results are samples, not a full personalized feed. Repeated sounds and hashtags "
            "are clues; a popular clip is not automatically a meme. Paid/sponsored posts marked in captions "
            "are filtered, but disclosure detection is imperfect."
        ),
    }
    LATEST_FILE.write_text(json.dumps(latest, ensure_ascii=False, indent=2), encoding="utf-8")
    HISTORY_FILE.write_text(json.dumps(history, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(json.dumps({
        "tiktok_pages_ok": tiktok_ok,
        "tiktok_posts": len(tiktok_posts),
        "instagram_posts": source_status.get("Instagram public Reels feed"),
        "total_posts": len(posts),
        "clusters": len(clusters),
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
