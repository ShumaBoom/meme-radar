# Meme Radar

Meme Radar is a short-form trend discovery dashboard. This build focuses on real organic videos and repeated sounds/hashtags rather than generic news headlines.

## Current automatic source

- **TikTok Creative Center (US, logged-out public sample):** retrieves organic trending videos from the publicly exposed Creative Center page data. It requests the all-category list plus five category views, ranked by views, engagement rate, and six-second views.
- Video cards show the original clip, its cover when available, caption, creator, view and engagement metrics, and any detected sound/hashtags.
- Repeated sound IDs and hashtags are grouped only when they appear across multiple sampled videos and creators. The resulting score is a discovery signal, not a prediction of virality.

## Honest limitations

- TikTok does not publish a documented public Creative Center API. The collector uses an undocumented endpoint used by the logged-out Creative Center page. TikTok can change or block it at any time.
- Logged-out access is limited. Current field testing reported four videos per request, and US-only results for the video ranking. The collector therefore uses a limited US sample, not the full For You feed or worldwide TikTok.
- The Creative Center ranking is weekly. The workflow runs once daily to store snapshots without repeatedly requesting the same weekly list every 15 minutes.
- The collector requests organic-only results and discards results explicitly marked as ads. This is intended to avoid ad-heavy results, but it cannot guarantee every returned post is organically popular.
- **Instagram Reels is not automatically monitored** in this no-login/no-key build. There is no dependable global public Reels trending feed accessible to this collector. It is not represented as scanned.
- YouTube is omitted because this project prioritizes short-form meme discovery rather than general video trends.
- A popular short video is not necessarily a meme. Repeated audio/hashtags are clues; the collector does not yet perform full visual or audio understanding of each video.

## Run and publish

1. Open **Actions** and enable workflows if GitHub asks.
2. The collector runs automatically once daily and when relevant code files are pushed.
3. Open **Settings → Pages** and use **Deploy from a branch**, branch main, folder /(root).
4. Dashboard: https://shumaboom.github.io/meme-radar/

No user API key, login, or local server is required for the current TikTok source.

