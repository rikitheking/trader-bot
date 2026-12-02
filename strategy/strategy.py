"""The strategy. The strategist (Claude, every hour) may rewrite this file and
strategy/params.json. The guard checks every order it returns, so a bad idea
here can lose money but cannot break the rules of the game.

decide(ctx) returns a list of orders:
    {"symbol": "SPY", "side": "buy",  "notional": 9.95, "reason": "..."}
    {"symbol": "SPY", "side": "sell", "qty": "all",     "reason": "..."}
    {"symbol": "SPY", "side": "sell", "qty": 0.0123,    "reason": "..."}

ctx:
    now               UTC datetime
    minutes_to_close  minutes until the market closes
    equity, cash      the bot's own money (the $10 game, not the paper account)
    positions         {sym: {qty, market_value, avg_entry, cost, unrealized_pl, price}}
    prices            {sym: last trade price}
    quotes            {sym: (bid, ask)}
    bars              {sym: [{t, o, h, l, c, v}, ...]} 1-minute bars, oldest first (IEX)
    params            strategy/params.json
    memory            a dict kept between ticks and between runs (state/memory.json)
    pending           symbols with an order still open (orders for them are skipped)

Version 1 (baseline, written before the first trade): one position at a time.
Buy the symbol in the clearest short-term uptrend (fast EMA over slow EMA,
price over the slow EMA, slow EMA rising). Sell on a stop-loss, a take-profit,
or when the trend turns down. Wait a cooldown before buying the same symbol
again. Modes: "trend" (this), "hold" (keep params.targets), "flat" (sell all).
"""


def ema(values, n):
    k = 2.0 / (n + 1)
    e = values[0]
    for v in values[1:]:
        e = v * k + e * (1 - k)
    return e


def trend(closes, fast, slow):
    if len(closes) < slow + 2:
        return None
    f = ema(closes, fast)
    s = ema(closes, slow)
    s_prev = ema(closes[:-1], slow)
    return {"fast": f, "slow": s, "slope": (s - s_prev) / s_prev, "spread": (f - s) / s, "last": closes[-1]}


def sell_all(ctx, reason):
    return [{"symbol": s, "side": "sell", "qty": "all", "reason": reason} for s in ctx["positions"]]


def decide(ctx):
    p = ctx["params"]
    mem = ctx["memory"]
    mode = p.get("mode", "trend")
    now = ctx["now"].timestamp()
    cooldown = mem.setdefault("cooldown_until", {})
    entered = mem.setdefault("entered_at", {})

    if mode == "flat":
        return sell_all(ctx, "mode flat")
    if p.get("flat_before_close_min", 0) and ctx["minutes_to_close"] <= p["flat_before_close_min"]:
        return sell_all(ctx, "flat before the close")

    if mode == "hold":
        targets = p.get("targets", {})
        orders = [{"symbol": s, "side": "sell", "qty": "all", "reason": "not in hold targets"}
                  for s in ctx["positions"] if s not in targets]
        if not orders:
            for s, w in targets.items():
                have = ctx["positions"].get(s, {}).get("market_value", 0.0)
                want = ctx["equity"] * w
                amount = int(min(want - have, ctx["cash"] - 0.01) * 100) / 100.0
                if amount >= p.get("min_trade_usd", 1.0):
                    orders.append({"symbol": s, "side": "buy", "notional": amount, "reason": "hold target %.0f%%" % (w * 100)})
        return orders

    # trend mode
    signals = {}
    for s in set(p.get("symbols", [])) | set(ctx["positions"]):
        closes = [b["c"] for b in ctx["bars"].get(s, [])]
        if s in ctx["prices"] and closes:
            closes = closes + [ctx["prices"][s]]
        t = trend(closes, p.get("fast", 5), p.get("slow", 20))
        if t:
            signals[s] = t

    orders = []
    for s, pos in ctx["positions"].items():
        pnl_pct = pos["unrealized_pl"] / pos["cost"] * 100 if pos["cost"] else 0.0
        held_min = (now - entered.get(s, 0)) / 60.0
        t = signals.get(s)
        why = None
        if pnl_pct <= -p.get("stop_loss_pct", 0.4):
            why = "stop-loss %.2f%%" % pnl_pct
        elif pnl_pct >= p.get("take_profit_pct", 0.6):
            why = "take-profit %.2f%%" % pnl_pct
        elif t and held_min >= p.get("min_hold_min", 3) and t["fast"] < t["slow"] * (1 - p.get("exit_buffer_pct", 0.02) / 100):
            why = "trend turned down (%.2f%%)" % pnl_pct
        if why:
            orders.append({"symbol": s, "side": "sell", "qty": "all", "reason": why})
            cooldown[s] = now + 60 * p.get("cooldown_min", 5)
            entered.pop(s, None)
    if ctx["positions"] or orders:
        return orders  # one position at a time

    cash = ctx["cash"]
    if cash < p.get("min_trade_usd", 1.0) + 0.01:
        return orders
    best = None
    for s, t in signals.items():
        if s not in p.get("symbols", []) or cooldown.get(s, 0) > now:
            continue
        if t["fast"] > t["slow"] and t["last"] > t["slow"] and t["slope"] > p.get("min_slope", 0.0):
            if best is None or t["spread"] > signals[best]["spread"]:
                best = s
    if best:
        t = signals[best]
        orders.append({"symbol": best, "side": "buy", "notional": int((cash - 0.01) * 100) / 100.0,
                       "reason": "uptrend: fast %.2f > slow %.2f, slope %.5f%%" % (t["fast"], t["slow"], t["slope"] * 100)})
        entered[best] = now
    return orders
