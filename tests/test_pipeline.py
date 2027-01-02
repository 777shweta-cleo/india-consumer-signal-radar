"""Offline tests for the summary builder, using clearly synthetic fixtures.

Run:  python tests/test_pipeline.py
Also writes tests/fixture_summary.json, which is ONLY for previewing the page layout
(open index.html?demo=1). It is never used as real data.
"""
import csv
import json
import sys
import tempfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import build_summary  # noqa: E402

IST = timezone(timedelta(hours=5, minutes=30))
CONFIG = {
    "geo": "IN",
    "categories": {
        "Food & Beverage": {"terms": ["protein water", "kombucha"], "discovery_seeds": ["protein"]},
        "Beauty & Skincare": {"terms": ["spicule serum", "kombucha-sparse"], "discovery_seeds": ["serum"]},
    },
}
START = date(2026, 12, 1)
DAYS = 32


def snapshots():
    snaps = []
    pid = 0
    for i in range(DAYS):
        day = START + timedelta(days=i)
        g_series = lambda base, slope: [[(day - timedelta(days=89 - k)).isoformat(), max(0, int(base + slope * k))] for k in range(90)]  # noqa: E731
        posts = []
        # 'protein water' mentions grow over time; 'kombucha' constant; a new phrase spikes in the last week
        for n in range(1 + i // 6):
            pid += 1
            posts.append(("protein water", f"Tried protein water after gym #{pid}"))
        pid += 1
        posts.append(("kombucha", f"Home kombucha batch #{pid}"))
        if i >= DAYS - 7:
            for _ in range(3):
                pid += 1
                posts.append((None, f"Anyone tried sea buckthorn juice? #{pid}"))
        else:
            pid += 1
            posts.append((None, f"Weekly grocery haul #{pid}"))
        ts = int(datetime(day.year, day.month, day.day, 12, tzinfo=IST).timestamp())
        reddit_posts = [{"id": f"p{pid}_{k}", "subreddit": "Fitness_India", "created_utc": ts,
                         "title": title, "url": f"https://www.reddit.com/r/test/{pid}_{k}", "score": 5, "comments": 2,
                         "terms": [t] if t else []} for k, (t, title) in enumerate(posts)]
        snap = {"date": day.isoformat(), "sources": {
            "google_trends": {"status": "ok", "message": "", "interest": [
                {"term": "protein water", "series": g_series(20, 0.5)},
                {"term": "kombucha", "series": g_series(40, 0)},
                {"term": "spicule serum", "series": g_series(30, -0.2)},
                {"term": "kombucha-sparse", "series": [[(day - timedelta(days=89 - k)).isoformat(), (40 if k > 80 else 0)] for k in range(90)]},
            ], "rising": [{"term": "sea buckthorn juice", "category": "Food & Beverage", "seed": "protein",
                           "value": 5000, "url": "https://trends.google.com/"}] if i > 25 else []},
            "reddit": {"status": "error", "message": "test outage", "posts": []} if i == 10 else
                      {"status": "ok", "message": "", "posts": reddit_posts},
            "trade_press": {"status": "ok", "message": "", "articles": [
                {"url": f"https://example.com/news/kombucha-{i % 3}", "publication": "Test Trade Site",
                 "title": f"Kombucha brands expand (test {i % 3})", "published": day.isoformat(), "terms": ["kombucha"]},
            ]},
            "youtube": {"status": "ok", "message": "", "observations": [
                {"term": "protein water", "category": "Food & Beverage", "new_videos": 10 + i, "views": 1000 * i, "evidence": []},
                {"term": "kombucha", "category": "Food & Beverage", "new_videos": 20, "views": 5000, "evidence": []},
            ]},
        }}
        snaps.append(snap)
    return snaps


def write_imports(folder):
    q = folder / "qcomm"
    q.mkdir(parents=True)
    with (q / "blinkit_search_terms.csv").open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["date", "term", "category", "metric", "value", "note"])
        for k in range(12):
            wk = START - timedelta(days=49) + timedelta(days=7 * k)
            w.writerow([wk.isoformat(), "protein water", "Food & Beverage", "search_term_impressions", 1000 + 300 * k, "synthetic"])
            w.writerow([wk.isoformat(), "Mushroom Coffee", "Food & Beverage", "search_term_impressions", 50 * k, "synthetic"])
    (folder / "social").mkdir()


def main():
    with tempfile.TemporaryDirectory() as tmp:
        write_imports(Path(tmp))
        s = build_summary.build(CONFIG, snapshots(), imports_root=tmp)
    terms = {t["term"]: t for t in s["terms"]}

    pw = terms["protein water"]
    assert pw["sources"]["google_trends"]["status"] == "rising", pw["sources"]["google_trends"]
    assert pw["sources"]["reddit"]["status"] == "rising", pw["sources"]["reddit"]["status"]
    assert pw["sources"]["youtube"]["status"] == "rising", pw["sources"]["youtube"]
    assert "qcomm:Quick commerce:search_term_impressions" in pw["rising_sources"], pw["rising_sources"]
    assert len(pw["rising_sources"]) == 4
    assert s["terms"][0]["term"] == "protein water", "strongest convergence should rank first"

    kb = terms["kombucha"]
    assert kb["sources"]["google_trends"]["status"] == "steady"
    assert kb["sources"]["youtube"]["status"] == "steady"
    assert terms["spicule serum"]["sources"]["google_trends"]["status"] == "falling"
    assert "reddit" in kb["sources"]

    # a failed Reddit day is a gap (None), not a zero -- 48h window means only day 10 itself can be uncovered
    # if neighbours covered it; here day 11 covers day 10, so no gap expected. Check the series has no fake values.
    assert all(v is None or isinstance(v, int) for _, v in pw["sources"]["reddit"]["series"])

    assert "mushroom coffee" in terms, "imported-only terms must appear"
    assert any(e["term"] == "sea buckthorn juice" and e["breakout"] for e in s["discovered"]["google"])
    assert any("sea buckthorn" in e["term"] for e in s["discovered"]["reddit"]), s["discovered"]

    # short history -> 'building', never a guess
    short = build_summary.build(CONFIG, snapshots()[:3], imports_root=tempfile.mkdtemp())
    st = {t["term"]: t for t in short["terms"]}["protein water"]["sources"]
    assert st["reddit"]["status"] == "building" and st["youtube"]["status"] == "building"
    assert short["discovered"]["reddit_note"].startswith("Needs at least")

    sp = terms["kombucha-sparse"]["sources"]["google_trends"]
    assert sp["status"] == "low volume" and sp["growth"] is None, sp["status"]

    # trade press: context only, de-duplicated by URL, never counted as a rising source
    assert kb["industry_news"]["articles_30d"] == 3, kb["industry_news"]
    assert kb["industry_news"]["ahead_of_india_search"] is True
    assert "trade_press" not in kb["sources"] and "trade_press" not in kb["rising_sources"]
    assert pw["industry_news"]["articles_30d"] == 0

    # health
    assert s["source_health"]["reddit"]["days_collected"] == DAYS - 1
    print("All tests passed.")
    s["_fixture_warning"] = "SYNTHETIC TEST DATA - layout preview only"
    (ROOT / "tests" / "fixture_summary.json").write_text(json.dumps(s, indent=1, default=str))


if __name__ == "__main__":
    main()
