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
    if ctx["params"].get("mode") == "orb":  # opening range breakout (owner, 7 Dec 2026): bot/orb.py
        from bot import orb
        return orb.decide(ctx)
    if ctx["params"].get("mode") == "signals":
        return decide_signals(ctx)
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


# ---------------------------------------------------------------- mode "signals" (owner, 6 Dec 2026)
# SuperTrend AI on 5-minute bars gives the side; a pattern breakout on 1-minute bars
# (with its own stop and target) or a fresh SuperTrend AI flip gives the entry; the AI
# trend model must agree. A bullish signal buys the first symbol of a pair (QQQ), a
# bearish one the inverse ETF (PSQ). Stocks only while the market is open, flat
# before the close. Indicators: bot/indicators.py.

def _st(ctx, sym):
    from bot import indicators as ind
    p = ctx["params"]
    b = ind.resample(ctx["bars"].get(sym, []), p.get("st_tf", 5))
    return ind.supertrend_ai(b, atr_len=p.get("st_atr", 10), fmin=p.get("st_fmin", 1.0), fmax=p.get("st_fmax", 5.0),
                             step=p.get("st_step", 0.5), memory=p.get("st_memory", 10))


def decide_signals(ctx):
    from bot import indicators as ind
    p = ctx["params"]
    mem = ctx["memory"]
    now = ctx["now"].timestamp()
    trades = mem.setdefault("sig_trades", {})
    cooldown = mem.setdefault("cooldown_until", {})
    if not ctx["market_open"]:
        return []
    mtc = ctx["minutes_to_close"]
    orders = []
    for s, pos in ctx["positions"].items():
        t = trades.get(s, {})
        under, long_under = t.get("under"), t.get("long_under", True)
        pnl = pos["unrealized_pl"] / pos["cost"] * 100 if pos["cost"] else 0.0
        why = None
        if s not in trades:  # bought by another mode (e.g. the old trend TQQQ): it would block entries all day
            why = "not a signals position (%.2f%%)" % pnl
        elif mtc is not None and mtc <= p.get("flat_before_close_min", 5):
            why = "out before the close (%.2f%%)" % pnl
        elif pnl <= -p.get("sig_stop_loss_pct", 0.6):
            why = "stop-loss %.2f%%" % pnl
        elif under in ctx["prices"] and t.get("stop") is not None:
            px = ctx["prices"][under]
            if (px <= t["stop"]) if long_under else (px >= t["stop"]):
                why = "pattern stop on %s (%.2f%%)" % (under, pnl)
            elif (px >= t["tp"]) if long_under else (px <= t["tp"]):
                why = "pattern target on %s (%.2f%%)" % (under, pnl)
        if not why and under and t.get("kind") == "supertrend":
            st = _st(ctx, under)
            if st and st["up"] != long_under:
                why = "SuperTrend AI flipped on %s (%.2f%%)" % (under, pnl)
        if why:
            orders.append({"symbol": s, "side": "sell", "qty": "all", "reason": why})
            trades.pop(s, None)
            cooldown[s] = now + 60 * p.get("cooldown_min", 10)
    if ctx["positions"] or orders:
        return orders
    if mtc is not None and (mtc <= p.get("no_entry_before_close_min", 15) or mtc >= 390 - p.get("no_entry_after_open_min", 10)):
        return orders
    amount = int((ctx["cash"] - 0.01) * p.get("position_fraction", 0.98) * 100) / 100.0
    if amount < ctx["rules"]["min_order_usd"]["us_equity"]:
        return orders
    for long_sym, inv_sym in p.get("pairs", [["QQQ", "PSQ"], ["SPY", "SH"]]):
        bars = ctx["bars"].get(long_sym, [])
        if len(bars) < 300:
            continue
        st = _st(ctx, long_sym)
        if not st:
            continue
        pat = ind.patterns(bars[-300:], fresh=1, min_rr=p.get("pattern_min_rr", 1.2))
        side = kind = None
        levels = {}
        px = ctx["prices"].get(long_sym, bars[-1]["c"])
        if pat and pat["bars_ago"] == 0 and ((pat["side"] == "long") == st["up"] or not p.get("pattern_needs_trend", True)):
            plan = abs(pat["tp1"] - pat["entry"])
            left = (pat["tp1"] - px) if pat["side"] == "long" else (px - pat["tp1"])
            if plan and left >= p.get("min_reward_left", 0.5) * plan:  # skip breakouts that already ran to the target
                side, kind, levels = pat["side"], "pattern", {"stop": pat["stop"], "tp": pat["tp1"]}
        elif st["flip_bars"] == 0 and st["score"] >= p.get("st_min_score", 3):
            side, kind = ("long" if st["up"] else "short"), "supertrend"
        if not side:
            continue
        if p.get("use_ai", True):
            ai = ind.ai_trend(bars, key=long_sym)
            if ai and ((side == "long" and ai["bull"] <= ai["bear"]) or (side == "short" and ai["bear"] <= ai["bull"])):
                continue
        buy = long_sym if side == "long" else inv_sym
        if cooldown.get(buy, 0) > now or buy in ctx["pending"]:
            continue
        orders.append({"symbol": buy, "side": "buy", "notional": amount,
                       "reason": "%s %s on %s (SuperTrend AI %s, score %.1f)" % (
                           kind, pat["pattern"] if kind == "pattern" else "flip", long_sym,
                           "up" if st["up"] else "down", st["score"])})
        trades[buy] = dict(levels, under=long_sym, long_under=(side == "long"), kind=kind)
        break
    return orders
