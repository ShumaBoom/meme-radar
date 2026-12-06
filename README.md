# Meme Radar

Meme Radar is a short-form meme discovery prototype. It now tries to read public TikTok topic pages and Instagram's logged-out Reels page directly, without user accounts or API keys.

## Current collection approach

- **TikTok:** public topic pages seeded with meme-related phrases (meme, brainrot, reaction meme, and other current meme topics). The collector reads publicly embedded video data where the page exposes it.
- **Instagram:** attempts to parse the logged-out public Reels page. Instagram may return a login wall or block automated collection; the dashboard reports that rather than pretending the platform is covered.
- Posts with clear paid/sponsored/partner disclosures are filtered.
- Repeated sounds and hashtags are grouped only across multiple posts and creators. View growth is compared between scans where the public page exposes stable counters.
- There are no Reddit, Bluesky, Mastodon, Google Trends, Hacker News, or YouTube sources in this build.

## Important limitations

- Topic pages are not TikTok's personalized For You feed or signed-in search. The initial topic list is a seed, not a complete discovery universe.
- TikTok and Instagram can change page structure, block datacenter requests, or return login/verification pages. The collector does not bypass those barriers.
- Some video information may not be present in the page HTML. No caption, sound, view count, or cover is invented when missing.
- Paid-post detection uses public disclosure text and flags; disclosure can be missing or inconsistent.
- This prototype does not yet perform full AI visual/audio understanding of every clip. Repeated sounds, tags, captions, creators, and observed view growth are clues for human review, not proof that a clip is a meme.
- The scheduled workflow runs every 30 minutes. GitHub Actions can delay scheduled runs.

## Publish

GitHub Pages serves the dashboard at https://shumaboom.github.io/meme-radar/

The GitHub Actions workflow collects data automatically. No user API key, login, or local server is required. If a platform blocks the public request, its status appears as unavailable.

