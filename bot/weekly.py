"""Weekly report: every bot's equity against simply holding QQQ (and BTC for Kripto).

  python3 -m bot.weekly            # this week (since Monday 00:00 UTC)
  python3 -m bot.weekly --since 2026-12-07

For each bot it compares equity at the start of the period (the last tick
before it, or $100 at birth if the life began later) with its latest equity,
and what the same dollars would have done held in QQQ over the same span.
The life line does the same since the current life was born. Equity comes
from each bot's logs/ ticks and state/status.json (pushed by its sessions);
prices come from Alpaca market data (any key works).
"""
import argparse
import datetime as dt
import glob
import json
import os

from bot import alpaca, guard
from bot.overview import BOTS


def ticks(folder):
    """[(datetime, equity)] from a bot's logs, oldest first."""
    out = []
    for path in sorted(glob.glob(os.path.join(guard.ROOT, folder, "logs", "*.jsonl"))):
        with open(path) as fh:
            for line in fh:
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                if row.get("type") == "tick" and row.get("equity") is not None and row.get("t"):
                    out.append((guard.parse(row["t"]), float(row["equity"])))
    out.sort()
    return out


def read(folder, rel):
    try:
        with open(os.path.join(guard.ROOT, folder, rel)) as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


def price_at(series, when):
    """Close of the last bar at or before `when` (first bar if none before)."""
    best = None
    for b in series:
        if guard.parse(b["t"]) <= when:
            best = b["c"]
        else:
            break
    if best is None and series:
        best = series[0]["o"]
    return best


def bench(symbol, start, end, cache):
    """Percent change of `symbol` between two instants, from 1-minute bars."""
    have = cache.get(symbol)
    # the cache is shared by every bot's week and life: refetch when this start is older
    # than the cached series (a life that began before the week got the week's first bar)
    if not have or guard.parse(have[0]["t"]) > start:
        frm = guard.iso(start - dt.timedelta(days=4))
        if alpaca.is_crypto(symbol):
            cache[symbol] = alpaca.bars([symbol], frm, timeframe="1Min").get(symbol, [])
        else:
            # SIP is free only up to 15 minutes ago; IEX is enough for a close-to-close check
            cache[symbol] = alpaca.bars([symbol], frm, timeframe="1Min", feed="iex").get(symbol, [])
    series = cache[symbol]
    a, b = price_at(series, start), price_at(series, end)
    if not a or not b:
        return None
    return (b / a - 1.0) * 100.0


def span(rows, born, start, status):
    """(start_time, start_equity, end_time, end_equity) for the period from `start`."""
    if born and born >= start:
        t0, e0 = born, 100.0
    else:
        before = [r for r in rows if r[0] <= start]
        after = [r for r in rows if r[0] > start]
        if before:
            t0, e0 = start, before[-1][1]
        elif after:
            t0, e0 = after[0]
        else:
            return None
    t1, e1 = rows[-1] if rows else (t0, e0)
    last = status.get("last_check") or {}
    if last.get("at") and last.get("equity") is not None and guard.parse(last["at"]) > t1:
        t1, e1 = guard.parse(last["at"]), float(last["equity"])
    return t0, e0, t1, e1


def line(label, sp, symbols, cache):
    t0, e0, t1, e1 = sp
    out = "  %s: $%.2f -> $%.2f (%+.2f %%)" % (label, e0, e1, (e1 / e0 - 1) * 100)
    for sym in symbols:
        b = bench(sym, t0, t1, cache)
        if b is None:
            out += " | %s: nema podataka" % sym
        else:
            held = e0 * (1 + b / 100.0)
            out += " | drzanje %s: $%.2f (%+.2f %%), razlika %+.2f $" % (sym, held, b, e1 - held)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--since", help="period start, YYYY-MM-DD (UTC); default this Monday")
    args = ap.parse_args(argv)
    now = guard.now_utc()
    if args.since:
        start = dt.datetime.strptime(args.since, "%Y-%m-%d").replace(tzinfo=dt.timezone.utc)
    else:
        monday = (now - dt.timedelta(days=now.weekday())).date()
        start = dt.datetime(monday.year, monday.month, monday.day, tzinfo=dt.timezone.utc)
    cache = {}
    print("Tjedni pregled od %s UTC (sada %s UTC)" % (start.strftime("%Y-%m-%d"), now.strftime("%Y-%m-%d %H:%M")))
    for name, folder, _home, _env, _instr, crypto_only in BOTS:
        status = read(folder, "state/status.json")
        genesis = read(folder, "state/genesis.json")
        born = guard.parse(status.get("born") or genesis.get("created_at")) if (status.get("born") or genesis.get("created_at")) else None
        rows = [r for r in ticks(folder) if not born or r[0] >= born]
        symbols = ["QQQ", "BTC/USD"] if crypto_only else ["QQQ"]
        state = "ziv" if status.get("alive", True) else "MRTAV"
        extra = ""
        if status.get("peak"):
            extra += ", vrh $%.2f" % status["peak"]
        if status.get("floor"):
            extra += ", smrt ispod $%.2f" % status["floor"]
        print("%s (zivot %s, %s%s)" % (name, status.get("life", "?"), state, extra))
        week = span(rows, born, start, status)
        if week:
            print(line("tjedan", week, symbols, cache))
        if born:
            life = span(rows, born, born, status)
            if life:
                print(line("zivot od %s" % born.strftime("%d.%m."), life, symbols, cache))


if __name__ == "__main__":
    main()
