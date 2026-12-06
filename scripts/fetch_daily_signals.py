import json
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone, timedelta
from pathlib import Path

DATA_PATH = Path("data/daily_trends.json")
USER_AGENT = "IndiaConsumerSignalRadar/2.0 (Educational Trend Tracker)"

SUBREDDITS = ["IndianSkincareAddicts", "Fitness_India", "indiasocial"]

KEYWORD_MAP = {
    "sparkling-protein-water": ["clear protein", "protein water", "whey isolate"],
    "spicule-microneedling-serums": ["spicule", "reedle", "microneedling serum"],
    "protein-desi-namkeen": ["protein makhana", "protein namkeen", "high protein snack"],
    "kokum-jamun-metabolic-tonics": ["kokum", "jamun", "apple cider vinegar"],
    "sub500g-qcomm-trial-packs": ["mini serum", "trial pack", "blinkit skincare"],
    "rosemary-redensyl-scalp-mist": ["rosemary", "redensyl", "hair growth serum"],
    "hocl-humid-climate-mist": ["hypochlorous", "hocl", "face mist"],
    "fermented-rice-kachnar-ampoules": ["rice water", "fermented rice", "ampoule"],
    "l-theanine-lions-mane-chai-rtd": ["l-theanine", "lions mane", "matcha"],
    "dissolvable-oral-sleep-strips": ["melatonin", "magnesium", "sleep strips"],
    "hing-cumin-amla-gut-shots": ["probiotic", "bloating", "gut health"],
    "sal-leaf-bakuchiol-sun-serums": ["bakuchiol", "tinted sunscreen", "retinol"],
}


def fetch_google_trends_india():
    url = "https://trends.google.com/trending/rss?geo=IN"
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    titles = []
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            root = ET.fromstring(resp.read())
            for item in root.findall(".//item/title"):
                if item.text:
                    titles.append(item.text.lower())
    except Exception as exc:
        print(f"Google Trends RSS skipped: {exc}")
    return titles


def count_reddit_mentions(keywords):
    total_hits = 0
    for kw in keywords:
        q = urllib.parse.quote(kw)
        sub_filter = "+".join(SUBREDDITS)
        url = f"https://www.reddit.com/r/{sub_filter}/search.json?q={q}&restrict_sr=1&t=day&limit=25"
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        try:
            with urllib.request.urlopen(req, timeout=12) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                posts = data.get("data", {}).get("children", [])
                total_hits += sum(1 + p.get("data", {}).get("num_comments", 0) for p in posts)
        except Exception:
            continue
    return total_hits


def main():
    if not DATA_PATH.exists():
        raise FileNotFoundError("data/daily_trends.json not found.")

    payload = json.loads(DATA_PATH.read_text(encoding="utf-8"))
    signals = payload.get("signals", [])
    google_titles = fetch_google_trends_india()

    ist = timezone(timedelta(hours=5, minutes=30))
    today_str = datetime.now(ist).strftime("%Y-%m-%d")

    for sig in signals:
        sig_id = sig.get("id", "")
        keywords = KEYWORD_MAP.get(sig_id, [sig.get("title", "").split()[0].lower()])
        reddit_score = count_reddit_mentions(keywords)
        search_bonus = sum(250 for t in google_titles if any(k in t for k in keywords))

        prev_mentions = int(sig.get("dailyMentions", 6000))
        delta = max(60, min(420, (reddit_score * 18) + search_bonus + 95))
        new_mentions = prev_mentions + delta

        sig["dailyMentions"] = new_mentions
        series = sig.get("dailySeries14d", [prev_mentions] * 14)
        sig["dailySeries14d"] = (series[1:] + [new_mentions])[-14:]

        baseline = max(1, sig["dailySeries14d"][0])
        sig["velocity14d"] = round(((new_mentions - baseline) / baseline) * 100)

    payload["lastUpdated"] = today_str
    DATA_PATH.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Updated {len(signals)} signals for {today_str}")


if __name__ == "__main__":
    main()
