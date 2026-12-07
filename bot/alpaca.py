"""Minimal Alpaca client: paper trading API, IEX stock data and crypto data. Standard library only.

Stock symbols look like "SPY"; crypto pairs look like "BTC/USD" (Alpaca reports
crypto positions as "BTCUSD"; positions() turns them back into "BTC/USD").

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


def is_crypto(symbol):
    return "/" in symbol


def _pair(p):
    """Alpaca reports crypto positions as BTCUSD; the rest of the bot uses BTC/USD."""
    sym = p["symbol"]
    if p.get("asset_class") == "crypto" and "/" not in sym and sym.endswith("USD"):
        sym = sym[:-3] + "/USD"
    return dict(p, symbol=sym)


def positions():
    return [_pair(p) for p in (_call("GET", TRADING, "/v2/positions") or [])]


def open_orders():
    return _call("GET", TRADING, "/v2/orders", {"status": "open", "limit": 100}) or []


def asset(symbol):
    return _call("GET", TRADING, "/v2/assets/" + urllib.parse.quote(symbol, safe=""))


def crypto_pairs():
    """Every active, tradable crypto pair quoted in USD, e.g. BTC/USD."""
    assets = _call("GET", TRADING, "/v2/assets", {"asset_class": "crypto", "status": "active"}) or []
    return sorted(a["symbol"] for a in assets if a.get("tradable") and a["symbol"].endswith("/USD"))


def fmt_price(symbol, price):
    """Stocks take whole cents from $1 up (4 decimals below); crypto takes up to 9 decimals."""
    if not is_crypto(symbol):
        return "%.2f" % price if price >= 1 else "%.4f" % price
    return ("%.9f" % price).rstrip("0").rstrip(".")


def submit(symbol, side, notional=None, qty=None, client_order_id=None, type="market",
           limit_price=None, stop_price=None, time_in_force=None):
    """Place an order (market by default; day for stocks, gtc for crypto). Never retried:
    a retry could double it."""
    body = {"symbol": symbol, "side": side, "type": type,
            "time_in_force": time_in_force or ("gtc" if is_crypto(symbol) else "day")}
    if notional is not None:
        body["notional"] = "%.2f" % notional
    else:
        body["qty"] = qty
    if limit_price is not None:
        body["limit_price"] = fmt_price(symbol, limit_price)
    if stop_price is not None:
        body["stop_price"] = fmt_price(symbol, stop_price)
    if client_order_id:
        body["client_order_id"] = client_order_id
    return _call("POST", TRADING, "/v2/orders", body=body, retries=0)


def order(order_id):
    return _call("GET", TRADING, "/v2/orders/" + order_id)


def cancel_order(order_id):
    return _call("DELETE", TRADING, "/v2/orders/" + order_id, retries=0)


def close_position(symbol):
    return _call("DELETE", TRADING, "/v2/positions/" + urllib.parse.quote(symbol.replace("/", ""), safe=""),
                 retries=0)


def close_all():
    return _call("DELETE", TRADING, "/v2/positions", {"cancel_orders": "true"}, retries=0)


# ---------------------------------------------------------------- market data (IEX stocks, crypto)

def snapshots(symbols):
    """{symbol: snapshot} for stocks and crypto pairs together."""
    stocks = [s for s in symbols if not is_crypto(s)]
    pairs = [s for s in symbols if is_crypto(s)]
    out = {}
    if stocks:
        out.update(_call("GET", DATA, "/v2/stocks/snapshots", {"symbols": ",".join(stocks), "feed": "iex"}) or {})
    if pairs:
        resp = _call("GET", DATA, "/v1beta3/crypto/us/snapshots", {"symbols": ",".join(pairs)}) or {}
        out.update(resp.get("snapshots") or {})
    return out


def _bars(path, symbols, params):
    out = {s: [] for s in symbols}
    token = None
    while True:
        p = dict(params, symbols=",".join(symbols), limit=10000)
        if token:
            p["page_token"] = token
        resp = _call("GET", DATA, path, p) or {}
        for sym, rows in (resp.get("bars") or {}).items():
            out.setdefault(sym, []).extend(rows)
        token = resp.get("next_page_token")
        if not token:
            return out


def bars(symbols, start_iso, timeframe="1Min", feed="iex", end_iso=None):
    """Bars for each symbol (stocks and crypto) since start_iso, oldest first.

    Stocks: feed "iex" (live, but thin ETFs such as SBIT get a bar only every
    10-30 minutes) or "sip" (every trade, free only for data at least 15 minutes old:
    pass an end_iso before that)."""
    stocks = [s for s in symbols if not is_crypto(s)]
    pairs = [s for s in symbols if is_crypto(s)]
    out = {}
    extra = {"end": end_iso} if end_iso else {}
    if stocks:
        out.update(_bars("/v2/stocks/bars", stocks, dict(extra, timeframe=timeframe, start=start_iso, feed=feed)))
    if pairs:
        out.update(_bars("/v1beta3/crypto/us/bars", pairs, dict(extra, timeframe=timeframe, start=start_iso)))
    return out
