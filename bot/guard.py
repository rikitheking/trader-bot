"""The guard: the rules of the game, which the strategy cannot change.

The bot plays with a virtual $10 inside a larger Alpaca paper account. At
genesis the guard records the account's equity minus $10 as the offset; from
then on the bot's cash is the account's cash minus the offset, and its equity
is that cash plus the market value of the positions. The bot must be the only
thing trading on this paper account.
"""
import datetime as dt
import json
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TICKER = re.compile(r"^[A-Z]{1,5}(\.[A-Z])?$")
PAIR = re.compile(r"^[A-Z0-9]{2,10}/USD$")


class GuardError(Exception):
    pass


def _home():
    """The bot's folder: BOT_HOME ("" = the Trend bot at the root, "crypto", "pro"). A retired
    bot's status.json may name its successor in "moved_to" (the Scalping bot's environment
    still sets BOT_HOME=fast; since 8 Dec 2026 that account is the Profi bot's, in pro/)."""
    home = os.environ.get("BOT_HOME", "").strip().strip("/")
    try:
        with open(os.path.join(ROOT, home, "state", "status.json"), encoding="utf-8") as fh:
            moved = json.load(fh).get("moved_to")
        if moved:
            return moved.strip().strip("/")
    except (OSError, ValueError, AttributeError):
        pass
    return home


HOME = _home()


def rel(*parts):
    """A bot file's path relative to the repository root (rules, state, strategy, logs, journal)."""
    return os.path.join(HOME, *parts) if HOME else os.path.join(*parts)


def path(*parts):
    return os.path.join(ROOT, rel(*parts))


def load(rel, default=None):
    try:
        with open(path(rel), encoding="utf-8") as fh:
            return json.load(fh)
    except FileNotFoundError:
        return default


def save(rel, obj):
    full = path(rel)
    os.makedirs(os.path.dirname(full), exist_ok=True)
    tmp = full + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, indent=2)
        fh.write("\n")
    os.replace(tmp, full)


RULES = load("rules.json")


def now_utc():
    return dt.datetime.now(dt.timezone.utc)


def iso(t):
    return t.astimezone(dt.timezone.utc).isoformat(timespec="seconds")


def parse(ts):
    return dt.datetime.fromisoformat(ts.replace("Z", "+00:00"))


# ---------------------------------------------------------------- genesis and the bot's money

def genesis():
    return load("state/genesis.json")


def init_genesis(acct, positions):
    g = genesis()
    if g:
        return g
    if not str(acct.get("account_number", "")).startswith("PA"):
        raise GuardError("not a paper account")
    if positions:
        raise GuardError("the paper account already holds positions; genesis needs a clean account")
    equity = float(acct["equity"])
    g = {
        "created_at": iso(now_utc()),
        "account_number": acct["account_number"],
        "account_equity_at_start": equity,
        "offset": round(equity - RULES["start_equity"], 2),
        "start_equity": RULES["start_equity"],
    }
    save("state/genesis.json", g)
    life = load("state/status.json", {}).get("life")
    save("state/status.json", dict({"alive": True, "born": g["created_at"], "milestones_passed": 0, "history": []},
                                   **({"life": life} if life else {})))
    return g


def check_account(acct, g):
    if acct.get("account_number") != g["account_number"]:
        raise GuardError("wrong account %s (genesis is %s)" % (acct.get("account_number"), g["account_number"]))
    if not str(acct["account_number"]).startswith("PA"):
        raise GuardError("not a paper account")
    if acct.get("trading_blocked") or acct.get("account_blocked"):
        raise GuardError("the account is blocked")


def bot_view(acct, positions, g, open_orders=()):
    """The bot's cash, equity and positions.

    Equity is cash plus positions, nothing else: an unfilled buy is not a loss.
    The unfilled part of open buys is only taken off `available`, the cash that
    new buys may still spend, so the same dollars cannot be spent twice.
    """
    cash = float(acct["cash"]) - g["offset"]
    reserved = 0.0
    for o in open_orders:
        if o.get("side") != "buy":
            continue
        filled = float(o.get("filled_qty") or 0) * float(o.get("filled_avg_price") or 0)
        if o.get("notional"):
            total = float(o["notional"])
        elif o.get("qty") and o.get("limit_price"):
            total = float(o["qty"]) * float(o["limit_price"])
        else:
            continue
        reserved += max(0.0, total - filled)
    pos = {}
    value = 0.0
    for p in positions:
        mv = float(p["market_value"])
        pos[p["symbol"]] = {
            "qty": float(p["qty"]),
            "market_value": mv,
            "avg_entry": float(p["avg_entry_price"]),
            "cost": float(p["cost_basis"]),
            "unrealized_pl": float(p["unrealized_pl"]),
            "price": float(p["current_price"]),
        }
        value += mv
    return {"cash": round(cash, 4), "available": round(cash - reserved, 4),
            "equity": round(cash + value, 4), "positions": pos}


# ---------------------------------------------------------------- death and milestones

def milestone_required(k):
    """Milestone k's target: start + first_cents x growth^(k-1) cents, or with
    first_pct, start x (1 + first_pct x growth^(k-1) / 100)."""
    m = RULES["milestones"]
    if "first_pct" in m:
        return round(RULES["start_equity"] * (1 + m["first_pct"] * (m["growth"] ** (k - 1)) / 100.0), 2)
    return round(RULES["start_equity"] + m["first_cents"] * (m["growth"] ** (k - 1)) / 100.0, 2)


def milestone_deadline(g, k, status=None):
    """Every period_days from milestones.anchor if set, else from the bot's birth;
    each postponement (status["postponed"]) moves it one period later."""
    m = RULES["milestones"]
    k = k + (status or {}).get("postponed", 0)
    base = parse(m["anchor"]) if m.get("anchor") else parse(g["created_at"])
    if not m.get("weekdays_only"):
        return base + dt.timedelta(days=m["period_days"] * k)
    t, steps = base, 0  # count only Monday-Friday (stock bots cannot trade at weekends)
    while steps < k * m["period_days"]:
        t += dt.timedelta(days=1)
        if t.weekday() < 5:
            steps += 1
    return t


def death_floor(status):
    """Death line: death_equity, raised by every milestone reached when floor_below_pct is set,
    or trailing the peak equity by trailing_death_pct (bots without milestones)."""
    return max(RULES["death_equity"], status.get("floor", 0.0))


def next_milestone(g, status):
    """The next target, or None for a bot without milestones (rules trailing_death_pct)."""
    if not RULES.get("milestones"):
        return None
    k = status.get("milestones_passed", 0) + 1
    return {"number": k, "required": milestone_required(k), "deadline": iso(milestone_deadline(g, k, status))}


def evaluate(g, equity, when=None, persist=True):
    """Apply the death rule and every milestone whose deadline has passed."""
    status = load("state/status.json") or {"alive": True, "born": g["created_at"], "milestones_passed": 0, "history": []}
    if not status.get("alive", True):
        return status
    when = when or now_utc()
    trail = RULES.get("trailing_death_pct")
    if trail:  # no targets: death trails the highest equity reached (owner, 7 Dec 2026)
        status["peak"] = round(max(status.get("peak", RULES["start_equity"]), equity), 4)
        status["floor"] = max(status.get("floor", 0.0), round(status["peak"] * (1 - trail / 100.0), 2))
    m = RULES.get("milestones") or {}
    if equity < death_floor(status):
        status.update(alive=False, died_at=iso(when),
                      reason="equity $%.4f fell below $%.2f" % (equity, death_floor(status)))
    below = m.get("floor_below_pct")
    while below is not None and status.get("alive", True):
        # Ratchet: a milestone counts the moment it is reached, and its level
        # (minus floor_below_pct) becomes the new death line.
        k = status.get("milestones_passed", 0) + 1
        need = milestone_required(k)
        if equity < need or when >= milestone_deadline(g, k, status):
            break
        status["milestones_passed"] = k
        status["floor"] = round(need * (1 - below / 100.0), 2)
        status.setdefault("history", []).append({"milestone": k, "required": need, "equity": round(equity, 4),
                                                 "at": iso(when), "passed": True, "new_floor": status["floor"]})
    for ch in RULES.get("challenges", []):
        done = status.setdefault("challenges_done", [])
        if not status.get("alive", True) or ch["name"] in done or when < parse(ch["by"]):
            continue
        done.append(ch["name"])
        passed = equity >= ch["min_equity"]
        status.setdefault("history", []).append({"challenge": ch["name"], "required": ch["min_equity"],
                                                 "equity": round(equity, 4), "at": iso(when), "passed": passed})
        if not passed:
            status.update(alive=False, died_at=iso(when),
                          reason="%s missed: $%.4f < $%.2f by %s" % (ch["name"], equity, ch["min_equity"], ch["by"]))
    if status.get("alive", True) and m:
        while True:
            k = status.get("milestones_passed", 0) + 1
            if when < milestone_deadline(g, k, status):
                break
            need = milestone_required(k)
            min_active = m.get("min_active_hours")
            active = status.get("active_by_period", {}).get(str(k), 0.0)
            if min_active is not None and active < min_active * 3600:
                # The bot could not work enough before this deadline (no quota, budget or
                # sessions): the deadline moves one period on instead of killing it.
                status["postponed"] = status.get("postponed", 0) + 1
                status.setdefault("active_by_period", {})[str(k)] = 0.0
                status.setdefault("history", []).append({"milestone": k, "postponed": True, "at": iso(when),
                                                         "active_hours": round(active / 3600, 2)})
                continue
            entry = {"milestone": k, "required": need, "equity": round(equity, 4), "at": iso(when)}
            if equity >= need:
                status["milestones_passed"] = k
                if below is not None:
                    status["floor"] = round(need * (1 - below / 100.0), 2)
                    entry["new_floor"] = status["floor"]
                status.setdefault("history", []).append(dict(entry, passed=True))
            else:
                status.setdefault("history", []).append(dict(entry, passed=False))
                status.update(alive=False, died_at=iso(when),
                              reason="milestone %d missed: $%.4f < $%.2f" % (k, equity, need))
                break
    status["last_check"] = {"at": iso(when), "equity": round(equity, 4)}
    if persist:
        save("state/status.json", status)
    return status


def add_active(seconds):
    """Record time the bot could trade, toward the next milestone (see min_active_hours)."""
    if seconds <= 0:
        return
    status = load("state/status.json")
    if not status or not status.get("alive", True):
        return
    k = str(status.get("milestones_passed", 0) + 1)
    by = status.setdefault("active_by_period", {})
    by[k] = round(by.get(k, 0.0) + seconds, 1)
    save("state/status.json", status)


# ---------------------------------------------------------------- orders

def shock_pct(sym, cls):
    """The drop the risk rule assumes for a symbol: per asset class, times leveraged_mult for leveraged ETFs."""
    risk = RULES.get("risk") or {}
    pct = risk.get("shock_pct", {}).get(cls, 1.0)
    return pct * (risk.get("leveraged_mult", 3) if sym in risk.get("leveraged", []) else 1)


def risk_check(sym, cls, notional, view):
    """Size against the death line: if every position (and this buy) fell by its shock_pct,
    the loss must stay within max_floor_risk of the room left above the death line."""
    risk = RULES.get("risk")
    if not risk or "floor" not in view:
        return None
    room = view["equity"] - view["floor"]
    at_risk = notional * shock_pct(sym, cls) / 100.0
    for s, p in view["positions"].items():
        at_risk += p["market_value"] * shock_pct(s, "crypto" if "/" in s else "us_equity") / 100.0
    allowed = risk.get("max_floor_risk", 0.5) * room
    if at_risk > allowed:
        return ("risk: a %.1f%% drop would cost $%.2f, more than %.0f%% of the $%.2f left above the death line"
                % (shock_pct(sym, cls), at_risk, risk.get("max_floor_risk", 0.5) * 100, room))
    return None


def check_order(order, view, asset_info, market_open):
    """None if the order may go, otherwise the reason it may not."""
    sym = order.get("symbol") or ""
    side = order.get("side")
    if not (TICKER.match(sym) or PAIR.match(sym)):
        return "bad symbol %r (stocks like SPY, crypto like BTC/USD)" % sym
    if side not in ("buy", "sell"):
        return "bad side %r" % side
    a = asset_info or {}
    cls = a.get("class")
    if cls not in RULES["allowed_asset_classes"] or not a.get("tradable") or a.get("status") != "active":
        return "%s is not an active, tradable US stock, ETF or crypto pair" % sym
    only = RULES.get("us_equity_only")
    if cls == "us_equity" and only is not None and sym not in only:
        return "%s is not allowed for this bot (stocks/ETFs allowed: %s)" % (sym, ", ".join(only))
    if cls == "us_equity" and RULES.get("stocks_only_when_market_open") and not market_open:
        return "the stock market is closed"
    otype = order.get("type", "market")
    if otype not in ("market", "limit"):
        return "order type %r is not allowed (market or limit)" % otype
    if otype == "limit" and not (isinstance(order.get("limit_price"), (int, float)) and order["limit_price"] > 0):
        return "a limit order needs a positive limit_price"
    if side == "buy":
        notional = order.get("notional")
        if not isinstance(notional, (int, float)):
            return "a buy needs a dollar amount (notional)"
        why = risk_check(sym, cls, notional, view)
        if why:
            return why
        if not a.get("fractionable"):
            return "%s cannot be bought in fractions" % sym
        minimum = RULES["min_order_usd"][cls]
        if notional < minimum:
            return "under the $%.2f minimum order for %s" % (minimum, cls)
        cap = RULES.get("max_exposure_usd")
        available = view.get("available", view["cash"])
        if cap:
            exposure = sum(p.get("market_value", 0.0) for p in view["positions"].values())
            exposure += view["cash"] - available  # buys still being filled
            if exposure + notional > cap:
                return "exposure $%.2f + $%.2f would exceed the $%.0f cap" % (exposure, notional, cap)
        elif notional > available - 0.005:
            return "not enough of the bot's cash ($%.2f available), and margin is off" % available
        return None
    held = view["positions"].get(sym, {}).get("qty", 0.0)
    if held <= 0:
        return "nothing to sell, and short selling is off"
    qty = order.get("qty")
    if qty == "all":
        return None
    if not isinstance(qty, (int, float)) or qty <= 0 or qty > held + 1e-9:
        return "sell quantity %r is more than the %s held (no shorts)" % (qty, held)
    return None
