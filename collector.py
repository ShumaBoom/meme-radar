import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup
from curl_cffi import requests

ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data"
LATEST_FILE = DATA_DIR / "latest.json"
TIMEOUT = 25
BASE = "https://memestand.com"
PAGES = {
    "today": "/top-memes-today/",
    "week": "/trending-memes-this-week/",
    "index": "/meme-index/",
}
SHORTFORM_HOSTS = {
    "tiktok.com": "TikTok",
    "instagram.com": "Instagram",
    "youtube.com": "YouTube",
    "youtu.be": "YouTube",
}
USER_AGENT = "MemeRadar/2.0 (+https://github.com/ShumaBoom/meme-radar; reads public MemeStand reports under its robots.txt rules)"


def now_iso():
    return datetime.now(timezone.utc).isoformat()


def normalize_url(value):
    if not value:
        return ""
    return urljoin(BASE, value.strip())


def platform_for_url(value):
    host = urlparse(value).netloc.lower().split(":")[0]
    for domain, name in SHORTFORM_HOSTS.items():
        if host == domain or host.endswith("." + domain):
            return name
    return ""


def make_session():
    session = requests.Session(impersonate="chrome124")
    session.headers.update({
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
    })
    return session


def fetch_html(session, path):
    response = session.get(urljoin(BASE, path), timeout=TIMEOUT)
    response.raise_for_status()
    if len(response.text) < 1000:
        raise RuntimeError("Page response was unexpectedly short")
    return BeautifulSoup(response.text, "html.parser"), response.url


def host_links(element):
    results = []
    for anchor in element.find_all("a", href=True):
        target = normalize_url(anchor["href"])
        platform = platform_for_url(target)
        if platform and target not in [item["url"] for item in results]:
            results.append({
                "platform": platform,
                "url": target,
                "label": anchor.get_text(" ", strip=True)[:100],
            })
    return results


def following_card_segment(heading):
    # Collect only the text and source links between this meme heading and
    # the next meme heading. This prevents links from other cards leaking in.
    parts = [heading.get_text(" ", strip=True)]
    links = []
    seen = set()
    for node in heading.find_all_next(True):
        if node is heading:
            continue
        if node.name in {"h2", "h3", "h4"}:
            break
        if node.name in {"p", "span", "div", "li"}:
            text = node.get_text(" ", strip=True)
            if text and len(text) < 900:
                parts.append(text)
        if node.name == "a" and node.get("href"):
            target = normalize_url(node.get("href"))
            platform = platform_for_url(target)
            if platform and target not in seen:
                links.append({
                    "platform": platform,
                    "url": target,
                    "label": node.get_text(" ", strip=True)[:100],
                })
                seen.add(target)
    return " ".join(parts), links


def parse_rank(text, fallback):
    match = re.search(r"\bRank\s*#?\s*(\d+)", text, re.I)
    if match:
        return int(match.group(1))
    return fallback


def extract_ranked_page(soup, period):
    results = []
    seen = set()
    sequence = 0
    for heading in soup.find_all(["h2", "h3", "h4"]):
        meme_anchor = None
        for anchor in heading.find_all("a", href=True):
            href = normalize_url(anchor["href"])
            if "/meme/" in urlparse(href).path:
                meme_anchor = anchor
                break
        if not meme_anchor:
            continue
        sequence += 1
        explainer_url = normalize_url(meme_anchor["href"])
        if explainer_url in seen:
            continue
        card_text, links = following_card_segment(heading)
        if not links:
            continue
        primary_match = re.search(
            r"via\s+(@?[A-Za-z0-9_.-]+)\s+on\s+(TikTok|Instagram|YouTube)",
            card_text, re.I
        )
        if primary_match:
            primary_platform = primary_match.group(2).title()
            creator = primary_match.group(1).lstrip("@")
        else:
            primary_platform = links[0]["platform"]
            creator = ""
        # Meme Radar's focus is the three short-form platforms. Do not turn
        # X/Reddit-only rankings into short-form discoveries.
        if primary_platform not in {"Tiktok", "Instagram", "Youtube"}:
            continue
        primary_platform = {
            "Tiktok": "TikTok", "Instagram": "Instagram", "Youtube": "YouTube"
        }[primary_platform]
        primary_url = next((item["url"] for item in links if item["platform"] == primary_platform), links[0]["url"])
        title = meme_anchor.get_text(" ", strip=True)
        if not title or not primary_url:
            continue
        image = ""
        results.append({
            "slug": explainer_url.rstrip("/").split("/")[-1],
            "title": title[:260],
            "period": period,
            "rank": parse_rank(card_text, sequence),
            "platform": primary_platform,
            "creator": creator,
            "original_url": primary_url,
            "explainer_url": explainer_url,
            "related_sources": links,
            "summary": "",
            "why_trending": "",
            "stage": "Unclassified",
            "first_seen": "",
            "momentum_score": None,
            "image": image,
            "source": "MemeStand",
        })
        seen.add(explainer_url)
    return results


def extract_index_stages(soup):
    stages = {}
    labels = {"new", "rising", "peaking", "fading"}
    for anchor in soup.find_all("a", href=True):
        href = normalize_url(anchor["href"])
        if "/meme/" not in urlparse(href).path:
            continue
        node = anchor
        for _ in range(5):
            node = node.parent
            if not getattr(node, "get_text", None):
                break
            text = node.get_text(" ", strip=True)
            words = re.findall(r"\b(New|Rising|Peaking|Fading)\b", text, re.I)
            if words and len(text) < 800:
                stages[href] = words[0].title()
                break
    return stages


def extract_section_text(soup, labels):
    wanted = {x.lower() for x in labels}
    for heading in soup.find_all(["h2", "h3"]):
        title = heading.get_text(" ", strip=True).lower()
        if not any(label in title for label in wanted):
            continue
        parts = []
        for sibling in heading.find_next_siblings():
            if sibling.name in {"h1", "h2", "h3"}:
                break
            text = sibling.get_text(" ", strip=True)
            if text:
                parts.append(text)
            if len(" ".join(parts)) > 500:
                break
        return " ".join(parts)[:440]
    return ""


def extract_details(session, meme):
    try:
        soup, _ = fetch_html(session, meme["explainer_url"])
        description = (
            soup.find("meta", attrs={"name": "description"})
            or soup.find("meta", attrs={"property": "og:description"})
        )
        meta_description = description.get("content", "").strip() if description else ""
        meme["summary"] = extract_section_text(soup, ["What it means"]) or meta_description[:440]
        meme["why_trending"] = extract_section_text(soup, ["Why it's trending", "Why it is trending"])[:440]
        page_text = soup.get_text(" ", strip=True)
        status = re.search(r"Current status:\s*(New|Rising|Peaking|Fading)", page_text, re.I)
        if status:
            meme["stage"] = status.group(1).title()
        first_seen = re.search(r"First seen on MemeStand\s*([^.;]+)", page_text, re.I)
        if first_seen:
            meme["first_seen"] = first_seen.group(1).strip()[:80]
        score = re.search(r"Latest momentum score on file:\s*(\d+(?:\.\d+)?)(?![\d.])", page_text, re.I)
        if score:
            meme["momentum_score"] = float(score.group(1))
        extra_links = host_links(soup)
        if extra_links:
            known = {(x["platform"], x["url"]) for x in meme["related_sources"]}
            for item in extra_links:
                pair = (item["platform"], item["url"])
                if pair not in known:
                    meme["related_sources"].append(item)
                    known.add(pair)
        # Keep only a short attributed excerpt from the external explainer.
        meme["summary"] = meme["summary"][:360]
        meme["why_trending"] = meme["why_trending"][:360]
        time.sleep(0.35)
    except Exception as exc:
        meme["details_error"] = str(exc)[:150]


def updated_label(soup):
    text = soup.get_text(" ", strip=True)
    match = re.search(r"UPDATED\s+([A-Z]{3}\s+[A-Z]{3}\s+\d{1,2},\s+\d{4}\s+[\d:]+\s+[AP]M\s+PT)", text, re.I)
    return match.group(1) if match else ""


def main():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    session = make_session()
    source_status = []
    pages = {}
    for name, path in PAGES.items():
        try:
            soup, final_url = fetch_html(session, path)
            pages[name] = soup
            source_status.append({
                "name": f"MemeStand {name} report",
                "status": "ok",
                "url": final_url,
                "updated_label": updated_label(soup),
                "note": "Public editorial meme rankings; short-form entries filtered to TikTok, Instagram, and YouTube.",
            })
        except Exception as exc:
            source_status.append({
                "name": f"MemeStand {name} report",
                "status": "unavailable",
                "url": urljoin(BASE, path),
                "error": str(exc)[:180],
            })

    today = extract_ranked_page(pages["today"], "Today") if "today" in pages else []
    week = extract_ranked_page(pages["week"], "This week") if "week" in pages else []
    stages = extract_index_stages(pages["index"]) if "index" in pages else {}

    all_items = {}
    for meme in today + week:
        key = meme["explainer_url"]
        if key not in all_items:
            all_items[key] = meme
        else:
            existing = all_items[key]
            if meme["period"] == "Today":
                existing["today_rank"] = meme["rank"]
            if meme["period"] == "This week":
                existing["week_rank"] = meme["rank"]
            existing["related_sources"] = existing["related_sources"] + [
                x for x in meme["related_sources"] if x not in existing["related_sources"]
            ]
    today_urls = {m["explainer_url"] for m in today}
    week_urls = {m["explainer_url"] for m in week}
    memes = list(all_items.values())

    for meme in memes:
        if meme["explainer_url"] in today_urls:
            meme["today_rank"] = next(m["rank"] for m in today if m["explainer_url"] == meme["explainer_url"])
        if meme["explainer_url"] in week_urls:
            meme["week_rank"] = next(m["rank"] for m in week if m["explainer_url"] == meme["explainer_url"])
        if meme["stage"] == "Unclassified":
            meme["stage"] = stages.get(meme["explainer_url"], "Unclassified")
        extract_details(session, meme)
        if meme["stage"] == "Unclassified":
            meme["stage"] = stages.get(meme["explainer_url"], "Unclassified")

    stage_priority = {"New": 0, "Rising": 1, "Peaking": 2, "Fading": 3, "Unclassified": 4}
    memes.sort(key=lambda m: (
        stage_priority.get(m["stage"], 4),
        m.get("today_rank", 99),
        m.get("week_rank", 99),
    ))
    today.sort(key=lambda m: m["rank"])
    week.sort(key=lambda m: m["rank"])

    latest = {
        "schema_version": 5,
        "updated_at": now_iso(),
        "source_name": "MemeStand public editorial rankings",
        "sources": source_status,
        "today": today,
        "week": week,
        "memes": memes,
        "new_rising": [m for m in memes if m["stage"] in {"New", "Rising"}],
        "record_count": len(memes),
        "method": (
            "Headlines, ranks, status labels and short descriptions are sourced from MemeStand's public "
            "editorial reports, which link to checked original posts and explainers. Only items whose "
            "credited primary platform is TikTok, Instagram or YouTube are included. MemeStand is an "
            "independent cross-platform source, not a complete feed from any social platform."
        ),
        "disclaimer": (
            "Meme Radar is re-publishing only short, attributed excerpts with links to MemeStand and the "
            "credited original post. Rankings and stages are MemeStand's editorial signals, not ChatGPT's "
            "own platform-wide measurements. Coverage is limited to the items that its editors publish."
        ),
    }
    LATEST_FILE.write_text(json.dumps(latest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({
        "today_shortform": len(today),
        "week_shortform": len(week),
        "new_rising": len(latest["new_rising"]),
        "sources": source_status,
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
