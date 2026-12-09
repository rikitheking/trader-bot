"""The executor: runs the strategy in a loop, every order through the guard.

  python3 -m bot.executor --status                       # alive? equity, next milestone
  python3 -m bot.executor --dry-run                      # one decision, nothing sent, nothing written
  python3 -m bot.executor --holder ID --minutes 9.5      # trade (needs the lease)

Crypto trades around the clock; stocks only while the US market is open.
Exit codes: 0 ran, 3 the bot is dead, 4 lease not held or expired, 5 guard or setup
error, 6 an event the strategist should look at now (a drop, closeness to the death
line, a target reached, an order or strategy error).

Orders: market (default) or limit ({"type": "limit", "limit_price": ...}); open limit
orders the bot placed are cancelled after params limit_ttl_s (default 60 s).
strategy/params.json is read again whenever it changes, so a plan or setting the
strategist writes takes effect at the next tick, without restarting the chunk.
params smart_orders {"buy": "mid", "max_tries": 2} (owner, 7 Dec 2026): a market buy
from the strategy goes out as a limit at the quote's middle; if it has not filled when
it expires, the next try is a limit at the ask (fills like a market order, but never
above the ask), and after max_tries in 5 minutes a market order. Sells stay market
orders (a stop must not wait). Every order's log line carries the bid and ask at the
time, so python3 -m bot.costs can measure what each fill really cost. When a
chunk ends, the guard leaves protective stop orders on Alpaca for every position
(rules protective_stops), so positions stay protected between sessions; the next
chunk cancels them first.
"""
import argparse
import datetime as dt
import importlib.util
import json
import os
import sys
import time
import uuid

from bot import alpaca, guard, lease

DRY = False


def log(event):
    event = dict(event, t=guard.iso(guard.now_utc()))
    line = json.dumps(event, separators=(",", ":"))
    if DRY:
        print("  [dry] " + line)
        return
    p = guard.path("logs", event["t"][:10] + ".jsonl")
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "a", encoding="utf-8") as fh:
        fh.write(line + "\n")


def orders_logged_today():
    p = guard.path("logs", guard.iso(guard.now_utc())[:10] + ".jsonl")
    try:
        with open(p, encoding="utf-8") as fh:
            return sum(1 for line in fh if '"type":"order"' in line)
    except FileNotFoundError:
        return 0


def load_strategy():
    spec = importlib.util.spec_from_file_location("strategy", guard.path("strategy", "strategy.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def market_data(symbols, market_open, minutes=None, keep=None, long_symbols=None):
    """1-minute bars (the last `keep` per symbol, default 120, fetched over `minutes`)
    and the latest trade and quote, stocks and crypto. Strategies that need more
    history set params bars_minutes / bars_keep, and bars_symbols to fetch that much
    only for the symbols that need it (the bars are re-fetched every minute)."""
    now = guard.now_utc()
    keep = keep or 120
    longs = set(symbols) if not long_symbols else set(symbols) & set(long_symbols)
    raw = {}
    for group, mins in ((sorted(longs), minutes), (sorted(set(symbols) - longs), None)):
        pairs = [s for s in group if alpaca.is_crypto(s)]
        stocks = [s for s in group if not alpaca.is_crypto(s)]
        if pairs:
            raw.update(alpaca.bars(pairs, guard.iso(now - dt.timedelta(minutes=mins or 150))))
        if stocks:
            back = dt.timedelta(minutes=mins) if mins else (dt.timedelta(minutes=150) if market_open else dt.timedelta(days=5))
            raw.update(alpaca.bars(stocks, guard.iso(now - back)))
    bars = {s: [{k: b[k] for k in ("t", "o", "h", "l", "c", "v")} for b in rows][-keep:] for s, rows in raw.items()}
    prices, quotes = latest(symbols)
    return bars, prices, quotes


def latest(symbols):
    """Latest price and quote per symbol.

    Crypto is priced at the quote's mid: the last trade of a thinly traded pair
    can be hours old (seen: UNI/USD, SKY/USD), while the quote is live. So are
    stocks whose last IEX trade is over 2 minutes old, if the spread is under 1%.
    """
    prices, quotes = {}, {}
    for s, snap in alpaca.snapshots(symbols).items():
        q = (snap or {}).get("latestQuote") or {}
        bid, ask = float(q.get("bp") or 0), float(q.get("ap") or 0)
        if bid and ask:
            quotes[s] = (bid, ask)
        trade = (snap or {}).get("latestTrade") or {}
        try:
            trade_age = (guard.now_utc() - guard.parse(trade["t"])).total_seconds()
        except (KeyError, TypeError, ValueError):
            trade_age = 1e9
        if bid and ask and (alpaca.is_crypto(s) or (trade_age > 120 and ask / bid - 1 < 0.01)):
            prices[s] = (bid + ask) / 2.0  # thin stocks (SBIT on IEX): the last trade can be 30 min old
        elif trade.get("p"):
            prices[s] = float(trade["p"])
    return prices, quotes


def revalue(view, prices):
    """The view with positions valued at the latest prices (between account polls)."""
    positions, value = {}, 0.0
    for s, p in view["positions"].items():
        q = dict(p)
        if prices.get(s):
            q["price"] = prices[s]
            q["market_value"] = q["qty"] * prices[s]
            q["unrealized_pl"] = q["market_value"] - q["cost"]
        positions[s] = q
        value += q["market_value"]
    return {"cash": view["cash"], "available": view.get("available", view["cash"]),
            "equity": round(view["cash"] + value, 4), "positions": positions}


def load_ticks(keep_seconds):
    """Per-tick prices from the previous run, if it ended moments ago."""
    saved = guard.load("state/ticks.json") or {}
    if time.time() - saved.get("saved", 0) > 120:
        return {}
    cutoff = time.time() - keep_seconds
    return {s: [t for t in rows if t[0] >= cutoff] for s, rows in saved.get("ticks", {}).items()}


GUARD_STOP = "guard-stop-"
BOT_LIMIT = "bot-lim-"


def cancel_guard_stops():
    for o in alpaca.open_orders():
        if (o.get("client_order_id") or "").startswith(GUARD_STOP):
            try:
                alpaca.cancel_order(o["id"])
            except alpaca.AlpacaError as e:
                log({"type": "protect_error", "symbol": o.get("symbol"), "error": "cancel: %s" % e})


def place_guard_stops(view, floor, params, quotes, levels=None):
    """Protective stops on Alpaca for every position, so that if all of them fired the bot
    would still keep about 20% of its room above the death line. `levels` {sym: price}
    from the strategy's protective_stops() (e.g. plan stops) is used where it is tighter."""
    total = sum(p["market_value"] for p in view["positions"].values())
    if total <= 0:
        return
    pct = 0.8 * (view["equity"] - floor) / total
    if params.get("protective_stop_pct"):
        pct = min(pct, params["protective_stop_pct"] / 100.0)
    pct = max(pct, 0.002)
    for s, p in view["positions"].items():
        bid = (quotes.get(s) or (p["price"], p["price"]))[0] or p["price"]
        stop = bid * (1 - pct)
        if levels and levels.get(s) and stop < levels[s] < bid:
            stop = levels[s]
        cid = GUARD_STOP + uuid.uuid4().hex[:12]
        try:
            if alpaca.is_crypto(s):
                alpaca.submit(s, "sell", qty=fmt_qty(p["qty"]), type="stop_limit", stop_price=stop,
                              limit_price=stop * 0.99, time_in_force="gtc", client_order_id=cid)
            else:
                alpaca.submit(s, "sell", qty=fmt_qty(p["qty"]), type="stop", stop_price=stop,
                              time_in_force="day", client_order_id=cid)
            log({"type": "protect", "symbol": s, "stop": round(stop, 6), "pct": round(pct * 100, 3)})
        except alpaca.AlpacaError as e:
            log({"type": "protect_error", "symbol": s, "error": str(e)})


def fmt_qty(q):
    return ("%.9f" % q).rstrip("0").rstrip(".")


def wait_for_clean_account(pos, minutes):
    """A new life needs a clean account. If every position left from the previous
    life already has an open sell order (e.g. a market sell queued for the open),
    wait up to `minutes` for them to fill. True: the account is clean, be born;
    False: still held, run the next chunk; None: positions nobody is selling."""
    selling = {o["symbol"].replace("/", "") for o in alpaca.open_orders() if o.get("side") == "sell"}
    left = [p["symbol"] for p in pos]
    if not pos or not all(s.replace("/", "") in selling for s in left):
        return None
    print("Not born yet: waiting for the previous life's %s to be sold (open sell orders)." % ", ".join(left))
    deadline = time.time() + 60 * minutes
    while pos and time.time() < deadline:
        time.sleep(20)
        pos = alpaca.positions()
    if pos:
        print("Still held: %s. Run the next chunk; the bot is born once they are sold." % ", ".join(p["symbol"] for p in pos))
        return False
    return True


def summary(view, status, g, start_equity=None):
    nm = guard.next_milestone(g, status) if status.get("alive", True) else None
    parts = ["equity $%.4f" % view["equity"], "cash $%.4f" % view["cash"]]
    if start_equity is not None:
        parts.append("change %+.4f" % (view["equity"] - start_equity))
    held = ", ".join("%s %.8f ($%.2f)" % (s, p["qty"], p["market_value"]) for s, p in view["positions"].items())
    parts.append("positions: " + (held or "none"))
    if nm:
        parts.append("next milestone #%d: $%.2f by %s" % (nm["number"], nm["required"], nm["deadline"]))
        parts.append("death below $%.2f" % guard.death_floor(status))
        for ch in guard.RULES.get("challenges", []):
            if ch["name"] not in status.get("challenges_done", []):
                parts.append("CHALLENGE %s: $%.2f by %s" % (ch["name"], ch["min_equity"], ch["by"]))
    elif status.get("alive", True):
        parts.append("death below $%.2f (peak $%.2f)" % (guard.death_floor(status), status.get("peak", g["start_equity"])))
    else:
        parts.append("DEAD: %s" % status.get("reason"))
    return " | ".join(parts)


def main(argv=None):
    global DRY
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--minutes", type=float, default=9.5)
    ap.add_argument("--holder", default=None, help="lease holder; required to trade")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--status", action="store_true")
    args = ap.parse_args(argv)
    DRY = args.dry_run or args.status
    rules = guard.RULES

    clock = alpaca.clock()
    acct = alpaca.account()
    pos = alpaca.positions()
    g = guard.genesis()
    if g is None:
        if DRY:
            g = {"created_at": guard.iso(guard.now_utc()), "account_number": acct["account_number"],
                 "offset": round(float(acct["equity"]) - rules["start_equity"], 2),
                 "start_equity": rules["start_equity"]}
            print("No genesis yet: the bot has not been born. Showing a fresh $%.2f." % rules["start_equity"])
        else:
            if not (args.holder and lease.held_until(args.holder)):
                print("No lease held by %r. Acquire it first: python3 -m bot.lease acquire --holder ID" % args.holder)
                return 4
            try:
                g = guard.init_genesis(acct, pos)
            except guard.GuardError as e:
                clean = wait_for_clean_account(pos, args.minutes)
                if clean is None:
                    print("GUARD: %s" % e)
                    if pos and guard.load("state/status.json", {}).get("born"):
                        print("This life was born but its genesis.json is missing (lost before a push?). "
                              "The owner restores it: python3 -m bot.restore_genesis --help")
                    return 5
                if not clean:
                    return 0
                acct, pos = alpaca.account(), alpaca.positions()
                g = guard.init_genesis(acct, pos)
            log({"type": "genesis", "offset": g["offset"], "account_equity": g["account_equity_at_start"]})
            print("Born at %s with $%.2f." % (g["created_at"], g["start_equity"]))
    try:
        guard.check_account(acct, g)
    except guard.GuardError as e:
        print("GUARD: %s" % e)
        return 5

    view = guard.bot_view(acct, pos, g)
    status = guard.evaluate(g, view["equity"], persist=not DRY)
    print(("Stocks OPEN until %s" % clock["next_close"][11:16] if clock["is_open"]
           else "Stocks closed (next open %s), crypto only" % clock["next_open"][:16])
          + " | " + summary(view, status, g))
    if args.status:
        return 0 if status.get("alive", True) else 3
    if not status.get("alive", True):
        if not DRY and pos:
            alpaca.close_all()
        return 3

    end = guard.now_utc() + dt.timedelta(minutes=args.minutes)
    if not DRY:
        lease_end = lease.held_until(args.holder) if args.holder else None
        if not lease_end:
            print("No lease held by %r. Acquire it first: python3 -m bot.lease acquire --holder ID" % args.holder)
            return 4
        end = min(end, lease_end - dt.timedelta(seconds=60))
        if end <= guard.now_utc():
            print("The lease ends in under a minute.")
            return 4

    strategy = load_strategy()

    def read_params():
        p = guard.load("strategy/params.json", {})
        if p.get("crypto") == "all":  # every tradable crypto/USD pair, minus params["exclude"]
            p = dict(p, crypto=[s for s in alpaca.crypto_pairs() if s not in p.get("exclude", [])])
        return p

    def params_mtime():
        try:
            return os.path.getmtime(guard.path("strategy", "params.json"))
        except OSError:
            return 0.0

    params = read_params()
    params_seen = params_mtime()
    memory = guard.load("state/memory.json", {})
    assets = {}
    sent = []
    limit_tries = {}  # smart_orders: when each symbol's recent limit buys went out
    smart = params.get("smart_orders") or {}
    today = orders_logged_today()
    start_equity = view["equity"]
    wake_base = None  # the first equity priced like the loop prices it (see the wake check)
    bars, prices, quotes = {}, {}, {}
    last_bars = last_tick_log = last_clock = last_poll = 0.0
    poll_every = rules.get("account_poll_seconds", rules["tick_seconds"])
    keep_ticks = rules.get("tick_history_seconds", 600)
    ticks = load_ticks(keep_ticks)
    force_poll = True
    base_view, pending = view, set()
    n_orders = n_blocked = n_errors = 0
    exit_code = 0
    event = None
    active_s = 0.0
    passed_at_start = status.get("milestones_passed", 0)
    if not DRY and rules.get("protective_stops"):
        cancel_guard_stops()

    while guard.now_utc() < end:
        t0 = time.time()
        try:
            if params_mtime() != params_seen:  # the strategist edited the params (e.g. a new plan): use them now
                params_seen = params_mtime()
                try:
                    params = read_params()
                    smart = params.get("smart_orders") or {}
                    log({"type": "params_reloaded"})
                except ValueError as ex:  # broken JSON: keep the old params until the file changes again
                    log({"type": "strategy_error", "error": "params.json: %s" % ex})
            if time.time() - last_clock >= 60:
                clock = alpaca.clock()
                last_clock = time.time()
            market_open = bool(clock["is_open"])
            if force_poll or time.time() - last_poll >= poll_every:
                acct = alpaca.account()
                pos = alpaca.positions()
                oo = alpaca.open_orders()
                if not DRY:  # the bot's own limit orders expire after limit_ttl_s
                    for o in oo:
                        age = (guard.now_utc() - guard.parse(o["submitted_at"])).total_seconds()
                        if (o.get("client_order_id") or "").startswith(BOT_LIMIT) and age > params.get("limit_ttl_s", 60):
                            try:
                                alpaca.cancel_order(o["id"])
                                log({"type": "limit_expired", "symbol": o["symbol"], "side": o["side"]})
                            except alpaca.AlpacaError:
                                pass
                pending = {o["symbol"] for o in oo}
                pending |= {s.replace("/", "") for s in pending}
                base_view = guard.bot_view(acct, pos, g, oo)
                last_poll = time.time()
                force_poll = False
            symbols = sorted(set(params.get("stocks", [])) | set(params.get("crypto", [])) | set(base_view["positions"])
                             | {x["symbol"] for x in params.get("plans", []) if isinstance(x, dict) and x.get("symbol")})
            if time.time() - last_bars >= 60:
                bars, prices, quotes = market_data(symbols, market_open, params.get("bars_minutes"), params.get("bars_keep"),
                                                     params.get("bars_symbols"))
                last_bars = time.time()
            else:
                p2, q2 = latest(symbols)
                prices.update(p2)
                quotes.update(q2)
            view = revalue(base_view, prices)
            now_s = time.time()
            for s in symbols:
                if s in prices:
                    bid, ask = quotes.get(s, (None, None))
                    rows = ticks.setdefault(s, [])
                    rows.append([round(now_s, 2), prices[s], bid, ask])
                    while rows and rows[0][0] < now_s - keep_ticks:
                        rows.pop(0)
            if view["equity"] < guard.death_floor(status):
                # Confirm with a fresh look at the account before anything final:
                # account and positions are separate requests and can disagree for a moment,
                # and a crypto buy takes the cash before its position shows (9 Dec 2026: three
                # limit buys left "$0.03" for a few seconds and the guard killed Kripto).
                # Look again every 3 s while buys are open (up to ~30 s); if they are still
                # open then, cancel them and look once more.
                log({"type": "death_check", "equity": view["equity"]})
                for attempt in range(11):
                    time.sleep(3)
                    if attempt == 10 and not DRY:
                        for o in oo:
                            if o.get("side") == "buy":
                                try:
                                    alpaca.cancel_order(o["id"])
                                    log({"type": "death_check_cancel", "symbol": o.get("symbol")})
                                except alpaca.AlpacaError:
                                    pass
                        time.sleep(3)
                    acct, pos, oo = alpaca.account(), alpaca.positions(), alpaca.open_orders()
                    base_view = guard.bot_view(acct, pos, g, oo)
                    p2, q2 = latest(symbols)
                    prices.update(p2)
                    quotes.update(q2)
                    view = revalue(base_view, prices)
                    if view["equity"] >= guard.death_floor(status) or not any(o.get("side") == "buy" for o in oo):
                        break
                log({"type": "death_check_done", "equity": view["equity"]})
                last_poll = time.time()
            status = guard.evaluate(g, view["equity"], persist=not DRY)
            if not status.get("alive", True):
                log({"type": "death", "reason": status.get("reason"), "equity": view["equity"]})
                if not DRY and base_view["positions"]:
                    alpaca.close_all()
                exit_code = 3
                break
            floor = guard.death_floor(status)
            view["floor"] = floor
            if not DRY:
                wake = rules.get("wake", {})
                if wake_base is None:
                    # The account values crypto positions its own way, the loop at quote mids;
                    # 9 Dec they were ~0.5 % apart and every Kripto part ended at once with a
                    # false "equity down 0.5 %". Measure the drop from the loop's own first value.
                    wake_base = view["equity"]
                if view["equity"] < wake_base * (1 - wake.get("drop_pct", 0.5) / 100.0):
                    event = "equity down %.2f%% in this chunk" % ((1 - view["equity"] / wake_base) * 100)
                elif floor > rules["death_equity"] and view["equity"] - floor < wake.get("room_usd", 0.3):
                    event = "only $%.2f above the death line" % (view["equity"] - floor)
                elif status.get("milestones_passed", 0) > passed_at_start:
                    event = "target #%d reached, death line now $%.2f" % (status["milestones_passed"], floor)
                if event:
                    log({"type": "event", "event": event, "equity": view["equity"]})
                    exit_code = 6
                    break
            nm = guard.next_milestone(g, status)
            ctx = {
                "now": guard.now_utc(),
                "market_open": market_open,
                "minutes_to_close": ((guard.parse(clock["next_close"]) - guard.now_utc()).total_seconds() / 60.0
                                     if market_open else None),
                "equity": view["equity"], "cash": view["cash"], "positions": view["positions"],
                "available": view.get("available", view["cash"]),
                "prices": prices, "quotes": quotes, "bars": bars, "ticks": ticks,
                "params": params, "rules": rules, "memory": memory, "pending": pending,
                "floor": view.get("floor", rules["death_equity"]),
                "target": (nm or {}).get("required"), "deadline": (nm or {}).get("deadline"),
            }
            try:
                orders = strategy.decide(ctx) or []
            except Exception as e:  # a broken strategy must not crash the guard
                log({"type": "strategy_error", "error": "%s: %s" % (type(e).__name__, e)})
                n_errors += 1
                orders = []
                event = event or "strategy error: %s" % e
            for o in orders:
                sym = o.get("symbol") or ""
                if sym in pending or sym.replace("/", "") in pending:
                    continue
                now_s = time.time()
                sent = [x for x in sent if now_s - x < 60]
                if len(sent) >= rules["max_orders_per_minute"] or today >= rules["max_orders_per_day"]:
                    log({"type": "rate_limited", "symbol": sym})
                    break
                if sym not in assets:
                    try:
                        assets[sym] = alpaca.asset(sym)
                    except alpaca.AlpacaError:
                        assets[sym] = None
                q_now = quotes.get(sym)
                if (smart.get("buy") == "mid" and o.get("side") == "buy" and not o.get("type") and q_now
                        and o.get("notional")):
                    recent = [x for x in limit_tries.get(sym, []) if now_s - x < 300]
                    if len(recent) < smart.get("max_tries", 2):
                        bid, ask = q_now
                        o = dict(o, type="limit", limit_price=ask if recent else (bid + ask) / 2.0,
                                 reason="%s [limit %s]" % (o.get("reason", ""), "ask" if recent else "mid"))
                        limit_tries[sym] = recent + [now_s]
                why = guard.check_order(o, view, assets[sym], market_open)
                record = {k: o.get(k) for k in ("symbol", "side", "notional", "qty", "type", "limit_price", "reason")
                          if o.get(k) is not None}
                if q_now:
                    record["bid"], record["ask"] = q_now
                if why:
                    n_blocked += 1
                    log(dict(record, type="blocked", why=why))
                    continue
                if DRY:
                    log(dict(record, type="would_order", equity=view["equity"]))
                    continue
                try:
                    if o.get("type") == "limit":
                        lp = float(o["limit_price"])
                        cid = BOT_LIMIT + uuid.uuid4().hex[:12]
                        if o["side"] == "buy":
                            amount = int(o["notional"] * 100) / 100.0
                            q = int(amount / lp * 1e9) / 1e9
                            r = alpaca.submit(sym, "buy", qty=fmt_qty(q), type="limit", limit_price=lp, client_order_id=cid)
                            view["available"] = view.get("available", view["cash"]) - amount
                        else:
                            q = view["positions"][sym]["qty"] if o.get("qty") == "all" else o["qty"]
                            r = alpaca.submit(sym, "sell", qty=fmt_qty(q), type="limit", limit_price=lp, client_order_id=cid)
                    elif o["side"] == "sell" and o.get("qty") == "all":
                        r = alpaca.close_position(sym)
                    elif o["side"] == "sell":
                        r = alpaca.submit(sym, "sell", qty=fmt_qty(o["qty"]))
                    else:
                        amount = int(o["notional"] * 100) / 100.0
                        r = alpaca.submit(sym, "buy", notional=amount)
                        view["available"] = view.get("available", view["cash"]) - amount
                    sent.append(now_s)
                    today += 1
                    n_orders += 1
                    pending.add(sym)
                    force_poll = True
                    log(dict(record, type="order", id=(r or {}).get("id"), equity=view["equity"]))
                except alpaca.AlpacaError as e:
                    n_errors += 1
                    log(dict(record, type="order_error", error=str(e)))
                    event = event or "order error on %s: %s" % (sym, str(e)[:120])
            if time.time() - last_tick_log >= 60:
                log({"type": "tick", "equity": view["equity"], "cash": view["cash"], "stocks_open": market_open,
                     "positions": {s: round(p["market_value"], 4) for s, p in view["positions"].items()}})
                last_tick_log = time.time()
        except alpaca.AlpacaError as e:
            n_errors += 1
            log({"type": "api_error", "error": str(e)})
        if DRY:
            break
        if event and exit_code == 0:
            log({"type": "event", "event": event})
            exit_code = 6
            break
        time.sleep(max(0.0, rules["tick_seconds"] - (time.time() - t0)))
        if clock.get("is_open") or params.get("crypto"):
            active_s += time.time() - t0

    if not DRY:
        guard.save("state/memory.json", memory)
        guard.add_active(active_s)
        guard.save("state/ticks.json", {"saved": time.time(), "ticks": ticks})
    acct = alpaca.account()
    pos = alpaca.positions()
    view = guard.bot_view(acct, pos, g)
    status = guard.evaluate(g, view["equity"], persist=not DRY)
    if not DRY and rules.get("protective_stops") and status.get("alive", True) and pos:
        p2, q2 = latest(sorted(view["positions"]))
        quotes.update(q2)
        levels = None
        if hasattr(strategy, "protective_stops"):
            try:
                levels = strategy.protective_stops(view, memory, params)
            except Exception as ex:  # a broken strategy must not cost the generic stops
                log({"type": "strategy_error", "error": "protective_stops: %s" % ex})
        place_guard_stops(view, guard.death_floor(status), params, quotes, levels)
    if event:
        print("EVENT: %s" % event)
    print("Done: %d orders, %d blocked, %d errors | %s" % (n_orders, n_blocked, n_errors,
                                                          summary(view, status, g, start_equity)))
    if exit_code == 0 and not status.get("alive", True):
        exit_code = 3
    if exit_code == 0 and not DRY and not lease.held_until(args.holder):
        exit_code = 4
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
