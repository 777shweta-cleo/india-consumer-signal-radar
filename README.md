# India Consumer Signal Radar

Tracks emerging CPG, beauty and wellness terms in India using real, linkable sources, and
shows clearly when a source is missing or failing.

**Live page:** https://777shweta-cleo.github.io/india-consumer-signal-radar/

## What it uses

| Source | How | Needs |
|---|---|---|
| Google Trends | Interest over 3 months for each watchlist term, plus "rising" related searches to discover new terms | Nothing. Uses the unofficial `pytrends` client, which Google sometimes rate-limits |
| YouTube | Short videos (under 4 min) published in the last 7 days, India results, with views | Free `YOUTUBE_API_KEY` |
| Reddit | Posts in chosen Indian subreddits | Approved Reddit API credentials. **Reddit stopped accepting new API access requests on 31 Oct 2026**, so this stays off unless you already hold approved credentials |
| Quick commerce | CSV you export (e.g. aggregated, anonymised search-term data) | Drop a file in `data/imports/qcomm/` |
| TikTok (global) / Instagram | CSV export from any paid social-listening provider | Drop a file in `data/imports/social/` |

Nothing is estimated or filled in. A source with too little history shows "Building history".

## One-time setup

### 1. YouTube API key (about 10 minutes, free)
1. Go to https://console.cloud.google.com/ and create a project (any name).
2. Open **APIs & Services → Library**, search **YouTube Data API v3**, click **Enable**.
3. Open **APIs & Services → Credentials → Create credentials → API key**. Copy the key.
4. Recommended: click the key, under **API restrictions** choose **YouTube Data API v3**, save.

### 2. Add the key to GitHub
1. In this repo: **Settings → Secrets and variables → Actions → New repository secret**.
2. Name `YOUTUBE_API_KEY`, paste the key, save.
3. Only if you have approved Reddit credentials: add `REDDIT_CLIENT_ID`, `REDDIT_CLIENT_SECRET`, `REDDIT_USERNAME`.

### 3. First run
**Actions → Daily consumer signal refresh → Run workflow.** After it finishes (5–10 minutes),
the page updates within a few minutes. It then runs daily at 08:00 IST.

## Adding quick commerce or social data

Copy the template in the folder and fill it in. One row per term per date. Commit the file and
the summary rebuilds automatically.

`data/imports/qcomm/*.csv`
```
date,term,category,metric,value,note
2027-01-05,protein water,Food & Beverage,search_term_impressions,18250,Blinkit, 8 brands aggregated
```

`data/imports/social/*.csv`
```
date,platform,term,category,metric,value,url,note
2027-01-05,TikTok (global),protein water,Food & Beverage,hashtag_views,1250000,https://...,Provider X
```

Weekly rows work too. Terms that match the watchlist join that row; new terms get their own row.
Only import aggregated, anonymised data you are allowed to publish. This repo is public.

## Changing what it tracks

Edit `config/watchlist.json`: `terms` are tracked daily; `discovery_seeds` are broad words used
to find new rising Google searches. Keep the total under about 40 terms to stay inside free limits.

## How trends are judged

Each source compares a recent window with an earlier one (Google: 28 vs 56 days; Reddit and
YouTube: 7 vs 21 days; imports: 28 vs 56 days). +25% or more is "Rising", −20% or worse is
"Falling". Terms rank by how many independent sources agree.

## Files

- `scripts/collect.py`: daily run, writes `data/raw/YYYY-MM-DD.json`, then builds the summary
- `scripts/build_summary.py`: turns raw snapshots and imports into `data/summary.json`
- `scripts/collectors/`: one file per source
- `index.html`, `assets/`: the dashboard
- `tests/test_pipeline.py`: offline tests with synthetic data (`python tests/test_pipeline.py`)
