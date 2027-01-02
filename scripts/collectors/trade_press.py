"""Industry (trade press) headlines from public RSS feeds.

Stores only each article's headline, date, link and which watchlist terms it mentions.
The article text is read for matching and never saved, because these sites copyright their
content. Feeds whose robots.txt blocks automated access are not used.

This is global industry coverage, not Indian consumer demand, so the summary keeps it out
of the 'rising' score and shows it as context only.
"""
import html
import re
import time
import urllib.parse
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime

import requests

from textutil import contains_term

USER_AGENT = "ConsumerSignalRadar/3.0 (+https://github.com/777shweta-cleo/india-consumer-signal-radar)"
_TAGS = re.compile(r"<[^>]+>")


def clean_url(url):
    """Drop tracking parameters (utm_*) so the same article isn't counted twice."""
    parts = urllib.parse.urlsplit(url.strip())
    query = [(k, v) for k, v in urllib.parse.parse_qsl(parts.query) if not k.lower().startswith("utm_")]
    return urllib.parse.urlunsplit((parts.scheme, parts.netloc, parts.path, urllib.parse.urlencode(query), ""))


def parse_feed(xml_bytes):
    root = ET.fromstring(xml_bytes)
    items = []
    for item in root.iter("item"):
        title = html.unescape((item.findtext("title") or "").strip())
        link = (item.findtext("link") or "").strip()
        desc = html.unescape(_TAGS.sub(" ", item.findtext("description") or ""))
        published = None
        raw_date = item.findtext("pubDate")
        if raw_date:
            try:
                published = parsedate_to_datetime(raw_date).date().isoformat()
            except (TypeError, ValueError):
                published = None
        if title and link:
            items.append({"title": title, "link": link, "description": desc, "published": published})
    return items


def collect(config):
    feeds = config.get("trade_press", {}).get("feeds", [])
    if not feeds:
        return {"status": "skipped", "message": "No trade press feeds configured.", "articles": []}
    terms = [t for spec in config["categories"].values() for t in spec.get("terms", [])]

    articles, errors = [], []
    for feed in feeds:
        try:
            resp = requests.get(feed["url"], headers={"User-Agent": USER_AGENT}, timeout=20)
            resp.raise_for_status()
            for it in parse_feed(resp.content):
                text = f"{it['title']} {it['description']}"
                articles.append({
                    "url": clean_url(it["link"]),
                    "publication": feed["name"],
                    "title": it["title"][:250],
                    "published": it["published"],
                    "terms": [t for t in terms if contains_term(text, t)],
                })
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{feed['name']}: {exc}")
        time.sleep(1)

    if errors and len(errors) == len(feeds):
        return {"status": "error", "message": "All feeds failed. " + errors[0], "articles": []}
    matched = sum(1 for a in articles if a["terms"])
    message = f"{len(articles)} headlines from {len(feeds) - len(errors)} feeds; {matched} mention a watchlist term."
    if errors:
        message += " Failed: " + "; ".join(errors)
    return {"status": "partial" if errors else "ok", "message": message, "articles": articles}
