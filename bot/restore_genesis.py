"""Rebuild a lost state/genesis.json from the paper account's fills (owner's tool).

  BOT_HOME=crypto python3 -m bot.restore_genesis --born 2026-12-06T08:20:00Z           # show
  BOT_HOME=crypto python3 -m bot.restore_genesis --born 2026-12-06T08:20:00Z --write   # save

For a life that was born and traded, but whose genesis.json was lost before it
was pushed: the guard then refuses a new genesis, because the account holds
that life's positions. The bot must have been the only trader on the account
since --born, and the account must have been clean (cash only) at --born.

Cash at birth = account cash now, minus what every fill since --born moved
(buys spend qty x price, sells bring it in). Crypto fees are taken in the coin
bought (they lower the position, not the cash). offset = cash at birth - start_equity,
as init_genesis would have set. Checked on the Trend bot's life 1: 2 cents off.
"""
import argparse
import sys

from bot import alpaca, guard


def fills_since(after):
    out, token = [], None
    while True:
        params = {"after": after, "direction": "asc", "page_size": 100}
        if token:
            params["page_token"] = token
        page = alpaca._call("GET", alpaca.TRADING, "/v2/account/activities/FILL", params) or []
        out.extend(page)
        if len(page) < 100:
            return out
        token = page[-1]["id"]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--born", required=True, help="UTC time just before the life's first order")
    ap.add_argument("--write", action="store_true", help="save state/genesis.json (and born in status.json)")
    args = ap.parse_args(argv)

    if guard.genesis():
        print("genesis.json exists already; nothing to restore.")
        return 1
    acct = alpaca.account()
    if not str(acct.get("account_number", "")).startswith("PA"):
        print("not a paper account")
        return 1
    cash_now = float(acct["cash"])
    moved = 0.0
    for f in fills_since(args.born):
        value = float(f["qty"]) * float(f["price"])
        moved += -value if f["side"] == "buy" else value
        print("  %s %-4s %-8s qty %s @ %s = $%.2f" % (f["transaction_time"][:19], f["side"], f["symbol"], f["qty"], f["price"], value))
    cash_birth = cash_now - moved
    offset = round(cash_birth - guard.RULES["start_equity"], 2)
    print("account %s: cash now $%.2f, fills moved $%+.2f -> cash at birth $%.2f, offset %.2f"
          % (acct["account_number"], cash_now, moved, cash_birth, offset))
    pos = alpaca.positions()
    view = guard.bot_view(acct, pos, {"offset": offset})
    print("the bot now: equity $%.2f, cash $%.2f, %s" % (view["equity"], view["cash"],
          ", ".join("%s $%.2f" % (s, p["market_value"]) for s, p in view["positions"].items()) or "no positions"))
    if not args.write:
        print("Dry run. Add --write to save.")
        return 0
    g = {"created_at": guard.iso(guard.parse(args.born)), "account_number": acct["account_number"],
         "account_equity_at_start": round(cash_birth, 2), "offset": offset,
         "start_equity": guard.RULES["start_equity"],
         "restored": {"at": guard.iso(guard.now_utc()), "how": "bot.restore_genesis from fills since born"}}
    guard.save("state/genesis.json", g)
    status = guard.load("state/status.json", {})
    status.setdefault("alive", True)
    status["born"] = g["created_at"]
    status.setdefault("milestones_passed", 0)
    status.setdefault("history", [])
    guard.save("state/status.json", status)
    print("Saved %s and born in status.json." % guard.rel("state/genesis.json"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
