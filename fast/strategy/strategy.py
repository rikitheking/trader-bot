"""The FAST bot's strategy: scalping liquid ETFs on per-second prices.

The fast strategist (Claude) may rewrite this file and fast/strategy/params.json.
The guard checks every order it returns, so a bad idea here can lose money but
cannot break the rules of the game.

decide(ctx) returns a list of orders, like the first bot's:
    {"symbol": "SPY", "side": "buy",  "notional": 95.0, "reason": "..."}
    {"symbol": "SPY", "side": "sell", "qty": "all",     "reason": "..."}

ctx is the first bot's ctx (now, market_open, minutes_to_close, equity, cash,
positions, prices, quotes, bars, params, rules, memory, pending) plus:
    ticks   {sym: [[unix_time, last_trade, bid, ask], ...]} one row per tick
            (about 1 per second), oldest first, the last ~10 minutes

Version 1 (baseline, written before the first trade): one position at a time,
stocks only while the market is open. Buy when the mid price rose at least
entry_mom_pct over the last entry_lookback_s seconds and is also up over
trend_lookback_s seconds, with a tight spread. Sell on take-profit, stop-loss,
a momentum reversal or after max_hold_s seconds. Wait cooldown_s before the
same symbol again. Out of everything a few minutes before the close.
"""


def px(row):
    _, last, bid, ask = row
    return (bid + ask) / 2.0 if bid and ask else last


def momentum(rows, seconds, now):
    """Percent change of the mid price over the last `seconds`, or None without enough history."""
    if not rows:
        return None
    target = now - seconds
    past = None
    for row in reversed(rows):
        if row[0] <= target:
            past = px(row)
            break
    if not past:
        return None
    return (px(rows[-1]) / past - 1) * 100


def decide(ctx):
    if ctx["params"].get("mode") == "orb":  # opening range breakout (owner, 7 Dec 2026): bot/orb.py
        from bot import orb
        return orb.decide(ctx)
    p = ctx["params"]
    mem = ctx["memory"]
    now = ctx["now"].timestamp()
    cooldown = mem.setdefault("cooldown_until", {})
    entered = mem.setdefault("entered_at", {})
    ticks = ctx.get("ticks", {})
    if p.get("mode") == "flat":
        return [{"symbol": s, "side": "sell", "qty": "all", "reason": "mode flat"} for s in ctx["positions"]]

    mtc = ctx["minutes_to_close"]
    closing = ctx["market_open"] and mtc is not None and mtc <= p.get("flat_before_close_min", 3)

    orders = []
    for s, pos in ctx["positions"].items():
        if "/" not in s and not ctx["market_open"]:
            continue  # stocks cannot be sold while the market is closed
        price = ctx["prices"].get(s) or pos["price"]
        pnl = (price / pos["avg_entry"] - 1) * 100 if pos["avg_entry"] else 0.0
        held = now - entered.get(s, now - 3600)
        mom = momentum(ticks.get(s, []), p.get("exit_lookback_s", 15), now)
        why = None
        eq = ctx["equity"]
        if closing:
            why = "out before the close (%.3f%%)" % pnl
        elif p.get("challenge_mode") and eq >= p.get("target_equity", 201.0):
            why = "challenge target: equity $%.2f (%.3f%%)" % (eq, pnl)
        elif p.get("challenge_mode") and eq <= p.get("stop_equity", 83.0):
            why = "challenge stop: equity $%.2f (%.3f%%)" % (eq, pnl)
        elif p.get("challenge_mode") and s not in p.get("stocks", []):
            why = "challenge: clear %s for the all-in shot (%.3f%%)" % (s, pnl)
        elif p.get("challenge_mode"):
            why = None  # all-in shot: only the equity target or the equity stop end it
        elif closing:
            why = "out before the close (%.3f%%)" % pnl
        elif pnl >= p.get("take_profit_pct", 0.08):
            why = "take-profit %.3f%%" % pnl
        elif pnl <= -p.get("stop_loss_pct", 0.06):
            why = "stop-loss %.3f%%" % pnl
        elif held >= p.get("max_hold_s", 300):
            why = "time stop after %ds (%.3f%%)" % (held, pnl)
        elif mom is not None and held >= p.get("min_hold_s", 10) and mom <= -p.get("exit_mom_pct", 0.03):
            why = "momentum reversed %.3f%% (%.3f%%)" % (mom, pnl)
        if why:
            orders.append({"symbol": s, "side": "sell", "qty": "all", "reason": why})
            cooldown[s] = now + p.get("cooldown_s", 30)
            entered.pop(s, None)
    if ctx["positions"] or orders or not ctx["market_open"] or closing:
        return orders
    if mtc is not None and mtc >= 390 - p.get("no_entry_after_open_min", 5):
        return orders  # the first minutes after the open are the noisiest

    if p.get("challenge_mode") and (ctx["equity"] >= p.get("target_equity", 201.0) or
                                    ctx["equity"] - p.get("stop_equity", 83.0) < p.get("min_room_usd", 5.0)):
        return orders  # target reached, or too little room above the stop for another shot

    best = None
    for s in p.get("stocks", []):
        rows = ticks.get(s, [])
        q = ctx["quotes"].get(s)
        if cooldown.get(s, 0) > now or not rows or not q or now - rows[-1][0] > 5:
            continue
        spread = (q[1] / q[0] - 1) * 100
        if spread > p.get("max_spread_pct", 0.03):
            continue
        short = momentum(rows, p.get("entry_lookback_s", 20), now)
        trend = momentum(rows, p.get("trend_lookback_s", 180), now)
        if short is None or trend is None:
            continue
        if short >= p.get("entry_mom_pct", 0.03) and trend > 0 and (best is None or short > best[1]):
            best = (s, short, trend, spread)
    if best:
        s, short, trend, spread = best
        cap = ctx["rules"].get("max_exposure_usd")
        if cap and p.get("position_usd"):  # leverage: invest up to position_usd, within the cap
            exposure = sum(x["market_value"] for x in ctx["positions"].values())
            amount = int(min(p["position_usd"], cap - exposure) * 100) / 100.0
        else:
            amount = int((ctx["cash"] - 0.01) * p.get("position_fraction", 0.98) * 100) / 100.0
        if amount >= ctx["rules"]["min_order_usd"]["us_equity"]:
            orders.append({"symbol": s, "side": "buy", "notional": amount,
                           "reason": "scalp: %+.3f%% in %ds, %+.3f%% in %ds, spread %.3f%%" % (
                               short, p.get("entry_lookback_s", 20), trend, p.get("trend_lookback_s", 180), spread)})
            entered[s] = now
    return orders
