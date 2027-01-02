"""YouTube via the official Data API v3.

Needs GitHub secret YOUTUBE_API_KEY. For each watchlist term it counts videos published in
India-relevant results over the last N days and sums their views. With shorts_only, results
are limited to videos under 4 minutes (YouTube's 'short' duration filter, which includes but
is not limited to Shorts).

Quota: each term costs about 101 units of the free 10,000/day.
"""
import os
import time
from datetime import datetime, timedelta, timezone

import requests

API = "https://www.googleapis.com/youtube/v3"


def collect(config, now=None):
    key = os.environ.get("YOUTUBE_API_KEY")
    if not key:
        return {"status": "skipped", "message": "YouTube API key not set (YOUTUBE_API_KEY).", "observations": []}

    yt = config.get("youtube", {})
    lookback = int(yt.get("lookback_days", 7))
    now = now or datetime.now(timezone.utc)
    published_after = (now - timedelta(days=lookback)).strftime("%Y-%m-%dT%H:%M:%SZ")

    observations, errors, attempts = [], [], 0
    stop = False
    for category, spec in config["categories"].items():
        for term in spec.get("terms", []):
            if stop:
                break
            attempts += 1
            try:
                params = {
                    "part": "snippet", "q": term, "type": "video", "regionCode": config.get("geo", "IN"),
                    "publishedAfter": published_after, "maxResults": 50, "key": key,
                }
                if yt.get("shorts_only", True):
                    params["videoDuration"] = "short"
                search = requests.get(f"{API}/search", params=params, timeout=20)
                search.raise_for_status()
                items = search.json().get("items", [])
                ids = [i["id"]["videoId"] for i in items if i.get("id", {}).get("videoId")]
                stats = {}
                if ids:
                    v = requests.get(f"{API}/videos", params={"part": "statistics,snippet", "id": ",".join(ids), "key": key},
                                     timeout=20)
                    v.raise_for_status()
                    for item in v.json().get("items", []):
                        stats[item["id"]] = {
                            "views": int(item.get("statistics", {}).get("viewCount", 0)),
                            "title": item.get("snippet", {}).get("title", "")[:150],
                            "channel": item.get("snippet", {}).get("channelTitle", ""),
                            "published": item.get("snippet", {}).get("publishedAt", ""),
                        }
                top = sorted(stats.items(), key=lambda kv: kv[1]["views"], reverse=True)[:3]
                observations.append({
                    "term": term, "category": category,
                    "new_videos": len(ids),
                    "capped": len(ids) >= 50,
                    "views": sum(s["views"] for s in stats.values()),
                    "evidence": [{"title": s["title"], "channel": s["channel"], "views": s["views"],
                                  "url": f"https://www.youtube.com/watch?v={vid}"} for vid, s in top],
                })
            except Exception as exc:  # noqa: BLE001
                msg = str(exc)
                errors.append(f"'{term}': {msg}")
                if "quotaExceeded" in msg or "403" in msg:
                    stop = True
            time.sleep(0.3)

    if errors and len(errors) >= attempts:
        return {"status": "error", "message": "All YouTube requests failed. " + errors[0], "observations": observations}
    status = "partial" if errors else "ok"
    message = f"{len(observations)} terms checked over the last {lookback} days."
    if errors:
        message += f" {len(errors)} failed: {errors[0]}"
    return {"status": status, "message": message, "observations": observations}
