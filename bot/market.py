"""A quick market view for the strategist, stocks and crypto.

  python3 -m bot.market SPY QQQ BTC/USD ETH/USD
"""
import sys

from bot import alpaca, executor


def ema(values, n):
    k = 2.0 / (n + 1)
    e = values[0]
    for v in values[1:]:
        e = v * k + e * (1 - k)
    return e


def pct(a, b):
    return (a / b - 1) * 100 if a and b else float("nan")


def main(argv=None):
    symbols = [s.upper() for s in (argv if argv is not None else sys.argv[1:])] or ["SPY", "QQQ", "BTC/USD", "ETH/USD"]
    clock = alpaca.clock()
    bars, prices, quotes = executor.market_data(symbols, clock["is_open"])
    snaps = alpaca.snapshots(symbols)
    print("Stocks %s | now %s UTC-5 | next open %s | next close %s" % (
        "OPEN" if clock["is_open"] else "closed", clock["timestamp"][:19], clock["next_open"][:16], clock["next_close"][:16]))
    print("%-8s %12s %8s %8s %8s %8s %8s  %s" % ("sym", "price", "day%", "15m%", "30m%", "60m%", "spread%", "EMA5 vs EMA20 (1-min)"))
    for s in symbols:
        closes = [b["c"] for b in bars.get(s, [])]
        last = prices.get(s)
        if not closes or not last:
            print("%-8s no data" % s)
            continue
        snap = snaps.get(s) or {}
        prev = float((snap.get("prevDailyBar") or {}).get("c") or 0)
        ago = lambda n: closes[-n] if len(closes) >= n else None
        bid, ask = quotes.get(s, (0, 0))
        spread = (ask / bid - 1) * 100 if bid else float("nan")
        sig = ""
        if len(closes) >= 22:
            f, sl = ema(closes, 5), ema(closes, 20)
            sig = "%s (%.3f%%)" % ("UP" if f > sl else "DOWN", (f / sl - 1) * 100)
        print("%-8s %12.4f %+8.2f %+8.2f %+8.2f %+8.2f %8.3f  %s" % (
            s, last, pct(last, prev), pct(last, ago(15)), pct(last, ago(30)), pct(last, ago(60)), spread, sig))
    return 0


if __name__ == "__main__":
    sys.exit(main())
