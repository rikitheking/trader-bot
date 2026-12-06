"""Daily spending ledger for the bots' Claude sessions, kept in budget/<UTC date>.json.

The launcher records what every finished strategist session cost (the session's
usage.cost_usd, an API-price equivalent of what it used) and stops starting new
sessions for the day once the limit is reached.

  python3 -m bot.budget add --session ID --bot crypto --cost 0.83   # once per session
  python3 -m bot.budget status --limit 15     # exit 0 under the limit, 1 at or over it
  python3 -m bot.budget notified              # remember today's over-budget push was sent
"""
import argparse
import datetime as dt
import json
import os
import sys

from bot import guard


def ledger_path(day=None):
    day = day or dt.datetime.now(dt.timezone.utc).date().isoformat()
    return os.path.join(guard.ROOT, "budget", "%s.json" % day)


def load(day=None):
    try:
        with open(ledger_path(day)) as fh:
            return json.load(fh)
    except FileNotFoundError:
        return {"sessions": {}, "notified": False}


def save(data, day=None):
    path = ledger_path(day)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as fh:
        json.dump(data, fh, indent=2)
        fh.write("\n")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("add")
    a.add_argument("--session", required=True)
    a.add_argument("--bot", required=True)
    a.add_argument("--cost", type=float, required=True)
    st = sub.add_parser("status")
    st.add_argument("--limit", type=float, required=True)
    sub.add_parser("notified")
    args = ap.parse_args(argv)
    data = load()
    if args.cmd == "add":
        if args.session in data["sessions"]:
            print("already recorded: %s" % args.session)
            return 0
        data["sessions"][args.session] = {"bot": args.bot, "cost": round(args.cost, 4),
                                          "at": guard.iso(guard.now_utc())}
        save(data)
        print("recorded %s (%s): $%.2f" % (args.session, args.bot, args.cost))
        return 0
    if args.cmd == "notified":
        data["notified"] = True
        save(data)
        return 0
    spent = sum(x["cost"] for x in data["sessions"].values())
    by_bot = {}
    for x in data["sessions"].values():
        by_bot[x["bot"]] = by_bot.get(x["bot"], 0.0) + x["cost"]
    over = spent >= args.limit
    print("%s: spent $%.2f of $%.2f today in %d sessions (%s)%s" % (
        "OVER BUDGET" if over else "OK", spent, args.limit, len(data["sessions"]),
        ", ".join("%s $%.2f" % kv for kv in sorted(by_bot.items())) or "none yet",
        " | NOTIFY the owner once" if over and not data.get("notified") else ""))
    return 1 if over else 0


if __name__ == "__main__":
    sys.exit(main())
