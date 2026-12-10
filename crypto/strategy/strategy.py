"""The Kripto bot's strategy: minute-level momentum across every crypto/USD pair.

The Kripto bot's strategist (Claude) may rewrite this file and
crypto/strategy/params.json. The guard checks every order it returns, so a bad
idea here can lose money but cannot break the rules of the game.

decide(ctx) returns a list of orders:
    {"symbol": "SOL/USD", "side": "buy",  "notional": 30.0, "reason": "..."}
    {"symbol": "SOL/USD", "side": "sell", "qty": "all",     "reason": "..."}

ctx: now, equity, cash, available (cash not tied up in open buys), positions
{sym: {qty, market_value, avg_entry, cost, unrealized_pl, price}}, prices (crypto:
quote mid), quotes {sym: (bid, ask)}, bars (1-minute; thin pairs have few,
often hours-old bars, so do not trust them for timing), ticks
{sym: [[unix_time, mid, bid, ask], ...]} every ~2 s for the last 15 min,
params, rules, memory (kept between ticks and runs), pending (open orders).

Costs: 0.25% per order (about 0.5% for a buy and a sell) plus the spread, and
at least $10 per buy. P&L is the bid value of the position against the dollars
actually paid (memory["paid"]), so fees and spread count.

Version 2 (after the first 90 seconds: version 1 read hours-old trade prices
and stopped out within 2 s of every buy): momentum from live quote mids in
ctx["ticks"]. Up to max_positions positions of about position_usd. Buy a pair
whose mid rose at least entry_mom_pct over mom_minutes, is up over
trend_minutes and still rising over the last minute, with a spread no wider
than max_spread_pct; strongest first, one buy per tick. Sell on take-profit,
on stop-loss once held min_hold_s (or at once below 2x the stop), when the
last exit_minutes fall more than exit_mom_pct, or after max_hold_min.

Version 3 (18:57, first strategist session): v2 paid ~0.7% per round trip on
0.15-0.2% spread altcoins. Now only pairs with spread <= max_spread_pct (in
practice BTC, ETH, SOL), fewer but bigger positions, a wider stop with a
longer min hold, and a trailing stop: once pnl has reached trail_start_pct,
sell when it gives back trail_pct from its peak (memory["peak"]).
Version 5 (6. 12., owner): earn when bitcoin falls (params "bear", see bear()).
While the US market is open and SuperTrend AI on 5-minute BTC/USD bars points
down, sell the crypto and hold SBIT (-2x bitcoin) until it turns up, then the
base mode (hold / momentum) takes over again. The base mode never sees SBIT.

Version 6 (6. 12., owner): hold mode keeps several coins (hold_symbols), each
hedged by its own trend: BTC/USD -> SBIT, ETH/USD -> ETHD, coins without an
inverse ETF -> cash (see hold()). bear() still covers the momentum and dip modes.
"""
import datetime as _dt


def mid(row):
    _, price, bid, ask = row
    return (bid + ask) / 2.0 if bid and ask else price


def change(rows, minutes, now):
    """Percent change of the mid over the last `minutes`, or None without that much history."""
    if not rows:
        return None
    target = now - minutes * 60
    for row in reversed(rows):
        if row[0] <= target:
            past = mid(row)
            return (mid(rows[-1]) / past - 1) * 100 if past else None
    return None


def hold(ctx, p, mem):
    """Version 6 (6. 12., owner): hold several coins, each hedged on its own.

    hold_symbols {coin: weight}: each coin is a slot worth equity * weight. With
    params "bear" each slot follows its coin's SuperTrend AI (bear.tf-minute bars):
    up -> hold the coin; down while the US market is open -> its inverse ETF from
    bear.hedges (BTC/USD -> SBIT, ETH/USD -> ETHD) or cash if it has none; down while
    the market is closed -> the coin, or cash with cash_when_down. An ETF is
    bought only from no_entry_after_open_min after the open and with a spread up to
    max_etf_spread_pct; sizes count its stop, spread and fees (7. 12.). ETFs: out
    flat_before_close_min before the close (with hold_overnight only on Fridays), on
    stop_loss_pct, or when the coin turns up. A coin more than rebalance_pct away from
    its slot (and at least $10) is trimmed or topped up. Past a target it keeps
    trading (owner, 7. 12.); only with stop_at_target does it sell everything at
    target_equity and stay in cash until the strategist sets the next target."""
    from bot import guard
    pos, pending = ctx["positions"], ctx["pending"]
    mo, mtc = ctx["market_open"], ctx["minutes_to_close"]
    now = ctx["now"].timestamp()
    target = p.get("target_equity")
    if p.get("stop_at_target") and target and ctx["equity"] >= target:
        mem["target_done"] = target
    if p.get("stop_at_target") and target and mem.get("target_done") == target:
        return [{"symbol": s, "side": "sell", "qty": "all",
                 "reason": "target $%.2f reached (equity $%.2f)" % (target, ctx["equity"])}
                for s in pos if s not in pending and ("/" in s or mo)]
    want = p.get("hold_symbols", {})
    total = sum(want.values()) or 1.0
    b = p.get("bear") or {}
    # "hedges": {} means no hedge (7. 12.: with `or` an empty dict fell back to under -> symbol, SBIT)
    hedges = b["hedges"] if "hedges" in b else ({b["under"]: b["symbol"]} if b.get("symbol") and b.get("under") else {})
    cool = mem.setdefault("hedge_cooldown", {})
    closing = mo and mtc is not None and mtc <= b.get("flat_before_close_min", 5) and (not b.get("hold_overnight") or friday(ctx))
    no_entry = (not mo or mtc is None or mtc <= b.get("no_entry_before_close_min", 30)
                or 390 - mtc < b.get("no_entry_after_open_min", 5))

    plan, why = {}, {}
    for c in want:
        down, st = is_down(ctx, b, mem, c) if b else (False, None)
        h = hedges.get(c)
        if h and h in pos and not mo:
            plan[c] = h  # the ETF cannot be sold until the open: it is this slot for now
        elif not down:
            plan[c] = c if (c in pos or not choppy(ctx, b, c)) else None  # no new entry while it chops
        elif mo and h and not closing and (h in pos or (not no_entry and cool.get(h, 0) <= now and not choppy(ctx, b, c)
                                                        and spread_pct(ctx, h) <= b.get("max_etf_spread_pct", 0.25))):
            plan[c] = h
        elif b.get("cash_when_down") or (mo and not closing and not no_entry):
            plan[c] = None  # falling with no hedge to hold: cash
        else:
            plan[c] = c
        if down:
            why[c] = "%s SuperTrend AI down (score %.1f)" % (c, st["score"])

    orders = []
    wanted = set(x for x in plan.values() if x)
    for s, q in pos.items():
        if s in pending or ("/" not in s and not mo):
            continue  # ETFs trade only while the market is open
        reason = None
        if "/" not in s:
            pnl = q["unrealized_pl"] / q["cost"] * 100 if q["cost"] else 0.0
            if pnl <= -b.get("stop_loss_pct", 2.0):
                reason = "stop-loss (%.2f%%)" % pnl
            elif closing and s in hedges.values():
                reason = "out before the close (%.2f%%)" % pnl
            elif s not in wanted:
                reason = "trend turned up (%.2f%%)" % pnl if s in hedges.values() else "not in the plan"
            if reason:
                cool[s] = now + 60 * b.get("cooldown_min", 15)
        elif s not in wanted:
            reason = why.get(s) or "not in hold_symbols"
        if reason:
            orders.append({"symbol": s, "side": "sell", "qty": "all", "reason": reason})
    if pending or orders:
        return orders  # wait for fills before buying

    band = p.get("rebalance_pct", 25) / 100.0
    minimum = ctx["rules"]["min_order_usd"]
    money = ctx.get("available", ctx["cash"]) - 0.02
    risk = ctx["rules"].get("risk") or {}
    room_risk = None
    if risk:
        room = ctx["equity"] - ctx.get("floor", ctx["rules"]["death_equity"])
        room_risk = 0.95 * risk.get("max_floor_risk", 0.5) * room - sum(
            q["market_value"] * guard.shock_pct(s, "crypto" if "/" in s else "us_equity") / 100.0 for s, q in pos.items())
    for c, w in sorted(want.items(), key=lambda kv: -kv[1]):
        d = plan[c]
        if not d:
            continue
        slot = ctx["equity"] * w / total
        have = pos.get(d, {}).get("market_value", 0.0)
        if "/" in d and have > slot * (1 + band) and have - slot >= minimum["crypto"]:
            qty = pos[d]["qty"] * (have - slot) / have
            orders.append({"symbol": d, "side": "sell", "qty": qty, "reason": "rebalance %s to $%.2f" % (d, slot)})
            continue
        if have and ("/" not in d or have >= slot * (1 - band)):
            continue
        amount = min(money, slot - have)
        cls = "crypto" if "/" in d else "us_equity"
        shock = guard.shock_pct(d, cls)
        if cls == "us_equity":  # the ETF stop can lose more than the shock the guard assumes
            shock = max(shock, b.get("stop_loss_pct", 2.0))
            if b.get("hold_overnight"):
                shock = max(shock, b.get("overnight_shock_pct", 8.0))
        # entry and exit cost in the size too: the spread plus a fee each way (7. 12.: the ETF
        # spread at the open was ~1% and, with the floor $2 away, ate the room)
        shock += spread_pct(ctx, d) + 2 * ctx["rules"].get("fee_pct_per_order", {}).get(cls, 0.0)
        if room_risk is not None:  # stay inside the guard's risk rule instead of being blocked
            amount = min(amount, max(0.0, room_risk) / (shock / 100.0))
        amount = int(amount * 100) / 100.0
        if amount >= minimum["crypto" if "/" in d else "us_equity"]:
            reason = ("hold %s (slot $%.2f)" % (d, slot)) if "/" in d else "%s: %s" % (why.get(c, ""), d)
            orders.append({"symbol": d, "side": "buy", "notional": amount, "reason": reason})
            money -= amount
            if room_risk is not None:
                room_risk -= amount * shock / 100.0
    return orders


_ST_CACHE = {}


def friday(ctx):
    """True on a Friday in New York (SBIT is shut for the weekend, bitcoin is not)."""
    try:
        from zoneinfo import ZoneInfo
        return ctx["now"].astimezone(ZoneInfo("America/New_York")).weekday() == 4
    except Exception:
        return ctx["now"].weekday() == 4


def coin_trend(ctx, b, coin):
    """SuperTrend AI on finished b["tf"]-minute bars of `coin` (cached per bar)."""
    from bot import indicators as ind
    bars = ctx["bars"].get(coin, [])
    if len(bars) < 100:
        return None
    key = (coin, bars[-1]["t"], len(bars), b.get("tf", 5))
    if key not in _ST_CACHE:
        if len(_ST_CACHE) > 30:
            _ST_CACHE.clear()
        _ST_CACHE[key] = ind.supertrend_ai(ind.resample(bars, b.get("tf", 5)), atr_len=b.get("atr", 10),
                                           fmin=b.get("fmin", 1.0), fmax=b.get("fmax", 5.0), memory=b.get("memory", 10))
    return _ST_CACHE[key]


def btc_trend(ctx, b):
    return coin_trend(ctx, b, b.get("under", "BTC/USD"))


def choppy(ctx, b, coin):
    """True when bear.regime is set and the coin chops on its bars (owner, 7. 12.): the
    efficiency ratio is under er_min or the choppiness index over ci_max (bot/indicators.py
    regime). Then no new entry into the coin or its hedge; what is held stays until its
    trend turns. 7. 12.: every switch in a sideways market cost the spread and fees."""
    r = b.get("regime")
    if not r:
        return False
    from bot import indicators as ind
    bars = ind.resample(ctx["bars"].get(coin, []), r.get("tf", b.get("tf", 30)))
    g = ind.regime(bars, r.get("n", 14), r.get("er_min", 0.3), r.get("ci_max", 55.0))
    return g["er"] is not None and not g["trend"]


def spread_pct(ctx, sym):
    """Bid-ask spread in percent of the bid (99 when there is no quote)."""
    q = ctx["quotes"].get(sym)
    return (q[1] / q[0] - 1) * 100 if q and q[0] and q[1] else 99.0


def is_down(ctx, b, mem, coin):
    """(down, trend): the coin's SuperTrend AI points down, with confirm_bars hysteresis."""
    st = coin_trend(ctx, b, coin)
    downs = mem.setdefault("trend_down", {})
    if st and st["flip_bars"] >= b.get("confirm_bars", 0):
        downs[coin] = not st["up"] and st["score"] >= b.get("min_score", 0)
    return bool(st) and downs.get(coin, False), st


def bear(ctx, p, mem):
    """Version 5: params["bear"] = {"symbol": "SBIT", "under": "BTC/USD", "tf": 5,
    "min_score": 0, "stop_loss_pct": 2.0, "flat_before_close_min": 5,
    "no_entry_before_close_min": 30, "no_entry_after_open_min": 5,
    "cooldown_min": 15, "cash_when_down": false, "hold_overnight": false,
    "confirm_bars": 0, "overnight_shock_pct": 8}.

    Returns (orders, skip_base). While the market is open and SuperTrend AI on BTC
    points down (score >= min_score, held for confirm_bars finished bars): sell every crypto position, then buy SBIT
    with the cash (sized to the guard's risk rule). Sell SBIT when the trend turns
    up, on stop_loss_pct, flat_before_close_min before the close (with hold_overnight
    only on Fridays: SBIT is shut for the weekend while bitcoin trades on), or when
    the hold target is reached. With cash_when_down the crypto is also sold while the
    market is closed and BTC points down (cash instead of SBIT)."""
    from bot import guard
    b = p["bear"]
    sym = b.get("symbol", "SBIT")
    st = btc_trend(ctx, b)
    now = ctx["now"].timestamp()
    pos, pending = ctx["positions"], ctx["pending"]
    mtc = ctx["minutes_to_close"]
    if st and st["flip_bars"] >= b.get("confirm_bars", 0):  # hysteresis: a new side must hold confirm_bars bars
        mem["btc_down"] = not st["up"] and st["score"] >= b.get("min_score", 0)
    down = bool(st) and mem.get("btc_down", False)
    held = pos.get(sym)
    target = p.get("target_equity") if p.get("mode") == "hold" else None
    target_hit = bool(target) and (ctx["equity"] >= target or mem.get("target_done") == target)
    crypto = [s for s in pos if "/" in s]
    sell_crypto = [{"symbol": s, "side": "sell", "qty": "all", "reason": "BTC SuperTrend AI down (score %.1f)" % st["score"]}
                   for s in crypto if s not in pending] if st else []

    if not ctx["market_open"]:
        mem["bear_on"] = False
        if b.get("cash_when_down") and down and not target_hit:
            return sell_crypto, True
        return [], False
    if held and sym in pending:
        return [], True  # an SBIT order is still filling
    if held:
        pnl = held["unrealized_pl"] / held["cost"] * 100 if held["cost"] else 0.0
        why = None
        if target_hit:
            why = "target $%.2f reached" % target
        elif mtc is not None and mtc <= b.get("flat_before_close_min", 5) and (not b.get("hold_overnight") or friday(ctx)):
            why = "out before the close" + (" (weekend)" if b.get("hold_overnight") else "")
        elif st and not down:
            why = "BTC SuperTrend AI turned up"
        elif pnl <= -b.get("stop_loss_pct", 2.0):
            why = "stop-loss"
        if why:
            mem["bear_on"] = False
            mem["bear_cooldown"] = now + 60 * b.get("cooldown_min", 15)
            return [{"symbol": sym, "side": "sell", "qty": "all", "reason": "%s (%.2f%%)" % (why, pnl)}], not target_hit
        mem["bear_on"] = True
    elif mem.get("bear_on") and not down:
        mem["bear_on"] = False
    elif not mem.get("bear_on") and down and not target_hit and mtc is not None:
        since_open = 390 - mtc
        if (mtc > b.get("no_entry_before_close_min", 30) and since_open >= b.get("no_entry_after_open_min", 5)
                and mem.get("bear_cooldown", 0) <= now):
            mem["bear_on"] = True
    if not mem.get("bear_on"):
        if b.get("cash_when_down") and down and not target_hit:
            return sell_crypto, True
        return [], False
    if crypto or pending:
        return sell_crypto, True  # first out of crypto, then SBIT once the sells have filled
    if held:
        return [], True
    risk = ctx["rules"].get("risk") or {}
    money = ctx.get("available", ctx["cash"]) - 0.02
    if risk:
        room = ctx["equity"] - ctx.get("floor", ctx["rules"]["death_equity"])
        shock = guard.shock_pct(sym, "us_equity")
        if b.get("hold_overnight"):  # overnight bitcoin moves hit SBIT as a gap at the open
            shock = max(shock, b.get("overnight_shock_pct", 8.0))
        money = min(money, 0.95 * risk.get("max_floor_risk", 0.5) * room / (shock / 100.0))
    amount = int(money * 100) / 100.0
    if amount < ctx["rules"]["min_order_usd"]["us_equity"]:
        return [], True
    return [{"symbol": sym, "side": "buy", "notional": amount,
             "reason": "BTC SuperTrend AI down (score %.1f, factor %.1f): %s" % (st["score"], st["factor"], sym)}], True


def daily_closes(ctx, mem, coin, keep=90):
    """UTC daily closes of `coin`, [[YYYY-MM-DD, close], ...] oldest first, built from the
    1-minute bars as they arrive and kept in memory["daily"]. Live (not ctx["backtest"]) the
    history is seeded once from 1-hour bars, and again after a gap the bars do not cover."""
    d = mem.setdefault("daily", {}).setdefault(coin, {"last_t": "", "rows": []})
    bars = ctx["bars"].get(coin) or []
    rows = d["rows"]
    if not ctx.get("backtest") and bars:
        newest = bars[-1]["t"][:10]
        gap = (not rows) or len(rows) < keep // 3 or (
            _day(newest) - _day(rows[-1][0])).days > 1 and bars[0]["t"][:10] > rows[-1][0]
        if gap and mem.get("daily_seeded_at", 0) < ctx["now"].timestamp() - 3600:
            mem["daily_seeded_at"] = ctx["now"].timestamp()
            try:
                from bot import alpaca
                start = (ctx["now"] - _dt.timedelta(days=keep + 2)).strftime("%Y-%m-%dT%H:%M:%SZ")
                hourly = alpaca.bars([coin], start, timeframe="1Hour").get(coin) or []
            except Exception:
                hourly = []
            if hourly:
                seeded = []
                for b in hourly:
                    day = b["t"][:10]
                    if seeded and seeded[-1][0] == day:
                        seeded[-1][1] = b["c"]
                    else:
                        seeded.append([day, b["c"]])
                rows[:] = seeded
                d["last_t"] = hourly[-1]["t"]
    new = []
    for b in reversed(bars):
        if b["t"] <= d["last_t"]:
            break
        new.append(b)
    for b in reversed(new):
        day = b["t"][:10]
        if rows and rows[-1][0] == day:
            rows[-1][1] = b["c"]
        elif not rows or day > rows[-1][0]:
            rows.append([day, b["c"]])
        d["last_t"] = b["t"]
    if len(rows) > keep:
        del rows[:-keep]
    return rows


def _day(s):
    return _dt.date(int(s[:4]), int(s[5:7]), int(s[8:10]))


def swing_signal(ctx, mem, coin, sw, held):
    """(want, why) for one coin from its finished daily closes (today's unfinished day is
    left out). rule "donchian": buy above the highest close of entry_days, sell below
    the lowest close of exit_days. rule "sma": hold while yesterday's close is above the
    sma_days average, decided once a day. rule "momentum": hold while the return over
    lookback_days is above min_return_pct, decided once a day."""
    rows = daily_closes(ctx, mem, coin, keep=sw.get("keep_days", 90))
    today = ctx["now"].strftime("%Y-%m-%d")
    done = [c for d, c in rows if d < today]
    price = ctx["prices"].get(coin)
    rule = sw.get("rule", "donchian")
    if not price:
        return held, "no price"
    if rule == "donchian":
        n, m = sw.get("entry_days", 20), sw.get("exit_days", 10)
        if len(done) < max(n, m):
            return held, "warming up (%d/%d days)" % (len(done), max(n, m))
        upper, lower = max(done[-n:]), min(done[-m:])
        if held:
            return (price >= lower), "below the %d-day low %.6g" % (m, lower)
        return (price > upper), "above the %d-day high %.6g" % (n, upper)
    if rule == "sma":
        n = sw.get("sma_days", 20)
        if len(done) < n:
            return held, "warming up (%d/%d days)" % (len(done), n)
        sma = sum(done[-n:]) / n
        return done[-1] > sma, "close %.6g vs %d-day average %.6g" % (done[-1], n, sma)
    n = sw.get("lookback_days", 20)
    if len(done) <= n:
        return held, "warming up (%d/%d days)" % (len(done), n + 1)
    ret = (done[-1] / done[-1 - n] - 1) * 100
    return ret > sw.get("min_return_pct", 0.0), "%d-day return %+.1f%%" % (n, ret)


def swing(ctx, p, mem):
    """Version 7 (10. 12., owner): few trades. Each coin in hold_symbols is held or not by
    its daily trend (swing_signal, params "swing"), never by minute moves: the old modes
    lost ~0.5 % a day on entries that failed plus 0.25 % fees (backtests 30/60 days).
    A coin bought is held until its exit rule says no, or it falls stop_pct below the
    price paid; then no new buy of it before the next UTC day. Cash otherwise. Stocks
    (old hedges) are sold when the market opens."""
    from bot import guard
    sw = p.get("swing") or {}
    pos, pending = ctx["positions"], ctx["pending"]
    want = p.get("hold_symbols", {})
    total = sum(want.values()) or 1.0
    today = ctx["now"].strftime("%Y-%m-%d")
    blocked = mem.setdefault("swing_blocked", {})
    daily = sw.get("rule", "donchian") in ("sma", "momentum")
    state = mem.setdefault("swing_state", {})
    orders = []
    plan, why = {}, {}
    for c in want:
        held = c in pos
        if daily and state.get(c, {}).get("day") == today:
            plan[c], why[c] = state[c]["want"], state[c]["why"]
        else:
            plan[c], why[c] = swing_signal(ctx, mem, c, sw, held)
            if daily and not why[c].startswith(("warming", "no price")):
                state[c] = {"day": today, "want": plan[c], "why": why[c]}
        if held and plan[c]:
            q = pos[c]
            if q.get("avg_entry") and ctx["prices"].get(c, q["avg_entry"]) < q["avg_entry"] * (1 - sw.get("stop_pct", 10.0) / 100.0):
                plan[c], why[c] = False, "stop %.1f%% under the price paid" % sw.get("stop_pct", 10.0)
                blocked[c] = today
        if not held and blocked.get(c) == today:
            plan[c] = False
    for s, q in pos.items():
        if s in pending:
            continue
        if "/" not in s:
            if ctx["market_open"]:
                orders.append({"symbol": s, "side": "sell", "qty": "all", "reason": "swing mode holds no stocks"})
        elif not plan.get(s):
            orders.append({"symbol": s, "side": "sell", "qty": "all", "reason": "%s: %s" % (s, why.get(s, "not in hold_symbols"))})
            if s in want and why.get(s, "").startswith("stop"):
                blocked[s] = today
    if pending or orders:
        return orders
    minimum = ctx["rules"]["min_order_usd"]["crypto"]
    money = ctx.get("available", ctx["cash"]) - 0.02
    risk = ctx["rules"].get("risk") or {}
    room_risk = None
    if risk:
        room = ctx["equity"] - ctx.get("floor", ctx["rules"]["death_equity"])
        room_risk = 0.95 * risk.get("max_floor_risk", 0.5) * room - sum(
            q["market_value"] * guard.shock_pct(s, "crypto" if "/" in s else "us_equity") / 100.0 for s, q in pos.items())
    for c, w in sorted(want.items(), key=lambda kv: -kv[1]):
        if not plan.get(c) or c in pos:
            continue
        amount = min(money, ctx["equity"] * w / total)
        shock = guard.shock_pct(c, "crypto") + spread_pct(ctx, c) + 2 * ctx["rules"].get("fee_pct_per_order", {}).get("crypto", 0.0)
        if room_risk is not None:
            amount = min(amount, max(0.0, room_risk) / (shock / 100.0))
        amount = int(amount * 100) / 100.0
        if amount >= minimum:
            orders.append({"symbol": c, "side": "buy", "notional": amount, "reason": "%s: %s" % (c, why[c])})
            money -= amount
            if room_risk is not None:
                room_risk -= amount * shock / 100.0
    return orders


def decide(ctx):
    p = ctx["params"]
    mem = ctx["memory"]
    now = ctx["now"].timestamp()
    ticks = ctx.get("ticks", {})
    cooldown = mem.setdefault("cooldown_until", {})
    entered = mem.setdefault("entered_at", {})
    paid = mem.setdefault("paid", {})
    peak = mem.setdefault("peak", {})
    if p.get("mode") == "flat":
        return [{"symbol": s, "side": "sell", "qty": "all", "reason": "mode flat"} for s in ctx["positions"]]
    if p.get("mode") == "hold":
        return hold(ctx, p, mem)
    if p.get("mode") == "swing":
        return swing(ctx, p, mem)

    if p.get("bear"):
        extra, skip = bear(ctx, p, mem)
        if skip:
            return extra
        ctx = dict(ctx, positions={s: v for s, v in ctx["positions"].items() if "/" in s})
    else:
        extra = []


    sl = p.get("stop_loss_pct", 0.8)
    orders = []
    for s, pos in ctx["positions"].items():
        if s in ctx["pending"]:
            continue  # the buy is still filling: the position is not all there yet
        # paid includes the buy fee; right after a buy the position can be partly
        # filled (seen 19:13: a false -2.2% stop 2 s after buying ETH), so never
        # measure against more than the filled cost plus the fee.
        basis = min(paid.get(s) or 1e18, pos["cost"] * 1.0025) if pos.get("cost") else paid.get(s)
        q = ctx["quotes"].get(s)
        value = pos["qty"] * q[0] if q else pos["market_value"]  # what selling now would get
        if not basis:
            continue
        pnl = (value - basis) / basis * 100
        held_s = now - entered.get(s, now - 3600)
        fall = change(ticks.get(s, []), p.get("exit_minutes", 2), now)
        peak[s] = max(peak.get(s, pnl), pnl)
        why = None
        if pnl >= p.get("take_profit_pct", 1.2):
            why = "take-profit %.2f%%" % pnl
        elif peak[s] >= p.get("trail_start_pct", 99) and pnl <= peak[s] - p.get("trail_pct", 0.35):
            why = "trailing stop %.2f%% (peak %.2f%%)" % (pnl, peak[s])
        elif False:
            why = "take-profit %.2f%%" % pnl
        elif held_s >= 10 and (pnl <= -2.5 * sl or (pnl <= -sl and held_s >= p.get("min_hold_s", 60))):
            why = "stop-loss %.2f%%" % pnl
        elif held_s >= 60 * p.get("max_hold_min", 60):
            why = "time stop after %.0f min (%.2f%%)" % (held_s / 60, pnl)
        elif fall is not None and held_s >= p.get("min_hold_s", 60) and fall <= -p.get("exit_mom_pct", 0.4):
            why = "falling %.2f%% in %d min (%.2f%%)" % (fall, p.get("exit_minutes", 2), pnl)
        if why:
            orders.append({"symbol": s, "side": "sell", "qty": "all", "reason": why})
            cooldown[s] = now + 60 * p.get("cooldown_min", 15)
            entered.pop(s, None)
            paid.pop(s, None)
            peak.pop(s, None)

    open_slots = p.get("max_positions", 3) - len(ctx["positions"]) + len(orders)
    money = ctx.get("available", ctx["cash"]) - 0.01
    amount = int(min(p.get("position_usd", 32.0), money) * 100) / 100.0
    if open_slots <= 0 or amount < ctx["rules"]["min_order_usd"]["crypto"]:
        return extra + orders

    best = None
    for s in p.get("crypto", []):
        if s in ctx["positions"] or s in ctx["pending"] or cooldown.get(s, 0) > now:
            continue
        rows = ticks.get(s, [])
        q = ctx["quotes"].get(s)
        if not q or not rows or now - rows[-1][0] > 10:
            continue
        spread = (q[1] / q[0] - 1) * 100
        if spread > p.get("max_spread_pct", 0.25):
            continue
        mom = change(rows, p.get("mom_minutes", 5), now)
        trend = change(rows, p.get("trend_minutes", 12), now)
        last = change(rows, 1, now)
        if mom is None or trend is None or last is None:
            continue  # not enough live history yet (needs trend_minutes of ticks)
        if p.get("mode") == "dip":
            # buy a sharp drop that has stopped falling (last minute not down)
            if mom <= -p.get("dip_pct", 0.6) and last >= p.get("rebound_pct", 0.0):
                if best is None or mom < best[1]:
                    best = (s, mom, spread)
        elif mom >= p.get("entry_mom_pct", 0.4) and trend > 0 and last >= 0:
            if best is None or mom > best[1]:
                best = (s, mom, spread)
    if best:
        s, mom, spread = best
        orders.append({"symbol": s, "side": "buy", "notional": amount,
                       "reason": "%s %+.2f%% in %d min, spread %.3f%%" % ("dip" if p.get("mode") == "dip" else "momentum", mom, p.get("mom_minutes", 5), spread)})
        entered[s] = now
        paid[s] = amount
        peak.pop(s, None)
    return extra + orders
