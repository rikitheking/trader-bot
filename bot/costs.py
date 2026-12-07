"""What the bot's fills really cost: spread and slippage per symbol (owner, 7 Dec 2026).

  BOT_HOME=crypto python3 -m bot.costs              # today and yesterday
  BOT_HOME=fast   python3 -m bot.costs --days 5

Reads the executor's order lines from logs/ (each carries the bid and ask when it
went out, from 7 Dec 2026 on), looks up every order's fill on Alpaca and compares
the fill price with the middle of that quote: a buy above the middle, or a sell
below it, is a cost. Crypto also pays the fee (rules fee_pct_per_order, or the
maker fee for limit orders). Older lines without a quote are counted as fills
without a cost estimate.

Use it at the start of a session: a symbol whose round trip costs more than the
move the strategy expects to catch is not worth trading.
"""
import argparse
import datetime as dt
import json
import sys

from bot import alpaca, guard


def order_lines(days):
    out = []
    today = guard.now_utc().date()
    for k in range(days - 1, -1, -1):
        p = guard.path("logs", (today - dt.timedelta(days=k)).isoformat() + ".jsonl")
        try:
            with open(p, encoding="utf-8") as fh:
                for line in fh:
                    if '"type":"order"' in line:
                        try:
                            out.append(json.loads(line))
                        except ValueError:
                            pass
        except FileNotFoundError:
            pass
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--days", type=int, default=2, help="log days to read, today included")
    ap.add_argument("--max", type=int, default=150, help="most recent orders to look up")
    args = ap.parse_args(argv)
    lines = [x for x in order_lines(args.days) if x.get("id")][-args.max:]
    if not lines:
        print("No orders in the last %d day(s)." % args.days)
        return 0
    fee = guard.RULES.get("fee_pct_per_order", {})
    maker = guard.RULES.get("maker_fee_pct_per_order", fee)
    per = {}
    unfilled = 0
    for x in lines:
        try:
            o = alpaca.order(x["id"])
        except alpaca.AlpacaError:
            continue
        qty, price = float(o.get("filled_qty") or 0), float(o.get("filled_avg_price") or 0)
        if not qty or not price:
            unfilled += 1
            continue
        s = x["symbol"]
        cls = "crypto" if alpaca.is_crypto(s) else "us_equity"
        value = qty * price
        r = per.setdefault(s, {"n": 0, "value": 0.0, "slip": 0.0, "quoted": 0.0, "fee": 0.0, "limit": 0})
        r["n"] += 1
        r["value"] += value
        lim = o.get("type") == "limit"
        r["limit"] += lim
        r["fee"] += value * (maker if lim else fee).get(cls, 0.0) / 100.0
        if x.get("bid") and x.get("ask"):
            mid = (x["bid"] + x["ask"]) / 2.0
            cost = (price - mid) if x["side"] == "buy" else (mid - price)
            r["slip"] += cost * qty
            r["quoted"] += value
    print("Fills over %d day(s): %d orders looked up, %d not filled (expired limits, cancelled)" % (
        args.days, len(lines), unfilled))
    print("%-9s %5s %9s %8s %12s %8s %9s" % ("symbol", "fills", "traded", "limits", "vs mid", "fees", "per fill"))
    tot = 0.0
    for s, r in sorted(per.items(), key=lambda kv: -(kv[1]["slip"] + kv[1]["fee"])):
        pct = r["slip"] / r["quoted"] * 100 if r["quoted"] else None
        cost = r["slip"] + r["fee"]
        tot += cost
        print("%-9s %5d %9.2f %8d %12s %8.3f %9s" % (
            s, r["n"], r["value"], r["limit"],
            ("$%.3f %+.3f%%" % (r["slip"], pct)) if pct is not None else "n/a",
            r["fee"], "%.3f%%" % ((cost / r["value"]) * 100) if r["value"] else "-"))
    print("Total cost of spread, slippage and fees: $%.3f (a round trip pays it twice)." % tot)
    return 0


if __name__ == "__main__":
    sys.exit(main())
