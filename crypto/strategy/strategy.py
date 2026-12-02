"""The Kripto bot's strategy: minute-level momentum across every crypto/USD pair.

The Kripto bot's strategist (Claude) may rewrite this file and
crypto/strategy/params.json. The guard checks every order it returns, so a bad
idea here can lose money but cannot break the rules of the game.

decide(ctx) returns a list of orders:
    {"symbol": "SOL/USD", "side": "buy",  "notional": 30.0, "reason": "..."}
    {"symbol": "SOL/USD", "side": "sell", "qty": "all",     "reason": "..."}

ctx: now, equity, cash, available (cash not tied up in open buys), positions
{sym: {qty, market_value, avg_entry, cost, unrealized_pl, price}}, prices,
quotes {sym: (bid, ask)}, bars {sym: [{t,o,h,l,c,v}, ...]} 1-minute bars oldest
first, ticks {sym: [[unix_time, last, bid, ask], ...]} every ~2 s, params,
rules, memory (kept between ticks and runs), pending (symbols with open orders).

Costs: 0.25% per order (about 0.5% for a buy and a sell) plus the spread, and
at least $10 per buy. Alpaca's position cost leaves the fee out, so P&L here is
measured against the dollars actually paid (memory["paid"]).

Version 1 (baseline, written before the first trade): up to max_positions
positions of about position_usd each. Buy a pair whose 1-minute fast EMA is
over its slow EMA, whose slow EMA is rising and which rose at least
entry_mom_pct over the last mom_minutes minutes, with a spread no wider than
max_spread_pct; strongest momentum first, one buy per tick. Sell on
take-profit, stop-loss, a trend turn after min_hold_min, or after max_hold_min.
"""


def ema(values, n):
    k = 2.0 / (n + 1)
    e = values[0]
    for v in values[1:]:
        e = v * k + e * (1 - k)
    return e


def closes(ctx, sym):
    rows = [b["c"] for b in ctx["bars"].get(sym, [])]
    if rows and sym in ctx["prices"]:
        rows = rows + [ctx["prices"][sym]]
    return rows


def decide(ctx):
    p = ctx["params"]
    mem = ctx["memory"]
    now = ctx["now"].timestamp()
    cooldown = mem.setdefault("cooldown_until", {})
    entered = mem.setdefault("entered_at", {})
    paid = mem.setdefault("paid", {})
    if p.get("mode") == "flat":
        return [{"symbol": s, "side": "sell", "qty": "all", "reason": "mode flat"} for s in ctx["positions"]]

    fast, slow = p.get("fast", 5), p.get("slow", 20)
    orders = []
    for s, pos in ctx["positions"].items():
        basis = paid.get(s) or pos["cost"]
        if not basis:
            continue
        pnl = (pos["market_value"] - basis) / basis * 100
        held = (now - entered.get(s, now - 3600)) / 60.0
        c = closes(ctx, s)
        why = None
        if pnl >= p.get("take_profit_pct", 1.2):
            why = "take-profit %.2f%%" % pnl
        elif pnl <= -p.get("stop_loss_pct", 0.8):
            why = "stop-loss %.2f%%" % pnl
        elif held >= p.get("max_hold_min", 60):
            why = "time stop after %.0f min (%.2f%%)" % (held, pnl)
        elif len(c) > slow + 2 and held >= p.get("min_hold_min", 2) and ema(c, fast) < ema(c, slow):
            why = "trend turned down (%.2f%%)" % pnl
        if why:
            orders.append({"symbol": s, "side": "sell", "qty": "all", "reason": why})
            cooldown[s] = now + 60 * p.get("cooldown_min", 15)
            entered.pop(s, None)
            paid.pop(s, None)

    open_slots = p.get("max_positions", 3) - len(ctx["positions"]) + len(orders)
    money = ctx.get("available", ctx["cash"]) - 0.01
    amount = int(min(p.get("position_usd", 32.0), money) * 100) / 100.0
    if open_slots <= 0 or amount < ctx["rules"]["min_order_usd"]["crypto"]:
        return orders

    best = None
    look = p.get("mom_minutes", 5)
    for s in p.get("crypto", []):
        if s in ctx["positions"] or s in ctx["pending"] or cooldown.get(s, 0) > now:
            continue
        q = ctx["quotes"].get(s)
        c = closes(ctx, s)
        if not q or len(c) < max(slow + 2, look + 1):
            continue
        spread = (q[1] / q[0] - 1) * 100
        if spread > p.get("max_spread_pct", 0.25):
            continue
        f, sl, sl_prev = ema(c, fast), ema(c, slow), ema(c[:-1], slow)
        mom = (c[-1] / c[-1 - look] - 1) * 100
        if f > sl and sl > sl_prev and mom >= p.get("entry_mom_pct", 0.4):
            if best is None or mom > best[1]:
                best = (s, mom, spread)
    if best:
        s, mom, spread = best
        orders.append({"symbol": s, "side": "buy", "notional": amount,
                       "reason": "momentum %+.2f%% in %d min, spread %.3f%%" % (mom, look, spread)})
        entered[s] = now
        paid[s] = amount
    return orders
