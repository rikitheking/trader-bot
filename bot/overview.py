"""What the launcher needs, in one look: every bot's status and whether it needs a session.

  python3 -m bot.overview

A bot gets a session when it is alive and has something to trade: the Kripto
bot always (crypto never closes); a stock bot while the US market is open or
opens within 45 minutes, or at any time if its params trade crypto.
"""
import datetime as dt
import json
import os
import sys

from bot import alpaca, guard

BOTS = [
    # name, folder, BOT_HOME, environment, instructions, crypto-only
    ("Trend bot", "", "", "env_01RaYqnrR5YCEc38MBQZYgcR", "STRATEGIST.md", False),
    # Profi bot took over the Scalping bot's paper account and environment on 7 Dec 2026
    # (Alpaca allows 3 paper accounts); the Scalping bot (fast/) is retired.
    ("Profi bot", "pro", "pro", "env_01TSs3yCK1nyDZoLNhQ7HVqF", "pro/STRATEGIST.md", False),
    ("Kripto bot", "crypto", "crypto", "env_01KVnwc3RYJYyB577jb7SzUk", "crypto/STRATEGIST.md", True),
]


def read(folder, rel):
    try:
        with open(os.path.join(guard.ROOT, folder, rel)) as fh:
            return json.load(fh)
    except FileNotFoundError:
        return {}


def main():
    clock = alpaca.clock()
    now = guard.now_utc()
    to_open = (guard.parse(clock["next_open"]) - now).total_seconds() / 60.0
    stocks_soon = bool(clock["is_open"]) or to_open <= 45
    print("US market %s (next open in %.0f min)" % ("OPEN" if clock["is_open"] else "closed", to_open))
    rows = []
    for name, folder, home, env, instructions, crypto_only in BOTS:
        status = read(folder, "state/status.json")
        params = read(folder, "strategy/params.json")
        alive = status.get("alive", True)
        obituary = os.path.exists(os.path.join(guard.ROOT, folder, "journal", "obituary.md"))
        trades_crypto = crypto_only or bool(params.get("crypto"))
        if not alive:
            launch, why = (False, "dead") if obituary else (True, "dead, needs its obituary")
        elif trades_crypto or stocks_soon:
            launch, why = True, "crypto 24/7" if trades_crypto else "market open or opening soon"
        else:
            launch, why = False, "market closed and no crypto"
        rows.append({"bot": name, "alive": alive, "launch": launch, "why": why, "bot_home": home,
                     "environment_id": env, "instructions": instructions,
                     "last_equity": (status.get("last_check") or {}).get("equity")})
        print("%-12s alive=%-5s launch=%-5s (%s) last equity %s" % (
            name, alive, launch, why, rows[-1]["last_equity"]))
    all_dead = all(not r["alive"] and not r["launch"] for r in rows)
    if all_dead:
        print("ALL BOTS DEAD")
    print(json.dumps({"bots": rows, "all_dead": all_dead}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
