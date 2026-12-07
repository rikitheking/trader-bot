"""Profi bot: trades the strategist's written plans, like a disciplined human trader
(owner, 7 Dec 2026). The strategist (Claude) writes the plans in strategy/params.json
and may rewrite this file; the guard checks every order.

A plan is what a good day trader writes before the open: where to get in, where the
idea is wrong (stop), where to take the money (target), and why. The executor then
runs it without hesitation or hope: each trade risks risk_pct of equity at its stop,
a stop is never widened, a winner gets room (from +trail_after_r R the stop moves to
break-even, then trails 1R under the best price).

params:
  risk_pct          % of equity lost if a plan hits its stop (default 1.0)
  max_positions     plans open at once (3)
  max_position_pct  one position at most this % of equity (60)
  max_chase_pct     no entry once the price ran this far past the trigger (0.4)
  flat_before_close_min   day trades out this many minutes before the close (5)
  daily_stop_r      no new entries once today's closed trades sum to -daily_stop_r R (2.0)
  plans: [{
     "id": "nvda-orb",                  unique, never reused
     "symbol": "NVDA",
     "entry": {"above": 182.50}         buy when the price trades at or above (breakout)
              | {"below": 178.00}       buy when it dips to or under (pullback, above the stop)
              | {"now": true},          buy at once
     "stop": 179.90,                    the idea is wrong here: sell
     "target": 188.00,                  take the money here (null: only the trailing stop)
     "trail_after_r": 1.0,              0 = no trailing
     "valid_until": "2026-12-08T17:00:00Z",   no entry after this (default: 30 min before the close)
     "overnight": false,                true: may be held past the close (swing)
     "why": "gap +4 % on earnings, above VWAP and the premarket high"}]

Long only (shorts are off): a bearish idea uses an inverse ETF (SQQQ, SOXS, SH, PSQ ...).
Plan state in memory["plans"][id]: waiting -> entering -> open -> done (result in R);
memory["results"] keeps the last 50 finished trades for the strategist's review.
"""
import datetime as dt


def _t(s):
    return dt.datetime.fromisoformat(s.replace("Z", "+00:00"))


def protective_stops(view, memory, params):
    """Where the executor leaves stop orders between sessions: each open plan's stop."""
    out = {}
    for pid, st in (memory.get("plans") or {}).items():
        if st.get("state") == "open" and st.get("symbol") in view["positions"]:
            out[st["symbol"]] = st["stop"]
    return out


def decide(ctx):
    p, mem = ctx["params"], ctx["memory"]
    now = ctx["now"]
    prices, pos, pending = ctx["prices"], ctx["positions"], ctx["pending"]
    states = mem.setdefault("plans", {})
    results = mem.setdefault("results", [])
    plans = {x["id"]: x for x in p.get("plans", []) if x.get("id") and x.get("symbol")}
    mtc = ctx["minutes_to_close"]
    closing = ctx["market_open"] and mtc is not None and mtc <= p.get("flat_before_close_min", 5)
    orders = []

    # ---- follow every plan that is entering or open
    owned = set()
    for pid, st in states.items():
        sym = st.get("symbol")
        if st.get("state") not in ("entering", "open", "closing"):
            continue
        plan = plans.get(pid, {})
        held = pos.get(sym)
        if st["state"] == "entering":
            if held:
                entry = held["avg_entry"]
                st.update(state="open", entry=entry, r=max(entry - st["stop"], entry * 0.002), best=entry,
                          opened=now.isoformat(timespec="seconds"))
            elif sym not in pending and (now - _t(st["at"])).total_seconds() > 180:
                st["state"] = "waiting"  # the limit expired unfilled: the plan may trigger again
                continue
            else:
                owned.add(sym)
                continue
        if not held:
            if st["state"] in ("open", "closing"):  # sold (stop order, target, or by hand)
                px = prices.get(sym, st.get("last", st.get("entry", 0)))
                r = (px - st["entry"]) / st["r"] if st.get("r") else 0.0
                st.update(state="done", result_r=round(r, 2), closed=now.isoformat(timespec="seconds"))
                results.append({"id": pid, "symbol": sym, "r": st["result_r"],
                                "pct": round((px / st["entry"] - 1) * 100, 2), "closed": st["closed"]})
                del results[:-50]
            continue
        owned.add(sym)
        px = prices.get(sym, held["price"])
        st["last"] = px
        if st["state"] == "closing":  # the sell did not go through (blocked, rejected): try again
            if sym not in pending and (ctx["market_open"] or "/" in sym):
                orders.append({"symbol": sym, "side": "sell", "qty": "all", "reason": "plan %s: close again" % pid})
            continue
        if plan.get("stop") and plan["stop"] > st["stop"]:
            st["stop"] = plan["stop"]  # the strategist may raise a stop, never lower it
        st["best"] = max(st.get("best", px), px)
        trail = plan.get("trail_after_r", st.get("trail_after_r", 1.0))
        if trail and st["best"] >= st["entry"] + trail * st["r"]:
            st["stop"] = max(st["stop"], st["entry"], st["best"] - st["r"])
        target = plan.get("target", st.get("target"))
        why = None
        if px <= st["stop"]:
            why = "stop %.2f" % st["stop"]
        elif target and px >= target:
            why = "target %.2f" % target
        elif closing and not plan.get("overnight", st.get("overnight")):
            why = "day trade, out before the close"
        if why and (ctx["market_open"] or "/" in sym):
            orders.append({"symbol": sym, "side": "sell", "qty": "all",
                           "reason": "plan %s: %s (%+.2fR)" % (pid, why, (px - st["entry"]) / st["r"])})
            st["state"] = "closing"
    for sym, held in pos.items():
        if sym not in owned and sym not in pending and ctx["market_open"]:
            orders.append({"symbol": sym, "side": "sell", "qty": "all", "reason": "no plan holds %s" % sym})
    if orders or not ctx["market_open"] or closing:
        return orders

    # ---- entries
    for pid in [k for k, st in states.items() if k not in plans and st.get("state") in ("waiting", "done")]:
        del states[pid]  # the plan left params: forget it (its result stays in memory["results"])
    today = now.date().isoformat()
    day_r = sum(x["r"] for x in results if x.get("closed", "")[:10] == today)
    if day_r <= -p.get("daily_stop_r", 2.0):
        mem["stopped_today"] = today  # a pro stops after a bad day instead of trading to win it back
        return orders
    busy = sum(1 for st in states.values() if st.get("state") in ("entering", "open", "closing"))
    for pid, plan in plans.items():
        if busy >= p.get("max_positions", 3):
            break
        st = states.setdefault(pid, {"state": "waiting", "symbol": plan["symbol"]})
        sym = plan["symbol"]
        if st["state"] != "waiting" or sym in pos or sym in pending or sym not in prices:
            continue
        until = _t(plan["valid_until"]) if plan.get("valid_until") else None
        if (until and now > until) or (until is None and (mtc is None or mtc < 30)):
            continue
        px, stop, e = prices[sym], float(plan.get("stop") or 0), plan.get("entry") or {}
        if not stop or px <= stop:
            continue
        chase = p.get("max_chase_pct", 0.4) / 100.0
        if "above" in e:
            go = e["above"] <= px <= e["above"] * (1 + chase)
        elif "below" in e:
            go = px <= e["below"]
        else:
            go = bool(e.get("now"))
        if not go:
            continue
        risk_usd = ctx["equity"] * p.get("risk_pct", 1.0) / 100.0
        notional = risk_usd * px / (px - stop)
        notional = min(notional, ctx["equity"] * p.get("max_position_pct", 60) / 100.0,
                       ctx.get("available", ctx["cash"]) - 0.01)
        notional = int(notional * 100) / 100.0
        if notional < ctx["rules"]["min_order_usd"]["us_equity"]:
            continue
        orders.append({"symbol": sym, "side": "buy", "notional": notional,
                       "reason": "plan %s: %s %.2f, stop %.2f, target %s, risk $%.2f (%s)" % (
                           pid, "now" if e.get("now") else ("above" if "above" in e else "dip to"),
                           px, stop, plan.get("target"), risk_usd, plan.get("why", "")[:80])})
        st.update(state="entering", symbol=sym, stop=stop, target=plan.get("target"),
                  trail_after_r=plan.get("trail_after_r", 1.0), overnight=plan.get("overnight", False),
                  at=now.isoformat(timespec="seconds"))
        busy += 1
    return orders
