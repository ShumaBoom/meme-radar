# Meme Radar

A public-data meme trend dashboard with two independent rankings:
- **Popularity:** current observed attention.
- **Future potential:** early acceleration and cross-source spread.

## Setup
1. Open **Actions** and enable workflows if GitHub asks.
2. Select **Meme Radar scan** → **Run workflow** for the first scan.
3. Open **Settings → Pages**, choose **Deploy from a branch**, select **main** and **/(root)**, then Save.
4. Dashboard URL: https://shumaboom.github.io/meme-radar/

GitHub Actions schedules scans every 15 minutes (GitHub may delay scheduled runs). No API keys required.

## Public sources
Google Trends RSS, Reddit community RSS, Bluesky public search, Mastodon public trends, and Hacker News public search. A source is shown unavailable when access fails. This prototype does not bypass logins or anti-bot controls and does not analyze Roblox competitors.

Scores are heuristic estimates from collected public data, not global internet reach or a guarantee of virality. Trend names are provisional keyword groupings; use linked source evidence and confidence labels before acting.