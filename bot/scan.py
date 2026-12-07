"""Stocks in play today: what a day trader looks at before the open (owner, 7 Dec 2026).

  python3 -m bot.scan                 # top candidates
  python3 -m bot.scan --top 15 --min-price 10

Takes Alpaca's movers (biggest % gainers and losers) and most active stocks, keeps
the liquid ones (price >= --min-price, average daily dollar volume >= --min-dollar-vol
over 20 days) and prints per symbol: price, change vs yesterday's close (the gap
before the open), today's volume so far against its 20-day average (relative volume; the full
volume is 16 minutes delayed on the free plan), the
daily ATR in % (how far it usually moves in a day) and the levels a plan needs:
yesterday's high, low and close.

Stocks in play move on news: check the headlines before writing a plan, e.g.
python3 ~/.claude/skills/trader-news/news.py --tickers NVDA AMD --hours 24 --dry-run
"""
import argparse
import datetime as dt
import sys

from bot import alpaca, guard, indicators as ind


def daily(symbols, days=40):
    start = guard.iso(guard.now_utc() - dt.timedelta(days=days))
    return alpaca.bars(symbols, start, timeframe="1Day", feed="sip",
                       end_iso=guard.iso(guard.now_utc() - dt.timedelta(minutes=16)))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--top", type=int, default=12)
    ap.add_argument("--min-price", type=float, default=5.0)
    ap.add_argument("--min-dollar-vol", type=float, default=50e6, help="20-day average $ volume")
    ap.add_argument("--extra", nargs="*", default=[], help="symbols to include anyway (e.g. QQQ SPY)")
    args = ap.parse_args(argv)

    movers = alpaca._call("GET", alpaca.DATA, "/v1beta1/screener/stocks/movers", {"top": 50}) or {}
    actives = alpaca._call("GET", alpaca.DATA, "/v1beta1/screener/stocks/most-actives",
                           {"by": "volume", "top": 50}) or {}
    cand = {}
    for side in ("gainers", "losers"):
        for m in movers.get(side, []):
            if m.get("price", 0) >= args.min_price:
                cand[m["symbol"]] = side
    for a in actives.get("most_actives", []):
        cand.setdefault(a["symbol"], "active")
    for s in args.extra:
        cand.setdefault(s, "extra")
    syms = [s for s in cand if guard.TICKER.match(s)]
    if not syms:
        print("No candidates.")
        return 0
    bars = {}
    for i in range(0, len(syms), 50):
        bars.update(daily(syms[i:i + 50]))
    snaps = alpaca.snapshots(syms)
    rows = []
    today_ny = ind._ny(guard.iso(guard.now_utc())).date()
    for s in syms:
        d = bars.get(s, [])
        # SIP daily bars (16 min delayed): today's partial bar, if the session started, is the last one
        today = d[-1] if d and ind._ny(d[-1]["t"]).date() == today_ny else None
        hist = d[:-1] if today else d
        if len(hist) < 15:
            continue
        last20 = hist[-20:]
        dvol = sum(b["c"] * b["v"] for b in last20) / len(last20)
        snap = snaps.get(s) or {}
        price = float((snap.get("latestTrade") or {}).get("p") or d[-1]["c"])
        if price < args.min_price or dvol < args.min_dollar_vol:
            continue
        prev = hist[-1]
        tr = [max(b["h"] - b["l"], abs(b["h"] - p["c"]), abs(b["l"] - p["c"])) for p, b in zip(hist[-15:-1], hist[-14:])]
        atr_pct = sum(tr) / len(tr) / prev["c"] * 100
        avg_v = sum(b["v"] for b in last20) / len(last20)
        rvol = today["v"] / avg_v if today and avg_v else None
        rows.append((abs(price / prev["c"] - 1), s, cand[s], price, (price / prev["c"] - 1) * 100, rvol, atr_pct,
                     prev["h"], prev["l"], prev["c"], dvol))
    rows.sort(reverse=True)
    print("%-6s %-7s %9s %7s %6s %6s %9s %9s %9s %8s" % (
        "symbol", "list", "price", "chg%", "rvol*", "ATR%", "prev H", "prev L", "prev C", "$vol20d"))
    for r in rows[:args.top]:
        _, s, kind, price, chg, rvol, atr_pct, ph, pl, pc, dvol = r
        print("%-6s %-7s %9.2f %+7.2f %6s %6.2f %9.2f %9.2f %9.2f %7.0fM" % (
            s, kind, price, chg, "%.2f" % rvol if rvol is not None else "-", atr_pct, ph, pl, pc, dvol / 1e6))
    print("* rvol: today's volume so far (16 min delayed) / 20-day average; '-' before the open.")
    print("  Before the open chg% is the premarket gap against yesterday's close; prev H/L/C are yesterday's.")
    print("Next: headlines for the top names, then `python3 -m bot.chart --symbols A B C --tf 5` and a plan.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
