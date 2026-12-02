"""A quick market view for the strategist.

  python3 -m bot.market SPY QQQ
"""
import datetime as dt
import sys

from bot import alpaca, guard


def ema(values, n):
    k = 2.0 / (n + 1)
    e = values[0]
    for v in values[1:]:
        e = v * k + e * (1 - k)
    return e


def pct(a, b):
    return (a / b - 1) * 100 if a and b else float("nan")


def main(argv=None):
    symbols = [s.upper() for s in (argv if argv is not None else sys.argv[1:])] or ["SPY", "QQQ"]
    clock = alpaca.clock()
    lookback = dt.timedelta(minutes=150) if clock["is_open"] else dt.timedelta(days=5)
    bars = alpaca.bars(symbols, guard.iso(guard.now_utc() - lookback))
    snaps = alpaca.snapshots(symbols)
    print("Market %s | now %s | next close %s | next open %s" % (
        "OPEN" if clock["is_open"] else "closed", clock["timestamp"][:19], clock["next_close"][:16], clock["next_open"][:16]))
    print("%-6s %10s %8s %8s %8s %8s %10s %s" % ("sym", "price", "day%", "15m%", "30m%", "60m%", "range", "EMA5 vs EMA20"))
    for s in symbols:
        snap = snaps.get(s) or {}
        closes = [b["c"] for b in bars.get(s, [])]
        if not closes or not snap.get("latestTrade"):
            print("%-6s no data" % s)
            continue
        last = float(snap["latestTrade"]["p"])
        prev = float((snap.get("prevDailyBar") or {}).get("c") or 0)
        day = snap.get("dailyBar") or {}
        ago = lambda n: closes[-n] if len(closes) >= n else None
        sig = ""
        if len(closes) >= 22:
            f, sl = ema(closes, 5), ema(closes, 20)
            sig = "%s (%.3f%%)" % ("UP" if f > sl else "DOWN", (f / sl - 1) * 100)
        print("%-6s %10.2f %+8.2f %+8.2f %+8.2f %+8.2f %10s %s" % (
            s, last, pct(last, prev), pct(last, ago(15)), pct(last, ago(30)), pct(last, ago(60)),
            "%.2f-%.2f" % (day.get("l", 0), day.get("h", 0)), sig))
    return 0


if __name__ == "__main__":
    sys.exit(main())
