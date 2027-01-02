"""Google Trends via pytrends (an unofficial client).

Two jobs:
1. Interest over the last 3 months for each watchlist term (one term per request, so each
   term's series is scaled to its own peak and growth ratios are meaningful).
2. 'Rising' related searches for each discovery seed over the last month. These are the
   genuinely NEW terms the dashboard surfaces for investigation.

Google rate-limits this endpoint. Failures are recorded, never hidden.
"""
import time
import urllib.parse

PAUSE_SECONDS = 6


def _client():
    from pytrends.request import TrendReq
    # retries=0: pytrends builds urllib3 Retry with a removed argument (method_whitelist) when retries > 0.
    # Rate-limit retries are handled by _with_retry below instead.
    return TrendReq(hl="en-IN", tz=330, timeout=(10, 30), retries=0, backoff_factor=0)


def _with_retry(fn):
    try:
        return fn()
    except Exception as exc:  # noqa: BLE001 - pytrends raises many types
        if "429" in str(exc) or "TooManyRequests" in type(exc).__name__:
            time.sleep(60)
            return fn()
        raise


def trends_url(term, geo, timeframe="today 3-m"):
    return "https://trends.google.com/trends/explore?" + urllib.parse.urlencode(
        {"date": timeframe, "geo": geo, "q": term})


def collect(config):
    geo = config.get("geo", "IN")
    result = {"status": "ok", "message": "", "interest": [], "rising": [], "errors": []}
    try:
        client = _client()
    except Exception as exc:  # noqa: BLE001
        return {"status": "error", "message": f"pytrends unavailable: {exc}", "interest": [], "rising": [], "errors": []}

    attempts = 0
    for category, spec in config["categories"].items():
        for term in spec.get("terms", []):
            attempts += 1
            try:
                def run(term=term):
                    client.build_payload([term], geo=geo, timeframe="today 3-m")
                    return client.interest_over_time()
                df = _with_retry(run)
                if df is None or df.empty or term not in df:
                    result["interest"].append({"term": term, "category": category, "series": [],
                                               "url": trends_url(term, geo), "note": "no data returned"})
                else:
                    series = [[idx.strftime("%Y-%m-%d"), int(v)] for idx, v in df[term].items()]
                    partial = bool(df["isPartial"].iloc[-1]) if "isPartial" in df else False
                    result["interest"].append({"term": term, "category": category, "series": series,
                                               "last_point_partial": partial, "url": trends_url(term, geo)})
            except Exception as exc:  # noqa: BLE001
                result["errors"].append(f"interest '{term}': {exc}")
            time.sleep(PAUSE_SECONDS)

        for seed in spec.get("discovery_seeds", []):
            attempts += 1
            try:
                def run(seed=seed):
                    client.build_payload([seed], geo=geo, timeframe="today 1-m")
                    return client.related_queries()
                related = _with_retry(run)
                rising = (related or {}).get(seed, {}).get("rising")
                if rising is not None and not rising.empty:
                    for _, row in rising.iterrows():
                        query = str(row["query"]).strip().lower()
                        result["rising"].append({
                            "term": query, "category": category, "seed": seed,
                            "value": int(row["value"]),
                            "url": trends_url(query, geo, "today 1-m"),
                        })
            except Exception as exc:  # noqa: BLE001
                result["errors"].append(f"rising '{seed}': {exc}")
            time.sleep(PAUSE_SECONDS)

    failed = len(result["errors"])
    if failed and failed >= attempts:
        result["status"] = "error"
        result["message"] = f"All {attempts} Google Trends requests failed. First error: {result['errors'][0]}"
    elif failed:
        result["status"] = "partial"
        result["message"] = f"{failed} of {attempts} requests failed (often rate limiting)."
    else:
        result["message"] = f"{attempts} requests succeeded."
    return result
