"""The strategy. The strategist (Claude) may rewrite this file and
strategy/params.json. The guard checks every order it returns, so a bad idea
here can lose money but cannot break the rules of the game.

decide(ctx) returns a list of orders:
    {"symbol": "SPY",     "side": "buy",  "notional": 95.0, "reason": "..."}
    {"symbol": "BTC/USD", "side": "sell", "qty": "all",     "reason": "..."}
    {"symbol": "SPY",     "side": "sell", "qty": 0.0123,    "reason": "..."}

ctx:
    now               UTC datetime
    market_open       True while the US stock market is open (stocks only then)
    minutes_to_close  minutes until the stock market closes, or None when closed
    equity, cash      the bot's own money (the $100 game, not the paper account)
    positions         {sym: {qty, market_value, avg_entry, cost, unrealized_pl, price}}
                      (crypto as "BTC/USD"; Alpaca's cost leaves out the fee)
    prices            {sym: last trade price}
    quotes            {sym: (bid, ask)}
    bars              {sym: [{t, o, h, l, c, v}, ...]} 1-minute bars, oldest first
    params            strategy/params.json
    rules             rules.json (minimum orders and fees per asset class)
    memory            a dict kept between ticks and between runs (state/memory.json)
    pending           symbols with an order still open (orders for them are skipped)

Costs: stocks have no commission; crypto pays 0.25% per order (0.5% per round
trip) plus the spread, and needs at least $10 per buy.

Version 1 (baseline, written before the first trade): one position at a time.
Stocks while the market is open, crypto otherwise. Buy the symbol in the
clearest short-term uptrend (fast EMA over slow EMA, price over the slow EMA,
slow EMA rising). Sell on a stop-loss, a take-profit, or when the trend turns
down; stocks are sold shortly before the close. P&L is measured against the
dollars actually paid, so crypto fees count.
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


def is_crypto(sym):
    return "/" in sym


def cfg(params, sym):
    return params.get("crypto_params" if is_crypto(sym) else "stock_params", {})


def signal(ctx, sym):
    c = cfg(ctx["params"], sym)
    closes = [b["c"] for b in ctx["bars"].get(sym, [])]
    if sym in ctx["prices"] and closes:
        closes = closes + [ctx["prices"][sym]]
    return trend(closes, c.get("fast", 5), c.get("slow", 20))


def decide(ctx):
    p = ctx["params"]
    mem = ctx["memory"]
    now = ctx["now"].timestamp()
    cooldown = mem.setdefault("cooldown_until", {})
    entered = mem.setdefault("entered_at", {})
    paid = mem.setdefault("paid", {})
    if p.get("mode") == "flat":
        return [{"symbol": s, "side": "sell", "qty": "all", "reason": "mode flat"} for s in ctx["positions"]]

    # Lock: once equity reaches the milestone target, go to cash (the floor rises
    # to 0.5 % under the target, so a volatile position would be deadly).
    lock = p.get("lock_equity")
    if lock and ctx["equity"] >= lock:
        mem["locked"] = lock
    if lock and mem.get("locked") == lock:
        return [{"symbol": s, "side": "sell", "qty": "all", "reason": "target %.2f reached, locking" % lock}
                for s in ctx["positions"] if (is_crypto(s) or ctx["market_open"])]

    if p.get("mode") == "hold":
        # Version 2: hold one volatile symbol (overnight too) until the target is touched.
        hs = p.get("hold_symbol", "QQQ")
        if not ctx["market_open"]:
            return []
        orders = [{"symbol": s, "side": "sell", "qty": "all", "reason": "rotate into %s" % hs}
                  for s in ctx["positions"] if s != hs]
        if orders:
            return orders
        amount = int((ctx["cash"] - 0.01) * p.get("position_fraction", 0.98) * 100) / 100.0
        if amount >= ctx["rules"]["min_order_usd"]["us_equity"] and hs not in ctx["pending"]:
            orders.append({"symbol": hs, "side": "buy", "notional": amount, "reason": "hold %s until target" % hs})
        return orders

    orders = []
    for s, pos in ctx["positions"].items():
        c = cfg(p, s)
        basis = paid.get(s) or pos["cost"]
        pnl_pct = (pos["market_value"] - basis) / basis * 100 if basis else 0.0
        held_min = (now - entered.get(s, 0)) / 60.0
        t = signal(ctx, s)
        why = None
        if not is_crypto(s) and ctx["market_open"] and ctx["minutes_to_close"] is not None \
                and ctx["minutes_to_close"] <= c.get("flat_before_close_min", 0):
            why = "stocks out before the close (%.2f%%)" % pnl_pct
        elif pnl_pct <= -c.get("stop_loss_pct", 0.5):
            why = "stop-loss %.2f%%" % pnl_pct
        elif pnl_pct >= c.get("take_profit_pct", 1.0):
            why = "take-profit %.2f%%" % pnl_pct
        elif t and held_min >= c.get("min_hold_min", 3) and t["fast"] < t["slow"] * (1 - c.get("exit_buffer_pct", 0.02) / 100):
            why = "trend turned down (%.2f%%)" % pnl_pct
        if why and (is_crypto(s) or ctx["market_open"]):
            orders.append({"symbol": s, "side": "sell", "qty": "all", "reason": why})
            cooldown[s] = now + 60 * c.get("cooldown_min", 5)
            entered.pop(s, None)
            paid.pop(s, None)
    if ctx["positions"] or orders:
        return orders  # one position at a time

    if ctx["market_open"] and p.get("prefer_stocks_when_open", True):
        universe = p.get("stocks", [])
        sp = p.get("stock_params", {})
        mtc = ctx["minutes_to_close"]
        if mtc is not None and (mtc <= sp.get("no_entry_before_close_min", 15)
                                or mtc >= 390 - sp.get("no_entry_after_open_min", 0)):
            universe = p.get("crypto", [])  # no stock entries right after the open or near the close
    else:
        universe = p.get("crypto", [])
    best, best_t = None, None
    for s in universe:
        if cooldown.get(s, 0) > now:
            continue
        t = signal(ctx, s)
        c = cfg(p, s)
        if t and t["fast"] > t["slow"] and t["last"] > t["slow"] and t["slope"] > c.get("min_slope", 0.0):
            if best is None or t["spread"] > best_t["spread"]:
                best, best_t = s, t
    if best:
        cls = "crypto" if is_crypto(best) else "us_equity"
        amount = int((ctx["cash"] - 0.01) * p.get("position_fraction", 0.98) * 100) / 100.0
        if amount >= ctx["rules"]["min_order_usd"][cls]:
            orders.append({"symbol": best, "side": "buy", "notional": amount,
                           "reason": "uptrend: fast %.4f > slow %.4f, slope %.5f%%" % (best_t["fast"], best_t["slow"], best_t["slope"] * 100)})
            entered[best] = now
            paid[best] = amount
    return orders
