"""Reddit via the official API (application-only OAuth).

Needs GitHub secrets REDDIT_CLIENT_ID, REDDIT_CLIENT_SECRET and REDDIT_USERNAME.
Without them the source is marked 'skipped', never faked.

Stores one compact record per post from the last 48 hours. The summary builder de-duplicates
posts by id across days, so the overlap is safe.
"""
import os
import time

import requests

from textutil import contains_term

WINDOW_HOURS = 48


def _token(client_id, secret, user_agent):
    resp = requests.post(
        "https://www.reddit.com/api/v1/access_token",
        auth=(client_id, secret),
        data={"grant_type": "client_credentials"},
        headers={"User-Agent": user_agent},
        timeout=20,
    )
    resp.raise_for_status()
    return resp.json()["access_token"]


def collect(config, now=None):
    client_id = os.environ.get("REDDIT_CLIENT_ID")
    secret = os.environ.get("REDDIT_CLIENT_SECRET")
    username = os.environ.get("REDDIT_USERNAME", "unknown")
    if not client_id or not secret:
        return {"status": "skipped", "message": "Reddit API keys not set. Reddit closed new API access requests on 31 Oct 2026, so this only works with credentials approved earlier.", "posts": []}

    user_agent = f"github-actions:consumer-signal-radar:v3.0 (by /u/{username})"
    try:
        token = _token(client_id, secret, user_agent)
    except Exception as exc:  # noqa: BLE001
        return {"status": "error", "message": f"Reddit sign-in failed: {exc}", "posts": []}

    headers = {"Authorization": f"bearer {token}", "User-Agent": user_agent}
    now = now or time.time()
    cutoff = now - WINDOW_HOURS * 3600
    all_terms = [(t, c) for c, spec in config["categories"].items() for t in spec.get("terms", [])]
    limit = min(100, int(config["reddit"].get("posts_per_subreddit", 100)))

    posts, errors = [], []
    subs = config["reddit"]["subreddits"]
    for sub in subs:
        try:
            resp = requests.get(f"https://oauth.reddit.com/r/{sub}/new", params={"limit": limit, "raw_json": 1},
                                headers=headers, timeout=20)
            resp.raise_for_status()
            for child in resp.json().get("data", {}).get("children", []):
                d = child.get("data", {})
                created = float(d.get("created_utc", 0))
                if created < cutoff:
                    continue
                text = f"{d.get('title', '')} {d.get('selftext', '')}"
                matched = [t for t, _ in all_terms if contains_term(text, t)]
                posts.append({
                    "id": d.get("id"),
                    "subreddit": sub,
                    "created_utc": int(created),
                    "title": (d.get("title") or "")[:200],
                    "url": "https://www.reddit.com" + (d.get("permalink") or ""),
                    "score": int(d.get("score", 0)),
                    "comments": int(d.get("num_comments", 0)),
                    "terms": matched,
                })
        except Exception as exc:  # noqa: BLE001
            errors.append(f"r/{sub}: {exc}")
        time.sleep(1.5)

    if errors and len(errors) == len(subs):
        return {"status": "error", "message": "All subreddit requests failed. " + errors[0], "posts": []}
    status = "partial" if errors else "ok"
    message = f"{len(posts)} posts from the last {WINDOW_HOURS}h across {len(subs) - len(errors)} subreddits."
    if errors:
        message += " Failed: " + "; ".join(errors)
    return {"status": status, "message": message, "posts": posts}
