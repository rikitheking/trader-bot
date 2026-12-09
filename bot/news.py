"""Headlines for a few tickers, newest first (owner, 9 Dec 2026).

  python3 -m bot.news --tickers NVDA IBIT --hours 24

Yahoo Finance headline RSS (feeds.finance.yahoo.com), one request per ticker,
standard library only, nothing saved. It is in the repository because the
strategist sessions do not have ~/.claude/skills/trader-news (9 Dec: the Profi
session could not check any gap for news, and rule 1 needs news). Every bot
environment that uses it must allow feeds.finance.yahoo.com.

A headline is a lead, not a fact: say in the plan's `why` what the news is.
"""
import argparse
import datetime as dt
import email.utils
import sys
import urllib.request
import xml.etree.ElementTree as ET

URL = "https://feeds.finance.yahoo.com/rss/2.0/headline?s=%s&region=US&lang=en-US"
UA = "Mozilla/5.0 (compatible; trader-bot/1.0)"


def headlines(ticker, hours=24, timeout=20):
    """[(time UTC, title, link)] for one ticker within the last `hours`, newest first."""
    req = urllib.request.Request(URL % ticker, headers={"User-Agent": UA})
    root = ET.fromstring(urllib.request.urlopen(req, timeout=timeout).read())
    since = dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=hours)
    out = []
    for it in root.iter("item"):
        try:
            when = email.utils.parsedate_to_datetime(it.findtext("pubDate") or "")
        except (TypeError, ValueError):
            continue
        if when.tzinfo is None:
            when = when.replace(tzinfo=dt.timezone.utc)
        when = when.astimezone(dt.timezone.utc)
        if when >= since:
            out.append((when, (it.findtext("title") or "").strip(), (it.findtext("link") or "").strip()))
    return sorted(out, reverse=True)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--tickers", nargs="+", required=True)
    ap.add_argument("--hours", type=float, default=24)
    ap.add_argument("--max", type=int, default=5, help="headlines per ticker")
    ap.add_argument("--links", action="store_true")
    args = ap.parse_args(argv)
    failed = 0
    for t in args.tickers:
        t = t.upper()
        try:
            rows = headlines(t, args.hours)
        except Exception as e:  # one bad ticker or a refused host must not hide the others
            print("%s: could not read headlines (%s: %s)" % (t, type(e).__name__, e))
            failed += 1
            continue
        print("%s: %d headline(s) in %gh" % (t, len(rows), args.hours))
        for when, title, link in rows[:args.max]:
            print("  %s  %s%s" % (when.strftime("%m-%d %H:%M"), title, ("\n      " + link) if args.links else ""))
    return 1 if failed == len(args.tickers) else 0


if __name__ == "__main__":
    sys.exit(main())
