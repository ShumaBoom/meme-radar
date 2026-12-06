# Meme Radar

Meme Radar is a public-data prototype focused on **meme posts and recognizable meme formats**, not generic trending keywords.

## What changed in v2
- The collector no longer turns Google Trends or Hacker News headlines into meme candidates.
- It reads posts from meme-focused Reddit communities, meme-related Bluesky searches, and meme-tagged/media-bearing Mastodon trend posts when those public endpoints allow access.
- Post previews, post links, community context, and visible engagement are shown as evidence. It does not treat a post title alone as proof that something is a meme.
- It recognizes a small set of recurring formats (for example, POV, “me when…”, starter pack, and expectation-vs-reality) rather than grouping the first three words of unrelated posts.
- `data/history.json` stores scan snapshots. Early-momentum rankings are withheld until there are enough snapshots to compare observed activity.
- Platform coverage distinguishes automated sources from manual discovery links. TikTok Creative Center, YouTube Shorts, and Instagram Reels are **not counted as automatically scanned**, because reliable global unauthenticated trend feeds are not exposed to this GitHub Actions collector.

## Setup
1. Open **Actions** and enable workflows if GitHub asks.
2. Select **Meme Radar scan** → **Run workflow** for the first scan.
3. Open **Settings → Pages**, choose **Deploy from a branch**, select **main** and **/(root)**, then Save.
4. Dashboard URL: https://shumaboom.github.io/meme-radar/

GitHub Actions schedules scans every 15 minutes (GitHub can delay scheduled runs). No API keys are required for the currently automated public sources.

## Coverage and limitations
- **Automated when accessible:** meme-focused Reddit communities, Bluesky meme-related public search, Mastodon meme-tagged/trending posts.
- **Manual discovery links:** TikTok Creative Center, YouTube Shorts, Instagram Reels.
- Some automated endpoints can return 403/429 errors or change without notice. Source status is shown in the dashboard; failed sources are not represented as successful coverage.
- The current format detector is intentionally conservative and recognizes only a limited set of text patterns and tags. It cannot reliably understand every image, video, sound, or visual joke. The dashboard therefore shows actual post previews and source links for human inspection.
- Popularity is based only on visible engagement and collected posts. Early momentum requires repeated history snapshots. Neither score represents total platform views or guarantees future virality.

No Roblox competitor analysis is performed.
