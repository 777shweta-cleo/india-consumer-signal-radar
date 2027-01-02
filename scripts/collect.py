"""Daily run: collect every source, save a raw snapshot, then rebuild the summary.

Usage:  python scripts/collect.py            (all sources)
        python scripts/collect.py --only youtube reddit
"""
import argparse
import json
import sys
import traceback
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

from collectors import google_trends, reddit, trade_press, youtube  # noqa: E402
import build_summary  # noqa: E402

IST = timezone(timedelta(hours=5, minutes=30))
SOURCES = {"google_trends": google_trends.collect, "reddit": reddit.collect, "youtube": youtube.collect,
           "trade_press": trade_press.collect}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--only", nargs="*", choices=list(SOURCES))
    args = parser.parse_args()

    config = json.loads((ROOT / "config" / "watchlist.json").read_text(encoding="utf-8"))
    now = datetime.now(IST)
    raw_path = ROOT / "data" / "raw" / f"{now:%Y-%m-%d}.json"
    raw_path.parent.mkdir(parents=True, exist_ok=True)

    snapshot = {"date": f"{now:%Y-%m-%d}", "collected_at": now.isoformat(timespec="seconds"), "sources": {}}
    if raw_path.exists():  # a second run on the same day keeps earlier successful sources
        snapshot["sources"] = json.loads(raw_path.read_text(encoding="utf-8")).get("sources", {})

    for name, fn in SOURCES.items():
        if args.only and name not in args.only:
            continue
        print(f"Collecting {name} ...", flush=True)
        try:
            result = fn(config)
        except Exception as exc:  # noqa: BLE001
            traceback.print_exc()
            result = {"status": "error", "message": f"Collector crashed: {exc}"}
        previous = snapshot["sources"].get(name)
        if previous and previous.get("status") in ("ok", "partial") and result.get("status") in ("error", "skipped"):
            print(f"  {name}: kept earlier successful run from today ({result.get('message')})")
            continue
        snapshot["sources"][name] = result
        print(f"  {name}: {result.get('status')} - {result.get('message')}")

    raw_path.write_text(json.dumps(snapshot, indent=1, ensure_ascii=False), encoding="utf-8")
    build_summary.main()


if __name__ == "__main__":
    main()
