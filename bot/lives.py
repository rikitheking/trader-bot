"""Whole lives of a stock bot under the real milestone rules (owner, 10 Dec 2026).

  python3 -m bot.lives --days 90
  python3 -m bot.lives --days 90 --params /tmp/try.json --each

bot.backtest --per-day asks "does the strategy pass one day?". A life is more: the
target doubles every day ($101, $102, $104, $108 ...) and the death line climbs
after it, so a version that passes most first days can still die on the third.
This replays a new $100 life from the open of every trading day in the window and
follows it until it dies, with the guard's rules:

- milestone k counts the moment equity reaches it, and the death line moves to
  floor_below_pct under it (the ratchet); ctx["target"] is then the next one;
- milestone k is due at the deadline (20:59 UTC) of the life's (k + postponed)-th
  trading day; a period with fewer than min_active_hours of trading (half days, or
  a milestone reached late the day before) postpones it, as live;
- death: equity under the death line, or a due milestone missed.

Ticks, fills, spreads and the guard's order check are those of bot.backtest
(the death line it checks against is the life's). Lives still alive when the bars
end are marked "+" (their count is a minimum). Compare versions by the average
number of milestones per life over the same window; results are optimistic.
"""
import argparse
import datetime as dt
import json
import statistics
import sys

from bot import alpaca, backtest, executor, guard


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--days", type=float, default=90)
    ap.add_argument("--params", help="a params.json to test instead of the bot's own")
    ap.add_argument("--stock-spread-pct", type=float, default=0.01)
    ap.add_argument("--each", action="store_true", help="print every life")
    ap.add_argument("--trail", type=float, help="no milestones: death this %% under the peak (default: the rules' "
                                                "trailing_death_pct, if any)")
    ap.add_argument("--start-every", type=int, default=1, help="a new life every N trading days")
    args = ap.parse_args(argv)

    rules = guard.RULES
    trail = args.trail or rules.get("trailing_death_pct")
    m = {} if trail else (rules.get("milestones") or {})
    if not trail and not m.get("floor_below_pct") and m.get("floor_below_pct") != 0:
        print("No milestones with a ratchet (milestones.floor_below_pct) and no trailing death (--trail).")
        return 2
    params = json.load(open(args.params)) if args.params else guard.load("strategy/params.json", {})
    named = [v for v in params.values() if isinstance(v, str) and v.isupper() and 1 < len(v) <= 10]
    symbols = sorted(set(params.get("stocks", [])) | set(named))
    if not symbols or params.get("crypto"):
        print("Stock bots only (params.stocks, no crypto).")
        return 2
    strategy = executor.load_strategy()
    bars = backtest.load_bars(symbols, args.days)
    timeline = {}
    for s, rows in bars.items():
        for b in rows:
            timeline.setdefault(b["t"], {})[s] = b
    if not timeline:
        print("No bars for %s in the last %s days." % (", ".join(symbols), args.days))
        return 2

    start = rules["start_equity"]
    below = m.get("floor_below_pct", 0.0)
    min_active = (m.get("min_active_hours") or 0) * 3600
    fee = rules.get("fee_pct_per_order", {}).get("us_equity", 0.0) / 100.0
    half = args.stock_spread_pct / 200.0
    keep = rules.get("tick_history_seconds", 600)
    info = {"class": "us_equity", "tradable": True, "status": "active", "fractionable": True}
    need = guard.milestone_required
    last, last_t, hist, ticks = {}, {}, {}, {}
    lives, trading_days = [], []

    def quote(s):
        return last[s] * (1 - half), last[s] * (1 + half)

    def view(L):
        positions, value = {}, 0.0
        for s, p in L["pos"].items():
            mv = p["qty"] * last[s]
            positions[s] = {"qty": p["qty"], "market_value": mv, "avg_entry": p["avg"], "cost": p["cost"],
                            "unrealized_pl": mv - p["cost"], "price": last[s]}
            value += mv
        return {"cash": L["cash"], "available": L["cash"], "equity": L["cash"] + value,
                "positions": positions, "floor": L["floor"]}

    def die(L, when, why):
        L.update(alive=False, died=when.isoformat()[:16], why=why, end=view(L)["equity"])

    def deadline(L, date, eq, when):
        """The guard's check at a trading day's 20:59 UTC deadline."""
        L["elapsed"] += 1
        while L["alive"]:
            k = L["passed"] + 1
            if k + L["postponed"] > L["elapsed"]:
                break
            if L["active"].get(k, 0.0) < min_active:
                L["postponed"] += 1
                L["active"][k] = 0.0
                continue
            if eq >= need(k):
                L["passed"] = k
                L["floor"] = round(need(k) * (1 - below / 100.0), 2)
            else:
                die(L, when, "milestone %d ($%.2f) missed at $%.2f" % (k, need(k), eq))

    def fill(L, o, bid, ask, ts):
        s = o["symbol"]
        if o["side"] == "buy":
            n = min(float(o["notional"]), L["cash"])
            price = ask if o.get("type") != "limit" else min(o["limit_price"], ask)
            if o.get("type") == "limit" and o["limit_price"] < bid:
                return
            qty = n / price * (1 - fee)
            p = L["pos"].setdefault(s, {"qty": 0.0, "cost": 0.0, "avg": price})
            p["qty"] += qty
            p["cost"] += n
            p["avg"] = p["cost"] / p["qty"]
            L["cash"] -= n
        else:
            p = L["pos"].get(s)
            if not p:
                return
            if o.get("type") == "limit" and o["limit_price"] > ask:
                return
            price = bid if o.get("type") != "limit" else max(o["limit_price"], bid)
            q = p["qty"] if o.get("qty") == "all" else min(float(o["qty"]), p["qty"])
            share = q / p["qty"]
            L["cash"] += q * price * (1 - fee)
            L["trades"] += 1
            p["qty"] -= q
            p["cost"] -= p["cost"] * share
            if p["qty"] <= 1e-12:
                L["pos"].pop(s)

    for t in sorted(timeline):
        t0 = guard.parse(t)
        for s in timeline[t]:
            last_t[s] = t0.timestamp() + 59
        for k in range(4):
            ts = t0 + dt.timedelta(seconds=15 * k)
            now = ts.timestamp()
            for s, b in timeline[t].items():
                last[s] = backtest.path_of(b)[k]
                bid, ask = quote(s)
                rows = ticks.setdefault(s, [])
                rows.append([now, last[s], bid, ask])
                while rows and rows[0][0] < now - keep:
                    rows.pop(0)
            if any(s not in last for s in symbols):
                continue
            market_open, mtc = backtest.session(ts)
            date = ts.date().isoformat()
            due = ts.replace(hour=20, minute=59, second=0, microsecond=0)
            for L in ([] if trail else lives):  # deadlines first: at 20:59 the ORB still holds (sells next tick)
                if L["alive"] and L["days"] and L["days"][-1] not in L["checked"] and ts >= due \
                        and L["days"][-1] == date:
                    L["checked"].add(date)
                    deadline(L, date, view(L)["equity"], ts)
                elif L["alive"] and L["days"] and L["days"][-1] != date and L["days"][-1] not in L["checked"]:
                    L["checked"].add(L["days"][-1])  # no tick at 20:59 that day: the last one before it
                    deadline(L, L["days"][-1], view(L)["equity"], ts)
            if not market_open:
                continue
            if not trading_days or trading_days[-1] != date:
                trading_days.append(date)
            if (len(trading_days) - 1) % args.start_every == 0 and (not lives or lives[-1]["born"] != date):
                lives.append({"born": date, "alive": True, "cash": start, "pos": {}, "memory": {}, "passed": 0,
                              "floor": rules["death_equity"], "postponed": 0, "elapsed": 0, "active": {},
                              "days": [], "checked": set(), "trades": 0, "peak": start})
            for L in lives:
                if not L["alive"]:
                    continue
                if not L["days"] or L["days"][-1] != date:
                    L["days"].append(date)
                L["active"][L["passed"] + 1] = L["active"].get(L["passed"] + 1, 0.0) + 15
                v = view(L)
                eq = v["equity"]
                L["peak"] = max(L["peak"], eq)
                if trail:  # the guard: the death line trails the peak, never under death_equity
                    L["floor"] = v["floor"] = max(L["floor"], round(L["peak"] * (1 - trail / 100.0), 2))
                while not trail and eq >= need(L["passed"] + 1):  # the ratchet
                    L["passed"] += 1
                    L["floor"] = round(need(L["passed"]) * (1 - below / 100.0), 2)
                    v["floor"] = L["floor"]
                if eq < L["floor"]:
                    die(L, ts, "equity $%.2f under the death line $%.2f" % (eq, L["floor"]))
                    continue
                ctx = {"now": ts, "market_open": True, "minutes_to_close": mtc, "equity": eq, "cash": L["cash"],
                       "available": L["cash"], "positions": v["positions"], "prices": dict(last),
                       "quotes": {s: quote(s) for s in last}, "bars": hist, "ticks": ticks, "params": params,
                       "rules": rules, "memory": L["memory"], "pending": set(), "floor": L["floor"],
                       "backtest": True, "target": None if trail else need(L["passed"] + 1)}
                try:
                    orders = strategy.decide(ctx) or []
                except Exception as e:
                    print("STRATEGY ERROR at %s: %s: %s" % (ts.isoformat(), type(e).__name__, e))
                    return 5
                for o in orders:
                    s = o.get("symbol", "")
                    if s not in last or now - last_t.get(s, 0) > 600:
                        continue
                    if guard.check_order(o, view(L), info, True):
                        continue
                    fill(L, o, *quote(s), ts)
        for s, b in timeline[t].items():
            hist.setdefault(s, []).append({k: b[k] for k in ("t", "o", "h", "l", "c", "v")})
            hist[s] = hist[s][-params.get("bars_keep", 120):]

    if not lives:
        print("No trading day in the window.")
        return 2
    for L in lives:
        L.setdefault("end", view(L)["equity"])
    done = [L for L in lives if not L["alive"]]
    counts = [L["passed"] for L in lives]
    print("Lives %s | %s | %d lives from %s to %s (one every %d trading days) | %s" % (
        guard.HOME or "trend", args.params or "strategy/params.json", len(lives), lives[0]["born"], lives[-1]["born"],
        args.start_every, "death %.0f%% under the peak" % trail if trail else "milestones"))
    if args.each:
        for L in lives:
            print("  %s %d%s milestones | %d days | %d trades | peak $%.2f end $%.2f | %s" % (
                L["born"], L["passed"], "" if not L["alive"] else "+", len(L["days"]), L["trades"],
                L["peak"], L["end"], L.get("why", "alive at the end of the bars")))
    if trail:
        ends = [L["end"] for L in lives]
        per20 = [(L["end"] / start) ** (20.0 / max(1, len(L["days"]))) * 100 - 100 for L in lives if len(L["days"]) >= 10]
        print("end: mean $%.2f | median $%.2f | best $%.2f | worst $%.2f | deaths %d of %d | mean days %.1f" % (
            statistics.mean(ends), statistics.median(ends), max(ends), min(ends), len(done), len(lives),
            statistics.mean(len(L["days"]) for L in lives)))
        if per20:
            print("per 20 trading days (lives of 10+ days): median %+.1f%% | mean %+.1f%%" % (
                statistics.median(per20), statistics.mean(per20)))
        return 0
    dist = {}
    for c in counts:
        dist[c] = dist.get(c, 0) + 1
    print("milestones per life: mean %.2f | median %s | best %d | %s" % (
        statistics.mean(counts), statistics.median(counts), max(counts),
        " ".join("%d:%d" % kv for kv in sorted(dist.items()))))
    print("reached $%.0f (#3) in %d of %d lives, $%.0f (#4) in %d | days lived: mean %.1f (finished lives) | "
          "alive at the end %d" % (need(3), sum(c >= 3 for c in counts), len(lives), need(4), sum(c >= 4 for c in counts),
                                   statistics.mean(len(L["days"]) for L in done) if done else 0,
                                   len(lives) - len(done)))
    why = {}
    for L in done:
        key = "missed" if "missed" in L["why"] else "death line"
        why[key] = why.get(key, 0) + 1
    print("deaths: " + ", ".join("%s %d" % kv for kv in sorted(why.items())))
    return 0


if __name__ == "__main__":
    sys.exit(main())
