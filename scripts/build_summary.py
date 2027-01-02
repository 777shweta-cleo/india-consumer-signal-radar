"""Turn raw daily snapshots + CSV imports into data/summary.json for the dashboard.

Nothing here invents data: every number in the summary traces back to a raw snapshot or an
imported CSV row. Where there isn't enough history to judge a trend, the status says
'building' instead of guessing.
"""
import csv
import json
import sys
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
from textutil import ngrams  # noqa: E402

IST = timezone(timedelta(hours=5, minutes=30))

# Thresholds (also shown on the dashboard's methodology note)
RISING = 0.25      # +25% or more vs the prior window
FALLING = -0.20    # -20% or worse
SPARSE_ZERO_SHARE = 0.40  # Google series with zero interest on more than 40% of days are too thin to judge
SOURCE_RULES = {
    # source: (recent window days, prior window days, min points recent, min points prior, label, unit)
    "google_trends": (28, 56, 14, 28, "Google search interest", "index 0–100, India, 3 months"),
    "reddit": (7, 21, 5, 10, "Reddit posts mentioning it", "posts per day, watched subreddits"),
    "youtube": (7, 21, 1, 1, "New short YouTube videos", "videos published in prior 7 days (max 50)"),
    "import": (28, 56, 1, 1, "Imported data", "as supplied in CSV"),
}


def d(s):
    return date.fromisoformat(s[:10])


def window_growth(series, source_key, min_recent_volume=0.0):
    """series: sorted [(date_str, value)] with None for gaps."""
    recent_days, prior_days, min_r, min_p = SOURCE_RULES[source_key][:4]
    pts = [(d(s), v) for s, v in series if v is not None]
    if not pts:
        return None, "no data"
    last = pts[-1][0]
    recent = [v for dt, v in pts if dt > last - timedelta(days=recent_days)]
    prior = [v for dt, v in pts if last - timedelta(days=recent_days + prior_days) < dt <= last - timedelta(days=recent_days)]
    if len(recent) < min_r or len(prior) < min_p:
        return None, "building"
    r_mean, p_mean = sum(recent) / len(recent), sum(prior) / len(prior)
    if sum(recent) < min_recent_volume:
        return None, "low volume"
    if p_mean == 0:
        return None, ("new" if r_mean > 0 else "quiet")
    g = r_mean / p_mean - 1
    if g >= RISING:
        return round(g, 3), "rising"
    if g <= FALLING:
        return round(g, 3), "falling"
    return round(g, 3), "steady"


def load_snapshots():
    snaps = []
    for p in sorted((ROOT / "data" / "raw").glob("*.json")):
        try:
            snaps.append(json.loads(p.read_text(encoding="utf-8")))
        except json.JSONDecodeError as exc:
            print(f"Skipping unreadable {p.name}: {exc}")
    return snaps


def ok(src):
    return bool(src) and src.get("status") in ("ok", "partial")


def read_csvs(folder, required):
    rows, problems, files = [], [], 0
    for p in sorted(folder.glob("*.csv")):
        if p.name.startswith("_template"):
            continue
        files += 1
        with p.open(newline="", encoding="utf-8-sig") as fh:
            reader = csv.DictReader(fh)
            missing = [c for c in required if c not in (reader.fieldnames or [])]
            if missing:
                problems.append(f"{p.name}: missing columns {missing}")
                continue
            for i, row in enumerate(reader, start=2):
                try:
                    d(row["date"].strip())
                    row["value"] = float(str(row["value"]).replace(",", ""))
                    row["term"] = row["term"].strip().lower()
                    row["_file"] = p.name
                    rows.append(row)
                except Exception:  # noqa: BLE001
                    problems.append(f"{p.name} line {i}: unreadable date or value")
    return rows, problems, files


def build(config, snaps, imports_root=None):
    imports_root = Path(imports_root) if imports_root else ROOT / "data" / "imports"
    watch = {}
    for cat, spec in config["categories"].items():
        for t in spec.get("terms", []):
            watch[t.lower()] = {"term": t, "category": cat, "sources": {}}

    # ---------- Source health ----------
    health = {}
    for name, label in [("google_trends", "Google Trends"), ("reddit", "Reddit"), ("youtube", "YouTube"),
                        ("trade_press", "Industry news (global)")]:
        runs = [(s["date"], s["sources"].get(name)) for s in snaps if s["sources"].get(name)]
        good = [dt for dt, src in runs if ok(src)]
        latest = runs[-1] if runs else (None, None)
        health[name] = {
            "label": label,
            "status": latest[1].get("status") if latest[1] else "never run",
            "message": latest[1].get("message", "") if latest[1] else "No collection has run yet.",
            "last_run": latest[0],
            "last_success": good[-1] if good else None,
            "days_collected": len(good),
        }

    # ---------- Google Trends interest (latest successful series per term) ----------
    for s in snaps:
        g = s["sources"].get("google_trends")
        if not ok(g):
            continue
        for item in g.get("interest", []):
            key = item["term"].lower()
            if key in watch and item.get("series"):
                series = item["series"][:-1] if item.get("last_point_partial") else item["series"]
                watch[key]["sources"]["google_trends"] = {"series": series, "url": item.get("url"), "as_of": s["date"]}
    for w in watch.values():
        src = w["sources"].get("google_trends")
        if src:
            src["growth"], src["status"] = window_growth(src["series"], "google_trends", min_recent_volume=14)
            # Sparse series (Google reports 0 on many days) swing wildly from a near-zero base.
            values = [v for _, v in src["series"]]
            src["zero_share"] = round(sum(1 for v in values if v == 0) / len(values), 2) if values else None
            if src["zero_share"] is not None and src["zero_share"] > SPARSE_ZERO_SHARE:
                src["growth"], src["status"] = None, "low volume"
            src["latest"] = src["series"][-1][1] if src["series"] else None
            src["evidence"] = [{"title": f"Google Trends: '{w['term']}' in India, last 3 months", "url": src["url"]}]

    # ---------- Reddit ----------
    posts = {}
    covered = set()
    for s in snaps:
        r = s["sources"].get("reddit")
        if not ok(r):
            continue
        run_day = d(s["date"])
        covered.update({run_day, run_day - timedelta(days=1)})
        for p in r.get("posts", []):
            posts[p["id"]] = p  # later snapshots overwrite with fresher score/comments
    for p in posts.values():
        p["day"] = datetime.fromtimestamp(p["created_utc"], IST).date()
    if covered:
        days = [min(covered) + timedelta(days=i) for i in range((max(covered) - min(covered)).days + 1)]
        by_term_day = defaultdict(lambda: defaultdict(int))
        for p in posts.values():
            for t in p.get("terms", []):
                by_term_day[t.lower()][p["day"]] += 1
        for key, w in watch.items():
            series = [[dy.isoformat(), (by_term_day[key].get(dy, 0) if dy in covered else None)] for dy in days]
            growth, status = window_growth(series, "reddit", min_recent_volume=3)
            ev = sorted((p for p in posts.values() if key in [t.lower() for t in p.get("terms", [])]),
                        key=lambda p: (p["day"], p["score"] + p["comments"]), reverse=True)[:5]
            w["sources"]["reddit"] = {
                "series": series, "growth": growth, "status": status,
                "latest": sum(v or 0 for _, v in series[-7:]),
                "evidence": [{"title": f"r/{p['subreddit']}: {p['title']}", "url": p["url"],
                              "detail": f"{p['score']} upvotes · {p['comments']} comments · {p['day']}"} for p in ev],
            }

    # ---------- YouTube ----------
    yt_by_term = defaultdict(list)
    yt_latest = {}
    for s in snaps:
        y = s["sources"].get("youtube")
        if not ok(y):
            continue
        for o in y.get("observations", []):
            yt_by_term[o["term"].lower()].append([s["date"], o["new_videos"], o.get("views", 0), o.get("capped", False)])
            yt_latest[o["term"].lower()] = o
    for key, rows in yt_by_term.items():
        if key not in watch:
            continue
        rows.sort()
        series = [[r[0], r[1]] for r in rows]
        growth, status = window_growth(series, "youtube", min_recent_volume=3)
        if status == "steady" and len(rows) >= 2 and rows[-1][3] and rows[0][3]:
            status = "saturated"
        latest = yt_latest[key]
        watch[key]["sources"]["youtube"] = {
            "series": series, "views_series": [[r[0], r[2]] for r in rows],
            "growth": growth, "status": status, "latest": latest["new_videos"],
            "evidence": [{"title": e["title"], "url": e["url"], "detail": f"{e['views']:,} views · {e['channel']}"}
                         for e in latest.get("evidence", [])],
        }

    # ---------- CSV imports (quick commerce + social providers) ----------
    imports_health = {}
    extra_terms = {}
    for kind, folder, required in [
        ("qcomm", imports_root / "qcomm", ["date", "term", "category", "metric", "value"]),
        ("social", imports_root / "social", ["date", "platform", "term", "category", "metric", "value"]),
    ]:
        rows, problems, files = read_csvs(folder, required)
        imports_health[kind] = {"files": files, "rows": len(rows), "problems": problems[:10],
                                "latest_date": max((r["date"] for r in rows), default=None)}
        groups = defaultdict(list)
        for r in rows:
            platform = r.get("platform", "").strip() if kind == "social" else "Quick commerce"
            groups[(r["term"], platform or "Social", r["metric"].strip(), r["category"].strip())].append(r)
        for (term, platform, metric, category), rs in groups.items():
            rs.sort(key=lambda r: r["date"])
            series = [[r["date"].strip()[:10], r["value"]] for r in rs]
            growth, status = window_growth(series, "import")
            source_key = f"{kind}:{platform}:{metric}"
            entry = {
                "series": series, "growth": growth, "status": status, "latest": series[-1][1],
                "label": f"{platform} – {metric}", "unit": "imported CSV",
                "evidence": [{"title": f"Imported from {rs[-1]['_file']}", "url": (rs[-1].get("url") or "").strip() or None,
                              "detail": (rs[-1].get("note") or "").strip()}],
            }
            target = watch.get(term)
            if target is None:
                target = extra_terms.setdefault(term, {"term": term, "category": category or "Imported", "sources": {}})
            target["sources"][source_key] = entry

    # ---------- Trade press: context only, never part of the score ----------
    articles = {}
    for s in snaps:
        tp = s["sources"].get("trade_press")
        if not ok(tp):
            continue
        for a in tp.get("articles", []):
            a = dict(a)
            a.setdefault("published", None)
            a["first_seen"] = articles.get(a["url"], {}).get("first_seen", s["date"])
            articles[a["url"]] = a
    latest_snap = max((s["date"] for s in snaps), default=None)
    trade_window = 30
    industry_recent = []
    if latest_snap:
        cutoff = d(latest_snap) - timedelta(days=trade_window)
        for a in articles.values():
            when = a.get("published") or a["first_seen"]
            if d(when) > cutoff:
                industry_recent.append(a)
    for w in list(watch.values()):
        hits = sorted((a for a in industry_recent if w["term"] in a.get("terms", [])),
                      key=lambda a: a.get("published") or a["first_seen"], reverse=True)
        g = w["sources"].get("google_trends", {})
        w["industry_news"] = {
            "articles_30d": len(hits),
            "ahead_of_india_search": len(hits) >= 2 and g.get("status") in ("steady", "falling", "quiet"),
            "evidence": [{"title": f"{a['publication']}: {a['title']}", "url": a["url"],
                          "detail": f"Published {a.get('published') or 'date not given (first seen ' + a['first_seen'] + ')'}"} for a in hits[:6]],
        }

    # ---------- Score and rank ----------
    terms = []
    for w in list(watch.values()) + list(extra_terms.values()):
        statuses = {k: v["status"] for k, v in w["sources"].items()}
        rising = [k for k, st in statuses.items() if st in ("rising", "new")]
        judged = [k for k, st in statuses.items() if st in ("rising", "new", "steady", "falling", "saturated")]
        growths = [v["growth"] for k, v in w["sources"].items() if k in rising and v.get("growth") is not None]
        w["rising_sources"] = rising
        w["judged_sources"] = len(judged)
        w["score"] = round(len(rising) * 100 + min(sum(growths) / len(growths), 3) * 10 if growths else len(rising) * 100, 1)
        terms.append(w)
    terms.sort(key=lambda w: (len(w["rising_sources"]), w["score"], w["judged_sources"]), reverse=True)

    # ---------- Discovery: Google rising searches ----------
    disc = {}
    for s in snaps:
        g = s["sources"].get("google_trends")
        if not ok(g):
            continue
        for item in g.get("rising", []):
            key = item["term"]
            if key in watch:
                continue
            e = disc.setdefault(key, {"term": key, "category": item["category"], "seeds": set(), "first_seen": s["date"],
                                      "days_seen": 0, "max_value": 0, "url": item["url"], "_days": set()})
            e["seeds"].add(item["seed"])
            e["_days"].add(s["date"])
            e["max_value"] = max(e["max_value"], item["value"])
            e["last_seen"] = s["date"]
            e["url"] = item["url"]
    google_disc = []
    for e in disc.values():
        e["days_seen"] = len(e.pop("_days"))
        e["seeds"] = sorted(e["seeds"])
        e["breakout"] = e["max_value"] >= 5000
        google_disc.append(e)
    latest_date = max((s["date"] for s in snaps), default=None)
    google_disc.sort(key=lambda e: (e.get("last_seen") == latest_date, e["days_seen"], e["max_value"]), reverse=True)

    # ---------- Discovery: Reddit word spikes ----------
    reddit_disc, reddit_note = [], ""
    if covered:
        last = max(covered)
        recent_days = [x for x in covered if x > last - timedelta(days=7)]
        prior_days = [x for x in covered if last - timedelta(days=28) < x <= last - timedelta(days=7)]
        if len(prior_days) < 10:
            reddit_note = f"Needs at least 10 days of earlier Reddit history to spot spikes (has {len(prior_days)})."
        else:
            gram_posts = defaultdict(lambda: {"recent": [], "prior": 0})
            for p in posts.values():
                for gram in ngrams(p["title"]):
                    if p["day"] in recent_days:
                        gram_posts[gram]["recent"].append(p)
                    elif p["day"] in prior_days:
                        gram_posts[gram]["prior"] += 1
            watch_words = set(watch)
            for gram, v in gram_posts.items():
                n_recent = len(v["recent"])
                if n_recent < 4 or gram in watch_words:
                    continue
                r_rate = n_recent / len(recent_days)
                p_rate = v["prior"] / len(prior_days)
                if r_rate >= 3 * (p_rate + 0.1):
                    top = sorted(v["recent"], key=lambda p: p["score"] + p["comments"], reverse=True)[:3]
                    reddit_disc.append({
                        "term": gram, "recent_posts": n_recent, "prior_posts": v["prior"],
                        "lift": round(r_rate / (p_rate + 0.1), 1),
                        "subreddits": sorted({p["subreddit"] for p in v["recent"]}),
                        "evidence": [{"title": f"r/{p['subreddit']}: {p['title']}", "url": p["url"]} for p in top],
                    })
            # Drop fragments of a longer phrase that covers the same posts ("sea", "buckthorn" -> "sea buckthorn juice")
            post_ids = {e["term"]: {p["id"] for p in gram_posts[e["term"]]["recent"]} for e in reddit_disc}
            kept = []
            for e in sorted(reddit_disc, key=lambda e: (len(e["term"].split()), e["recent_posts"]), reverse=True):
                words = e["term"].split()
                covered_by = [k for k in kept if all(w in k["term"].split() for w in words)
                              and len(post_ids[e["term"]] & post_ids[k["term"]]) >= 0.8 * len(post_ids[e["term"]])]
                if not covered_by:
                    kept.append(e)
            # merge overlapping bigrams of one longer phrase (e.g. "sea buckthorn" + "buckthorn juice")
            merged = []
            for e in kept:
                words = e["term"].split()
                def joins(m):
                    if len(words) != 2 or len(m["_words"]) < 2:
                        return None
                    if len(post_ids[e["term"]] & m["_ids"]) < 0.8 * len(post_ids[e["term"]]):
                        return None
                    if m["_words"][-1] == words[0]:
                        return "append"
                    if m["_words"][0] == words[1]:
                        return "prepend"
                    return None
                twin = next((m for m in merged if joins(m)), None)
                if twin:
                    if joins(twin) == "append":
                        twin["_words"].append(words[1])
                    else:
                        twin["_words"].insert(0, words[0])
                    twin["term"] = " ".join(twin["_words"])
                    continue
                e["_words"], e["_ids"] = list(words), post_ids[e["term"]]
                merged.append(e)
            for e in merged:
                e.pop("_words"), e.pop("_ids")
            reddit_disc = sorted(merged, key=lambda e: (e["lift"], e["recent_posts"]), reverse=True)[:30]
    else:
        reddit_note = "No successful Reddit collection yet."

    labels = {k: {"label": v[4], "unit": v[5]} for k, v in SOURCE_RULES.items()}
    return {
        "generated_at": datetime.now(IST).isoformat(timespec="seconds"),
        "latest_snapshot": latest_date,
        "snapshots": len(snaps),
        "geo": config.get("geo", "IN"),
        "source_health": health,
        "imports": imports_health,
        "source_labels": labels,
        "thresholds": {"rising": RISING, "falling": FALLING, "sparse_zero_share": SPARSE_ZERO_SHARE,
                       "windows": {k: {"recent_days": v[0], "prior_days": v[1]} for k, v in SOURCE_RULES.items()}},
        "terms": terms,
        "discovered": {"google": google_disc[:40], "reddit": reddit_disc, "reddit_note": reddit_note},
        "industry_news_window_days": trade_window,
    }


def main():
    config = json.loads((ROOT / "config" / "watchlist.json").read_text(encoding="utf-8"))
    summary = build(config, load_snapshots())
    out = ROOT / "data" / "summary.json"
    out.write_text(json.dumps(summary, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
    rising = sum(1 for t in summary["terms"] if t["rising_sources"])
    print(f"Summary: {len(summary['terms'])} terms, {rising} rising on at least one source, "
          f"{len(summary['discovered']['google'])} new Google searches, {len(summary['discovered']['reddit'])} Reddit spikes.")


if __name__ == "__main__":
    main()
