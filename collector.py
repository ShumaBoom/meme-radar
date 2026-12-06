import html
import json
import math
import re
import time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
LATEST = DATA / "latest.json"
HISTORY = DATA / "history.json"
SESSION = requests.Session()
SESSION.headers.update({
    "User-Agent": "MemeRadar/2.0 (public trend research; contact: project repository)",
    "Accept": "application/json, application/rss+xml, application/xml, text/xml, */*",
})
TIMEOUT = 20
MAX_HISTORY = 120

MEME_SUBREDDITS = [
    "memes", "dankmemes", "MemeTemplatesOfficial", "wholesomememes",
    "ComedyCemetery", "shitposting", "okbuddyretard", "brainrot",
]
MEME_TAGS = {
    "meme", "memes", "dankmeme", "dankmemes", "shitpost", "shitposting",
    "brainrot", "memetemplate", "memetemplates", "reactionimage", "reactionmeme",
    "funny", "comedy", "parody",
}
PATTERNS = [
    ("Me when…", re.compile(r"\bme\s+when\b", re.I)),
    ("POV format", re.compile(r"\bpov\b", re.I)),
    ("Nobody / everyone format", re.compile(r"\bnobody\s*[:—-]|\beveryone\s*[:—-]", re.I)),
    ("Starter pack", re.compile(r"\bstarter\s*[- ]?pack\b", re.I)),
    ("Expectation vs reality", re.compile(r"\bexpectation\b.{0,30}\breality\b|\bvs\.?\s+reality\b", re.I)),
    ("Choose your fighter", re.compile(r"\bchoose\s+your\s+fighter\b", re.I)),
    ("Tell me without telling me", re.compile(r"\btell\s+me\b.{0,50}\bwithout\s+telling\s+me\b", re.I)),
    ("How it started / how it's going", re.compile(r"\bhow\s+it\s+started\b|\bhow\s+it's\s+going\b", re.I)),
]
MANUAL_SOURCES = [
    {"name": "TikTok Creative Center", "status": "manual", "url": "https://ads.tiktok.com/creative/creativeCenter/trends", "note": "Official trend discovery page. Its trend tables are not reliably exposed as an unauthenticated public feed to this scanner."},
    {"name": "YouTube Shorts", "status": "manual", "url": "https://www.youtube.com/shorts/", "note": "Shorts discovery is personalized; YouTube documents a Trends page in its product, but does not expose a global public Shorts trend feed here."},
    {"name": "Instagram Reels", "status": "manual", "url": "https://www.instagram.com/reels/", "note": "Public Reels discovery is not available as a reliable global unauthenticated trend feed."},
]


def now_iso():
    return datetime.now(timezone.utc).isoformat()


def get_json(url, params=None):
    response = SESSION.get(url, params=params, timeout=TIMEOUT)
    response.raise_for_status()
    return response.json()


def text_only(value):
    value = html.unescape(str(value or ""))
    value = re.sub(r"<br\s*/?>", " ", value, flags=re.I)
    value = re.sub(r"<[^>]+>", " ", value)
    return re.sub(r"\s+", " ", value).strip()


def safe_url(value):
    value = html.unescape(str(value or "")).replace("&amp;", "&")
    return value if value.startswith(("https://", "http://")) else ""


def add_post(posts, *, post_id, platform, community, text, url, created_at="", likes=0,
             replies=0, shares=0, media=None, media_type="", tags=None, extra=""):
    body = text_only(text)
    media = [safe_url(x) for x in (media or []) if safe_url(x)]
    if not body and not media:
        return
    if not post_id:
        post_id = url or f"{platform}:{len(posts)}"
    posts.append({
        "id": str(post_id), "platform": platform, "community": community,
        "text": body[:700], "url": safe_url(url), "created_at": str(created_at or ""),
        "likes": max(0, int(likes or 0)), "replies": max(0, int(replies or 0)),
        "shares": max(0, int(shares or 0)), "media": media[:4],
        "media_type": media_type, "tags": list(tags or [])[:12], "extra": extra[:120],
    })


def reddit_collect(posts):
    successes, errors = 0, []
    for sub in MEME_SUBREDDITS:
        try:
            data = get_json(f"https://www.reddit.com/r/{sub}/hot.json", {"raw_json": 1, "limit": 75, "t": "day"})
            children = data.get("data", {}).get("children", [])
            for child in children:
                p = child.get("data", {})
                if p.get("stickied"):
                    continue
                media = []
                preview = p.get("preview", {}).get("images", [])
                if preview:
                    media.append(preview[0].get("source", {}).get("url", ""))
                if p.get("thumbnail", "").startswith("http") and not media:
                    media.append(p.get("thumbnail"))
                gallery = p.get("media_metadata", {})
                for item in list(gallery.values())[:3]:
                    if item.get("s"):
                        media.append(item["s"].get("u", ""))
                video = p.get("media", {}).get("reddit_video", {})
                target = p.get("url_overridden_by_dest", "")
                if not media and re.search(r"\.(?:png|jpe?g|webp)(?:\?|$)", target, re.I):
                    media.append(target)
                media_type = "video" if video else ("image" if media else "link")
                post_url = "https://www.reddit.com" + p.get("permalink", "")
                add_post(posts, post_id="reddit:" + str(p.get("id", "")), platform="Reddit",
                         community="r/" + sub, text=(p.get("title", "") + " " + p.get("selftext", "")),
                         url=post_url, created_at=p.get("created_utc", ""), likes=p.get("score", 0),
                         replies=p.get("num_comments", 0), media=media, media_type=media_type,
                         tags=[p.get("link_flair_text") or ""])
            successes += 1
        except Exception as exc:
            errors.append(f"r/{sub}: {str(exc)[:100]}")
    if successes == 0:
        raise RuntimeError("No meme communities could be read. " + " | ".join(errors[:2]))
    return {"items": sum(1 for p in posts if p["platform"] == "Reddit"),
            "communities": successes, "partial_errors": errors[:3]}


def bluesky_collect(posts):
    queries = ["meme", "brainrot", '"meme template"', "shitpost"]
    errors = []
    seen = set()
    for query in queries:
        try:
            payload = get_json("https://public.api.bsky.app/xrpc/app.bsky.feed.searchPosts",
                               {"q": query, "limit": 50, "sort": "latest"})
            for item in payload.get("posts", []):
                p = item.get("post", item)
                uri = p.get("uri", "")
                if not uri or uri in seen:
                    continue
                seen.add(uri)
                record = p.get("record", {})
                embed = p.get("embed", {}) or {}
                media = []
                typ = ""
                for image in embed.get("images", []):
                    media.append(image.get("thumb", ""))
                    typ = "image"
                if embed.get("thumbnail"):
                    media.append(embed["thumbnail"])
                    typ = "video" if "video" in str(embed.get("$type", "")) else "image"
                author = p.get("author", {}).get("handle", "")
                post_key = uri.rsplit("/", 1)[-1]
                url = f"https://bsky.app/profile/{author}/post/{post_key}"
                add_post(posts, post_id="bsky:" + uri, platform="Bluesky", community="Public posts",
                         text=record.get("text", ""), url=url, created_at=record.get("createdAt", ""),
                         likes=p.get("likeCount", 0), replies=p.get("replyCount", 0),
                         shares=p.get("repostCount", 0), media=media, media_type=typ)
        except Exception as exc:
            errors.append(str(exc)[:120])
    if not seen:
        raise RuntimeError(errors[0] if errors else "No matching public posts returned")
    return {"items": sum(1 for p in posts if p["platform"] == "Bluesky"), "queries": len(queries), "partial_errors": errors[:2]}


def mastodon_collect(posts):
    total, errors = 0, []
    for host in ["mastodon.social", "mstdn.social"]:
        try:
            payload = get_json(f"https://{host}/api/v1/trends/statuses", {"limit": 40})
            for status in payload:
                tags = [t.get("name", "") for t in status.get("tags", [])]
                media_items = status.get("media_attachments", [])
                tagged_meme = any(t.lower().replace("_", "") in MEME_TAGS for t in tags)
                body = text_only(status.get("content", ""))
                meme_words = bool(re.search(r"\b(meme|memes|brainrot|shitpost|shitposting|reaction image)\b", body, re.I))
                if not (tagged_meme or (media_items and meme_words)):
                    continue
                media = [m.get("preview_url") or m.get("url", "") for m in media_items]
                add_post(posts, post_id="mastodon:" + str(status.get("id", "")), platform="Mastodon",
                         community=host, text=body, url=status.get("url", ""),
                         created_at=status.get("created_at", ""), likes=status.get("favourites_count", 0),
                         replies=status.get("replies_count", 0), shares=status.get("reblogs_count", 0),
                         media=media, media_type=(media_items[0].get("type", "") if media_items else ""), tags=tags)
            total += 1
        except Exception as exc:
            errors.append(f"{host}: {str(exc)[:100]}")
    if total == 0:
        raise RuntimeError("No Mastodon trend endpoint succeeded. " + " | ".join(errors[:1]))
    return {"items": sum(1 for p in posts if p["platform"] == "Mastodon"), "instances": total, "partial_errors": errors[:2]}


def detect_format(post):
    content = post.get("text", "")
    for label, pattern in PATTERNS:
        if pattern.search(content):
            return "format:" + label.lower().replace(" ", "_").replace("…", ""), label
    for tag in post.get("tags", []):
        tag = re.sub(r"[^a-z0-9]", "", str(tag).lower())
        if tag in MEME_TAGS and tag not in {"meme", "memes", "funny", "comedy", "parody"}:
            return "tag:" + tag, "#" + tag
    return "", ""


def load_history():
    try:
        data = json.loads(HISTORY.read_text(encoding="utf-8"))
        return data if isinstance(data.get("snapshots"), list) else {"snapshots": []}
    except Exception:
        return {"snapshots": []}


def build_results(posts, history, scanned_at):
    formats = defaultdict(list)
    for post in posts:
        key, label = detect_format(post)
        if key:
            post["format_label"] = label
            formats[key].append(post)

    previous_snapshots = history.get("snapshots", [])
    current = {}
    trends = []
    for key, group in formats.items():
        if len(group) < 2:
            continue
        platforms = sorted({p["platform"] for p in group})
        engagement = sum(p["likes"] + p["shares"] * 2 + p["replies"] for p in group)
        media_count = sum(bool(p["media"]) for p in group)
        activity = engagement + len(group) * 10 + media_count * 5
        current[key] = {"posts": len(group), "engagement": engagement, "activity": activity}
        popularity = round(min(100, 15 * math.log1p(len(group)) + 11 * math.log1p(engagement) + 8 * max(0, len(platforms)-1) + 4 * media_count))

        recent = [s for s in previous_snapshots[-5:] if s.get("at")]
        velocity = None
        delta = None
        if len(recent) >= 3:
            old = recent[0].get("concepts", {}).get(key, {}).get("activity", 0)
            new = activity
            if old > 0:
                growth = (new - old) / old
                delta = round(growth * 100)
                velocity = round(max(0, min(100, 50 + 25 * math.log2(1 + max(-0.95, growth))))) if growth > 0 else 0
        confidence = "High" if len(group) >= 10 and len(platforms) >= 2 else ("Medium" if len(group) >= 5 and len(platforms) >= 2 else "Low")
        sample = sorted(group, key=lambda p: p["likes"] + 2*p["shares"] + p["replies"], reverse=True)[:4]
        trends.append({
            "id": key, "name": group[0].get("format_label", "Meme format"),
            "type": "format", "popularity": popularity, "momentum": velocity,
            "momentum_change_pct": delta, "confidence": confidence,
            "post_count": len(group), "platform_count": len(platforms), "platforms": platforms,
            "engagement": engagement, "sample_posts": sample,
            "why": f"Recognized format across {len(group)} qualifying posts on {len(platforms)} platform(s). Momentum appears only after at least four stored scans."
        })

    # Store a compact scan history for real comparisons on subsequent runs.
    history.setdefault("snapshots", []).append({"at": scanned_at, "concepts": current})
    history["snapshots"] = history["snapshots"][-MAX_HISTORY:]

    trends.sort(key=lambda item: item["popularity"], reverse=True)
    emerging = [t for t in trends if t["momentum"] is not None and t["momentum_change_pct"] is not None and t["momentum_change_pct"] >= 10]
    emerging.sort(key=lambda item: (item["momentum"] or 0, item["momentum_change_pct"] or 0), reverse=True)
    posts_sorted = sorted(posts, key=lambda p: (p["likes"] + 2*p["shares"] + p["replies"], bool(p["media"])), reverse=True)
    # Keep post evidence visible even when no reusable format has repeated yet.
    for post in posts_sorted:
        post["format_label"] = detect_format(post)[1]
    return trends[:30], emerging[:20], posts_sorted[:60], history


def main():
    DATA.mkdir(parents=True, exist_ok=True)
    posts, sources = [], []
    for name, fn in [
        ("Reddit meme communities", reddit_collect),
        ("Bluesky meme search", bluesky_collect),
        ("Mastodon meme-tagged trends", mastodon_collect),
    ]:
        before = len(posts)
        try:
            detail = fn(posts)
            source_status = "partial" if detail.get("partial_errors") else "ok"
            sources.append({"name": name, "status": source_status, "items": len(posts)-before, "detail": detail})
        except Exception as exc:
            sources.append({"name": name, "status": "unavailable", "items": len(posts)-before, "error": str(exc)[:220]})
    # Keep visual media posts or captions matching an explicit meme format.
    # This filters out generic text-only chatter such as ordinary status updates.
    posts = [post for post in posts if post.get("media") or detect_format(post)[0]]
    for source in sources:
        if source["name"].startswith("Reddit"):
            source["items"] = sum(1 for post in posts if post["platform"] == "Reddit")
        elif source["name"].startswith("Bluesky"):
            source["items"] = sum(1 for post in posts if post["platform"] == "Bluesky")
        elif source["name"].startswith("Mastodon"):
            source["items"] = sum(1 for post in posts if post["platform"] == "Mastodon")
    sources.extend(MANUAL_SOURCES)

    # A candidate post must come from a meme-focused community, meme search, or meme-tagged feed.
    # We deliberately do not turn arbitrary news/search terms into memes.
    scanned_at = now_iso()
    history = load_history()
    trends, emerging, recent_posts, history = build_results(posts, history, scanned_at)
    latest = {
        "schema_version": 2,
        "updated_at": scanned_at,
        "sources": sources,
        "trends": trends,
        "emerging": emerging,
        "posts": recent_posts,
        "record_count": len(posts),
        "history_scans": len(history.get("snapshots", [])),
        "history_required": 4,
        "disclaimer": "Meme-focused public-post signals only. Not comprehensive platform coverage. Scores summarize collected public engagement; they do not estimate total views or guarantee future virality.",
    }
    LATEST.write_text(json.dumps(latest, ensure_ascii=False, indent=2), encoding="utf-8")
    HISTORY.write_text(json.dumps(history, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(json.dumps({"posts": len(posts), "formats": len(trends), "emerging": len(emerging), "sources": sources}, ensure_ascii=False))


if __name__ == "__main__":
    main()
