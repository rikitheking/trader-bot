"""Read-only export of one paper account's broker records, for an independent diagnosis.

Only GET requests: nothing is ordered, cancelled or changed. The account is the one
whose key this environment holds, so run it in each bot's own environment:

    python3 -m bot.export_diag --out diag/trend --since 2026-12-01

Writes into --out:
  orders.json             every order since --since (all statuses, with fills and prices)
  activities.json         account activities (FILL, CFEE, FEE, ...) since --since
  portfolio_history.json  the account's equity curve (1H and 1D bars)
  account.json            a few account fields (identifiers left out)
  positions.json          open positions now
Account numbers and ids are left out; there are no keys in any of it.
"""
import argparse
import json
import os
import re

from bot import alpaca

ACCOUNT_NO = re.compile(r"\bPA[0-9A-Z]{6,}\b")  # fee descriptions name the account

KEEP_ACCOUNT = ("status", "currency", "cash", "equity", "last_equity", "buying_power", "multiplier",
                "pattern_day_trader", "trading_blocked", "account_blocked", "crypto_status",
                "shorting_enabled", "daytrade_count", "created_at")


def get(path, params=None):
    return alpaca._call("GET", alpaca.TRADING, path, params)


def all_orders(since):
    out, after = [], since + "T00:00:00Z"
    while True:
        page = get("/v2/orders", {"status": "all", "limit": 500, "after": after,
                                  "direction": "asc", "nested": "true"}) or []
        out += page
        if len(page) < 500:
            return out
        after = page[-1]["submitted_at"]


def all_activities(since):
    out, token = [], None
    while True:
        params = {"after": since + "T00:00:00Z", "direction": "asc", "page_size": 100}
        if token:
            params["page_token"] = token
        page = get("/v2/account/activities", params) or []
        out += page
        if len(page) < 100:
            return out
        token = page[-1]["id"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--since", default="2026-12-01")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)

    def dump(name, obj):
        text = ACCOUNT_NO.sub("[RACUN]", json.dumps(obj, indent=1, sort_keys=True))
        with open(os.path.join(a.out, name), "w") as f:
            f.write(text)
        n = len(obj) if isinstance(obj, list) else len(obj.get("equity") or obj)
        print("%-24s %s" % (name, n))

    acct = alpaca.account()
    dump("account.json", {k: acct.get(k) for k in KEEP_ACCOUNT})
    dump("orders.json", all_orders(a.since))
    dump("activities.json", all_activities(a.since))
    hist = {}
    for tf, period in (("1H", "1M"), ("1D", "3M")):
        try:
            hist[tf] = get("/v2/account/portfolio/history",
                           {"timeframe": tf, "period": period, "extended_hours": "true"})
        except alpaca.AlpacaError as e:
            hist[tf] = {"error": str(e)}
    dump("portfolio_history.json", hist)
    dump("positions.json", alpaca.positions())


if __name__ == "__main__":
    main()
