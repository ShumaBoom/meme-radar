# Meme Radar

Meme Radar's intended goal is to find short-form meme formats early, using actual TikTok and Instagram posts rather than generic news or trend keywords.

## Current status: public access is blocked from the cloud scanner

The latest GitHub Actions test tried nine public TikTok topic pages and Instagram's logged-out Reels page:
- TikTok returned verification/empty pages for all nine topic URLs from the GitHub-hosted runner.
- Instagram returned its logged-out login wall.
- The scan produced zero posts, and the dashboard reports both sources as unavailable.

The collector does not bypass verification or login barriers, and does not invent videos or trend scores. The old Creative Center experiment was removed because its sample was dominated by brand partnerships and advertising rather than memes.

## Why automatic collection is paused

This project is constrained to no user API keys, no account login, and no paid data provider. Under those constraints, the GitHub-hosted scanner currently has no reliable TikTok or Instagram feed to read. The automatic schedule is paused so it does not repeatedly make requests that return no usable data. The workflow can still be run manually for a later access test.

## What would be needed to make it a functioning radar

A stable feed would need an authorized data connection, a third-party public-data provider, or an execution environment with permitted access to the platforms. Without one of those, the website cannot honestly claim to monitor TikTok or Instagram.

Dashboard: https://shumaboom.github.io/meme-radar/
