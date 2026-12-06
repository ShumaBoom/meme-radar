# Meme Radar

Meme Radar is a short-form meme discovery dashboard. It imports public, human-checked cross-platform meme reports and filters the results to items credited to TikTok, Instagram, or YouTube.

## Current data source

- **MemeStand public reports:** https://memestand.com/
- Current daily top-10, weekly top-10, and the New/Rising/Peaking/Fading meme index.
- Each item links to its MemeStand explainer and the credited original post. Where available, additional TikTok, Instagram, or YouTube examples are linked.
- The collector keeps only short excerpts, titles, platform attribution, ranks/stages, and links. It does not copy the site's thumbnails or re-publish full explanations.
- MemeStand says its reports are updated hourly. This workflow checks hourly and follows MemeStand's stated automated-access policy and robots.txt.

## What this is — and isn't

- This is **not** direct access to the TikTok, Instagram, or YouTube feeds. It relies on an independent editorial tracker that checks public platform evidence and curates a limited set of memes.
- The result is a small, curated discovery list — not total platform coverage, not a real-time firehose, and not a guaranteed viral prediction.
- Meme Radar filters the source's daily and weekly rankings to entries whose credited primary platform is TikTok, Instagram, or YouTube. A particular day's list may therefore be empty even when the platforms are active.
- New/Rising/Peaking/Fading labels and momentum scores are attributed to the upstream report, not calculated by Meme Radar.
- The upstream methodology is described at https://memestand.com/about.html and the terms are at https://memestand.com/terms.html.
- We do not scrape Virlo's data or use its private API. Its terms prohibit automated scraping and redistribution without a paid API license or written permission.

## Refresh and publish

- GitHub Actions checks the reports once per hour. Scheduled runs can be delayed by GitHub.
- The latest data is saved to data/latest.json.
- GitHub Pages dashboard: https://shumaboom.github.io/meme-radar/
- No user API key, social account, or local server is required for this source.

