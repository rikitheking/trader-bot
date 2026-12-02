"""Minimal Alpaca client: paper trading API and IEX market data. Standard library only.

The base URL is the paper endpoint and nothing else, on purpose. The key ID comes
from APCA_API_KEY_ID; the secret is injected by the session's network proxy, so
the header carries a placeholder that the proxy overwrites.
"""
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request

TRADING = "https://paper-api.alpaca.markets"
DATA = "https://data.alpaca.markets"


class AlpacaError(Exception):
    def __init__(self, status, body):
        super().__init__("HTTP %s: %s" % (status, body[:300]))
        self.status = status
        self.body = body


def _headers():
    key = os.environ.get("APCA_API_KEY_ID")
    if not key:
        raise SystemExit("APCA_API_KEY_ID is not set")
    secret = os.environ.get("APCA_API_SECRET_KEY") or "proxy-injected"
    return {"APCA-API-KEY-ID": key, "APCA-API-SECRET-KEY": secret, "Accept": "application/json"}


def _call(method, base, path, params=None, body=None, retries=2):
    url = base + path
    if params:
        url += "?" + urllib.parse.urlencode(params)
    headers = _headers()
    data = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    for attempt in range(retries + 1):
        req = urllib.request.Request(url, data=data, method=method, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                raw = resp.read().decode("utf-8")
                return json.loads(raw) if raw.strip() else None
        except urllib.error.HTTPError as e:
            raw = e.read().decode("utf-8", "replace")
            if e.code in (429, 500, 502, 503, 504) and attempt < retries:
                time.sleep(1.5 * (attempt + 1))
                continue
            raise AlpacaError(e.code, raw)
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as e:
            if attempt < retries:
                time.sleep(1.5 * (attempt + 1))
                continue
            raise AlpacaError(0, str(e))


# ---------------------------------------------------------------- trading

def account():
    return _call("GET", TRADING, "/v2/account")


def clock():
    return _call("GET", TRADING, "/v2/clock")


def positions():
    return _call("GET", TRADING, "/v2/positions") or []


def open_orders():
    return _call("GET", TRADING, "/v2/orders", {"status": "open", "limit": 100}) or []


def asset(symbol):
    return _call("GET", TRADING, "/v2/assets/" + urllib.parse.quote(symbol))


def submit(symbol, side, notional=None, qty=None, client_order_id=None):
    """A market day order. Orders are never retried: a retry could double it."""
    body = {"symbol": symbol, "side": side, "type": "market", "time_in_force": "day"}
    if notional is not None:
        body["notional"] = "%.2f" % notional
    else:
        body["qty"] = qty
    if client_order_id:
        body["client_order_id"] = client_order_id
    return _call("POST", TRADING, "/v2/orders", body=body, retries=0)


def close_position(symbol):
    return _call("DELETE", TRADING, "/v2/positions/" + urllib.parse.quote(symbol), retries=0)


def close_all():
    return _call("DELETE", TRADING, "/v2/positions", {"cancel_orders": "true"}, retries=0)


# ---------------------------------------------------------------- market data (IEX, free)

def snapshots(symbols):
    if not symbols:
        return {}
    return _call("GET", DATA, "/v2/stocks/snapshots",
                 {"symbols": ",".join(symbols), "feed": "iex"}) or {}


def bars(symbols, start_iso, timeframe="1Min"):
    """Bars for each symbol since start_iso, oldest first."""
    out = {s: [] for s in symbols}
    if not symbols:
        return out
    token = None
    while True:
        params = {"symbols": ",".join(symbols), "timeframe": timeframe, "start": start_iso,
                  "feed": "iex", "limit": 10000}
        if token:
            params["page_token"] = token
        resp = _call("GET", DATA, "/v2/stocks/bars", params) or {}
        for sym, rows in (resp.get("bars") or {}).items():
            out.setdefault(sym, []).extend(rows)
        token = resp.get("next_page_token")
        if not token:
            return out
