"""Opening range breakout on a leveraged ETF pair (owner, 7 Dec 2026).

A strategy.py uses it with params {"mode": "orb", "orb": {...}}:

    if ctx["params"].get("mode") == "orb":
        from bot import orb
        return orb.decide(ctx)

Why: on 7 Dec both stock bots lost waiting for a trend signal and took leverage half
an hour before the deadline. The opening range (the first range_min minutes of the
session) tells early whether the day has a direction: when the underlying (QQQ)
closes a confirm_tf-minute bar beyond the range by buffer_pct, on the same side of
the session VWAP, the bot buys the 3x ETF in that direction (TQQQ up, SQQQ down).
No breakout, no trade: a sideways day stays in cash and costs nothing.

Exits: the underlying closes back at the range middle (stop "mid") or beyond the
other side ("opposite"), never ("none": the bet runs to the target or the close);
the ETF loses stop_loss_pct; equity reaches the day's
target (the first ctx["target"] of the day, kept in memory: the guard moves ctx["target"]
to the next milestone the moment one is reached) and after_target is "flat" (then no more
entries today: the guard raises the death line to just under the target); flat_before_close_min
before the close (1 = sell at 20:59, after the guard's deadline check).
At most max_trades entries a day.

dir_filter "gap" (owner, 11 Dec 2026): a breakout only in the direction of the opening
gap (the session's first price against the previous session's close): up only after a
gap up, down only after a gap down. Needs bars back to the previous session's close
(bars_keep ~1200, bars_minutes ~4400 for Mondays); without it the filter lets all through.
"""
from bot import guard, indicators as ind

DEFAULTS = {
    "under": "QQQ", "long": "TQQQ", "short": "SQQQ",
    "range_min": 30,
    "confirm_tf": 5,
    "buffer_pct": 0.05,
    "max_chase_pct": 0.8,
    "vwap_filter": True,
    "er_min": 0.0,
    "er_bars": 6,
    "last_entry_min": 60,
    "max_trades": 2,
    "stop": "mid",
    "stop_loss_pct": 3.0,
    "after_target": "flat",
    "target_buffer_pct": 0.05,
    "flat_before_close_min": 1,
    "fraction": 0.98,
    "dir_filter": "none",
}


def config(params):
    c = dict(DEFAULTS)
    c.update(params.get("orb", {}))
    return c


def day_state(mem, bars):
    """The memory of the current session, reset when the session's date changes."""
    s = ind.session_bars(bars)
    day = ind._ny(s[-1]["t"]).date().isoformat() if s else None
    st = mem.setdefault("orb", {})
    if st.get("day") != day or "done" not in st:
        st.clear()
        st.update(day=day, trades=0, done=False, side=None)
    return st


def gap_pct(bars, st):
    """The opening gap in % (session open against the previous session's close), once a day."""
    if "gap" in st:
        return st["gap"]
    s = ind.session_bars(bars)
    if not s:
        return None
    today = ind._ny(s[0]["t"]).date()
    prev = None
    for b in reversed(bars):
        ny = ind._ny(b["t"])
        if ny.date() < today and (9, 30) <= (ny.hour, ny.minute) < (16, 0):
            prev = b["c"]
            break
    st["gap"] = (s[0]["o"] / prev - 1) * 100 if prev else None
    return st["gap"]


def size(ctx, sym, money):
    """At most `money`, and no more than the guard's risk rule allows."""
    rules = ctx["rules"]
    risk = rules.get("risk")
    if not risk:
        return money
    cls = "crypto" if "/" in sym else "us_equity"
    room = risk.get("max_floor_risk", 0.5) * (ctx["equity"] - ctx.get("floor", rules["death_equity"]))
    held = sum(p["market_value"] * guard.shock_pct(s, "crypto" if "/" in s else "us_equity") / 100.0
               for s, p in ctx["positions"].items())
    shock = guard.shock_pct(sym, cls) / 100.0
    return max(0.0, min(money, (room - held) / shock * 0.98 if shock else money))


def decide(ctx):
    c = config(ctx["params"])
    under, mem = c["under"], ctx["memory"]
    bars = ctx["bars"].get(under, [])
    if not ctx["market_open"] or not bars:
        return []
    st = day_state(mem, bars)
    mtc = ctx["minutes_to_close"]
    target = ctx.get("target")
    counted = False
    if target:
        # The day's target is the first one seen today: once equity reaches it the guard
        # counts it and ctx["target"] moves on to the next one ($101 -> $102), which would
        # keep the 3x ETF two per cent above the raised death line (8 Dec 2026).
        day_target = st.setdefault("target", target)
        # The guard ends the executor's part on that tick ("target reached" event), so the
        # next decide() can see equity back under the day's target (9 Dec: $102.01, then
        # $101.96 and no sale): a moved-on target means the day's one was reached.
        counted = target > day_target
        target = day_target
        if counted and c["after_target"] == "flat":
            st["done"] = True
    px = ctx["prices"].get(under, bars[-1]["c"])
    rng = ind.opening_range(bars, c["range_min"])
    orders = []

    # ---- exits
    for s, pos in ctx["positions"].items():
        pnl = pos["unrealized_pl"] / pos["cost"] * 100 if pos.get("cost") else 0.0
        why = None
        if mtc is not None and mtc <= c["flat_before_close_min"]:
            why = "out before the close (%.2f%%)" % pnl
        elif target and c["after_target"] == "flat" and (
                counted or ctx["equity"] >= target * (1 + c["target_buffer_pct"] / 100.0)):
            why = "target $%.2f reached: equity $%.2f, flat for the day" % (target, ctx["equity"])
            st["done"] = True
        elif s not in (c["long"], c["short"]):
            why = "not an ORB position (%.2f%%)" % pnl
        elif pnl <= -c["stop_loss_pct"]:
            why = "stop-loss %.2f%%" % pnl
        elif rng and c["stop"] != "none":
            last = bars[-1]["c"]
            longside = s == c["long"]
            back = rng["mid"] if c["stop"] == "mid" else (rng["low"] if longside else rng["high"])
            if (last <= back) if longside else (last >= back):
                why = "%s back at %.2f (range %.2f-%.2f), %.2f%%" % (under, last, rng["low"], rng["high"], pnl)
        if why:
            orders.append({"symbol": s, "side": "sell", "qty": "all", "reason": "orb: " + why})
            if st.get("exiting") != s:  # count a trade once, when it ends (an unfilled buy is no trade)
                st["exiting"] = s
                st["trades"] += 1
                st["side"] = "long" if s == c["long"] else "short"
    if ctx["positions"] or orders:
        return orders
    st["exiting"] = None

    # ---- entry
    if st["done"] or st["trades"] >= c["max_trades"] or not rng:
        return []
    if mtc is None or mtc <= c["last_entry_min"]:
        return []
    if target and ctx["equity"] >= target:
        return []
    five = [b for b in ind.resample(ind.session_bars(bars), c["confirm_tf"]) if b["t"] > rng["end"]]
    if not five:
        return []
    close = five[-1]["c"]
    up = close > rng["high"] * (1 + c["buffer_pct"] / 100.0)
    down = close < rng["low"] * (1 - c["buffer_pct"] / 100.0)
    if not (up or down):
        return []
    side = "long" if up else "short"
    if side == st.get("side"):  # stopped out on this side already: only the other side may follow
        return []
    if c["dir_filter"] == "gap":
        gap = gap_pct(bars, st)
        if gap is not None and ((up and gap < 0) or (down and gap > 0)):
            return []
    edge = rng["high"] if up else rng["low"]
    if abs(px / edge - 1) * 100 > c["max_chase_pct"]:
        return []
    if c["vwap_filter"]:
        vw = ind.vwap(bars)
        if vw and ((up and px < vw) or (down and px > vw)):
            return []
    if c["er_min"]:
        allb = ind.resample(ind.session_bars(bars), c["confirm_tf"])
        er = ind.efficiency_ratio([b["c"] for b in allb], min(c["er_bars"], len(allb) - 1))
        if er is None or er < c["er_min"]:
            return []
    sym = c["long"] if up else c["short"]
    if sym in ctx["pending"]:
        return []
    amount = int(size(ctx, sym, (ctx["cash"] - 0.01) * c["fraction"]) * 100) / 100.0
    if amount < ctx["rules"]["min_order_usd"]["us_equity"]:
        return []
    return [{"symbol": sym, "side": "buy", "notional": amount,
             "reason": "orb: %s closed %.2f %s the %d-min range %.2f-%.2f (trade %d)" % (
                 under, close, "above" if up else "below", c["range_min"], rng["low"], rng["high"], st["trades"] + 1)}]
