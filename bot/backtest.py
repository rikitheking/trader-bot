"""Backtest a bot's strategy on recent 1-minute bars, before letting it trade.

  BOT_HOME=fast   python3 -m bot.backtest --days 3
  BOT_HOME=crypto python3 -m bot.backtest --days 1 --params /tmp/try.json --trades

Replays each 1-minute bar as 4 ticks 15 s apart (open, high/low, low/high, close);
the bar enters ctx["bars"] after its last tick, as live (no peeking at its close),
runs the strategy's decide() on every tick with the same ctx keys as the
executor, sends every order through the guard (death line = death_equity) and
fills it at once: buys at the ask, sells at the bid, with the rules' fees.
Limit orders fill at their limit price with the maker fee if the limit is at
or through the bid (buys) or ask (sells), otherwise they are dropped.

Spreads come from the live quotes at the start (floored at --min-spread-pct).
Stock bars are SIP (every trade, up to 16 minutes ago); orders on a symbol with
no bar in the last 10 minutes are blocked as "stale price". Limits: no queue, no
slippage beyond the spread, no partial fills, ticks are synthetic. Treat results as optimistic, use them to
compare versions, not to promise money.

--per-day (stock bots): every trading day is a new life's first day: $100 at the open,
target +first_pct by the close (ctx["target"]), death at death_equity, raised to
the target minus floor_below_pct once reached, as the guard does; from then on
ctx["target"] is the next milestone (+first_pct x growth), as live. Prints each day
and how many days the bot would have passed. A strategy change should pass more
days than the current version over at least 10 trading days (--days 15).
"""
import argparse
import datetime as dt
import json
import os
import sys
import time

from bot import alpaca, executor, guard


def load_bars(symbols, days):
    key = "sip-%s-%d" % (abs(hash(",".join(sorted(symbols)))) % 10 ** 8, days)
    path = guard.path("state", "cache", "bars-%s.json" % key)
    try:
        if time.time() - os.path.getmtime(path) < 3 * 3600:
            with open(path) as fh:
                return json.load(fh)
    except OSError:
        pass
    # SIP: every stock trade (IEX has one SBIT bar per 10-30 min); free up to 15 min ago
    raw = alpaca.bars(symbols, guard.iso(guard.now_utc() - dt.timedelta(days=days)), feed="sip",
                      end_iso=guard.iso(guard.now_utc() - dt.timedelta(minutes=16)))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = "%s.%d.tmp" % (path, os.getpid())
    with open(tmp, "w") as fh:
        json.dump(raw, fh)
    os.replace(tmp, path)  # atomic: parallel runs never read a half-written cache
    return raw


def session(ts):
    """(market_open, minutes_to_close) for US stocks at a UTC datetime."""
    try:
        from zoneinfo import ZoneInfo
        ny = ts.astimezone(ZoneInfo("America/New_York"))
    except Exception:
        ny = ts - dt.timedelta(hours=5)
    if ny.weekday() >= 5:
        return False, None
    open_t = ny.replace(hour=9, minute=30, second=0, microsecond=0)
    close_t = ny.replace(hour=16, minute=0, second=0, microsecond=0)
    if open_t <= ny < close_t:
        return True, (close_t - ny).total_seconds() / 60.0
    return False, None


def path_of(bar):
    o, h, l, c = bar["o"], bar["h"], bar["l"], bar["c"]
    return [o, h, l, c] if c >= o else [o, l, h, c]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--days", type=float, default=2)
    ap.add_argument("--params", help="a params.json to test instead of the bot's own")
    ap.add_argument("--min-spread-pct", type=float, default=0.01)
    ap.add_argument("--stock-spread-pct", type=float, default=0.01,
                    help="stocks/ETFs use this spread (IEX quotes outside market hours are far too wide)")
    ap.add_argument("--symbols", nargs="*", default=[], help="extra symbols the strategy may trade")
    ap.add_argument("--trades", action="store_true", help="print every round trip")
    ap.add_argument("--per-day", action="store_true", help="each trading day a new life: $100, target by the close")
    ap.add_argument("--target-pct", type=float, help="--per-day target in %% (default: the first milestone, +first_pct)")
    ap.add_argument("--floor-pct", type=float, help="--per-day death line this %% under the day's start, as on a later day "
                                                    "of a life (default: death_equity)")
    args = ap.parse_args(argv)

    rules = guard.RULES
    params = json.load(open(args.params)) if args.params else guard.load("strategy/params.json", {})
    if params.get("crypto") == "all":
        params = dict(params, crypto=[s for s in alpaca.crypto_pairs() if s not in params.get("exclude", [])])
    named = [v for v in params.values() if isinstance(v, str) and v.isupper() and 1 < len(v) <= 10]  # e.g. hold_symbol
    symbols = sorted(set(params.get("stocks", [])) | set(params.get("crypto", [])) | set(args.symbols) | set(named))
    if not symbols:
        print("No symbols in params (stocks / crypto).")
        return 2
    strategy = executor.load_strategy()

    _, live_quotes = executor.latest(symbols)
    spread = {s: (max(args.min_spread_pct, (q[1] / q[0] - 1) * 100) if alpaca.is_crypto(s) else args.stock_spread_pct)
              for s, q in live_quotes.items()}
    for s in symbols:
        spread.setdefault(s, args.stock_spread_pct if not alpaca.is_crypto(s) else 0.1)
    bars = load_bars(symbols, args.days)
    timeline = {}
    for s, rows in bars.items():
        for b in rows:
            timeline.setdefault(b["t"], {})[s] = b
    if not timeline:
        print("No bars for %s in the last %s days." % (", ".join(symbols), args.days))
        return 2

    fee = rules.get("fee_pct_per_order", {})
    maker = rules.get("maker_fee_pct_per_order", fee)
    start = rules["start_equity"]
    cash, pos, memory = start, {}, {}
    hist, ticks, last, last_t = {}, {}, {}, {}
    keep = rules.get("tick_history_seconds", 600)
    trades, blocked, fees_paid, why_blocked = [], 0, 0.0, {}
    worst, peak, max_dd = start, start, 0.0
    daily = {}
    days = []  # --per-day: one record per trading day
    day = None
    m = rules.get("milestones") or {}  # Trend has none since 10 Dec (trailing_death_pct)
    day_target = round(start * (1 + (args.target_pct or m.get("first_pct", 1.0)) / 100.0), 2)
    # as live: once the day's target is reached the guard counts it and the executor's
    # ctx["target"] becomes the next milestone (8 Dec 2026: the backtest kept day_target,
    # so it never saw a strategy that holds on after its target)
    next_target = round(start * (1 + (args.target_pct or m.get("first_pct", 1.0)) * m.get("growth", 1) / 100.0), 2)
    asset_info = lambda s: {"class": "crypto" if alpaca.is_crypto(s) else "us_equity",
                            "tradable": True, "status": "active", "fractionable": True}

    def quote(s):
        m = last[s]
        half = spread.get(s, args.min_spread_pct) / 200.0
        return m * (1 - half), m * (1 + half)

    def view_now():
        positions, value = {}, 0.0
        for s, p in pos.items():
            mv = p["qty"] * last[s]
            positions[s] = {"qty": p["qty"], "market_value": mv, "avg_entry": p["avg"], "cost": p["cost"],
                            "unrealized_pl": mv - p["cost"], "price": last[s]}
            value += mv
        return {"cash": cash, "available": cash, "equity": cash + value, "positions": positions,
                "floor": rules["death_equity"]}

    for t in sorted(timeline):
        t0 = guard.parse(t)
        for s, b in timeline[t].items():
            last_t[s] = t0.timestamp() + 59
        for k in range(4):
            ts = t0 + dt.timedelta(seconds=15 * k)
            now = ts.timestamp()
            for s, b in timeline[t].items():
                last[s] = path_of(b)[k]
                bid, ask = quote(s)
                rows = ticks.setdefault(s, [])
                rows.append([now, last[s], bid, ask])
                while rows and rows[0][0] < now - keep:
                    rows.pop(0)
            market_open, mtc = session(ts)
            if args.per_day:
                if market_open and (day is None or day["date"] != ts.date().isoformat()):
                    cash, pos, memory = start, {}, {}
                    f0 = start * (1 - args.floor_pct / 100.0) if args.floor_pct is not None else rules["death_equity"]
                    day = {"date": ts.date().isoformat(), "floor": f0, "passed": False,
                           "dead": False, "low": start, "high": start, "end": start, "trades": len(trades)}
                    days.append(day)
                if day is None or day["dead"] or not market_open:
                    continue
            view = view_now()
            worst = min(worst, view["equity"])
            peak = max(peak, view["equity"])
            max_dd = max(max_dd, (peak - view["equity"]) / peak * 100)
            daily[ts.date().isoformat()] = view["equity"]
            floor = rules["death_equity"]
            if args.per_day:
                e = view["equity"]
                day["low"], day["high"], day["end"] = min(day["low"], e), max(day["high"], e), e
                if not day["passed"] and e >= day_target:
                    day["passed"] = True
                    day["floor"] = round(day_target * (1 - m.get("floor_below_pct", 0.5) / 100.0), 2)
                floor = day["floor"]
                if e < floor:
                    day["dead"] = True
                    cash, pos = e, {}  # the guard sells everything
                    continue
            if view["equity"] < rules["death_equity"]:
                print("DEAD at %s: equity $%.2f below $%.2f" % (ts.isoformat(), view["equity"], rules["death_equity"]))
                break
            ctx = {"now": ts, "market_open": market_open, "minutes_to_close": mtc,
                   "equity": view["equity"], "cash": cash, "available": cash, "positions": view["positions"],
                   "prices": dict(last), "quotes": {s: quote(s) for s in last}, "bars": hist, "ticks": ticks,
                   "params": params, "rules": rules, "memory": memory, "pending": set(),
                   "floor": floor, "backtest": True,
                   "target": (next_target if day["passed"] else day_target) if args.per_day else None}
            try:
                orders = strategy.decide(ctx) or []
            except Exception as e:
                print("STRATEGY ERROR at %s: %s: %s" % (ts.isoformat(), type(e).__name__, e))
                return 5
            for o in orders:
                s = o.get("symbol", "")
                why = ("no data for %s" % s if s not in last else
                       "stale price for %s" % s if now - last_t.get(s, 0) > 600 else
                       guard.check_order(o, view, asset_info(s), market_open))
                if why:
                    blocked += 1
                    key = why.split(":")[0][:60]
                    why_blocked[key] = why_blocked.get(key, 0) + 1
                    continue
                cls = "crypto" if alpaca.is_crypto(s) else "us_equity"
                bid, ask = quote(s)
                limit = o.get("type") == "limit"
                if o["side"] == "buy":
                    n = min(float(o["notional"]), cash)
                    price = ask
                    if limit:
                        if o["limit_price"] < bid:
                            continue
                        price = min(o["limit_price"], ask)
                    f = (maker if limit else fee).get(cls, 0.0) / 100.0
                    qty = n / price * (1 - f)
                    fees_paid += n * f
                    p = pos.setdefault(s, {"qty": 0.0, "cost": 0.0, "avg": price, "opened": ts})
                    p["qty"] += qty
                    p["cost"] += n
                    p["avg"] = p["cost"] / p["qty"]
                    cash -= n
                else:
                    p = pos.get(s)
                    if not p:
                        continue
                    q = p["qty"] if o.get("qty") == "all" else min(float(o["qty"]), p["qty"])
                    price = bid
                    if limit:
                        if o["limit_price"] > ask:
                            continue
                        price = max(o["limit_price"], bid)
                    f = (maker if limit else fee).get(cls, 0.0) / 100.0
                    proceeds = q * price * (1 - f)
                    fees_paid += q * price * f
                    share = q / p["qty"]
                    cost = p["cost"] * share
                    trades.append({"symbol": s, "opened": p["opened"].isoformat()[:16], "closed": ts.isoformat()[:16],
                                   "pnl": proceeds - cost, "pct": (proceeds / cost - 1) * 100, "reason": o.get("reason", "")})
                    cash += proceeds
                    p["qty"] -= q
                    p["cost"] -= cost
                    if p["qty"] <= 1e-12:
                        pos.pop(s)
        else:
            # the bar joins the history only once it has finished: during its own minute the
            # strategy sees its prices tick by tick, never its close (until 7 Dec 2026 it did)
            for s, b in timeline[t].items():
                hist.setdefault(s, []).append({k: b[k] for k in ("t", "o", "h", "l", "c", "v")})
                hist[s] = hist[s][-params.get("bars_keep", 120):]
            continue
        break

    final = view_now()["equity"]
    wins = [x for x in trades if x["pnl"] > 0]
    losses = [x for x in trades if x["pnl"] <= 0]
    print("Backtest %s | %s | %d symbols | %.1f days of 1-min bars" % (
        guard.HOME or "trend", ", ".join(symbols[:6]) + (" ..." if len(symbols) > 6 else ""), len(symbols), args.days))
    print("start $%.2f -> end $%.2f (%+.2f%%) | worst $%.2f | max drawdown %.2f%%" % (
        start, final, (final / start - 1) * 100, worst, max_dd))
    print("round trips %d | wins %d (%.0f%%) | avg win $%.3f | avg loss $%.3f | fees $%.2f | blocked %d | open at end %d" % (
        len(trades), len(wins), 100.0 * len(wins) / len(trades) if trades else 0,
        sum(x["pnl"] for x in wins) / len(wins) if wins else 0, sum(x["pnl"] for x in losses) / len(losses) if losses else 0,
        fees_paid, blocked, len(pos)))
    if why_blocked:
        print("blocked because: " + "; ".join("%s (%d)" % kv for kv in sorted(why_blocked.items(), key=lambda kv: -kv[1])[:4]))
    print("end of day: " + " | ".join("%s $%.2f" % (d[5:], v) for d, v in sorted(daily.items())))
    if args.per_day and days:
        print("per day (each a new life: $%.2f, target $%.2f by the close):" % (start, day_target))
        for d in days:
            print("  %s %-5s end $%.2f | low $%.2f high $%.2f | %d trades" % (
                d["date"], "DEAD" if d["dead"] else ("PASS" if d["passed"] else "miss"), d["end"], d["low"], d["high"],
                sum(1 for x in trades[d["trades"]:] if x["opened"][:10] == d["date"])))
        ok = sum(1 for d in days if d["passed"] and not d["dead"])
        print("passed %d of %d days | died %d | missed %d" % (
            ok, len(days), sum(1 for d in days if d["dead"]), sum(1 for d in days if not d["passed"] and not d["dead"])))
    if args.trades:
        for x in trades:
            print("  %s %s -> %s %+.3f%% $%+.3f  %s" % (x["symbol"], x["opened"], x["closed"][11:], x["pct"], x["pnl"], x["reason"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
