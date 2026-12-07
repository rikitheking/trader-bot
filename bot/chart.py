"""A chart and a short brief for the strategist, at the start of a session (owner, 7 Dec 2026).

  BOT_HOME=crypto python3 -m bot.chart                  # the bot's own symbols
  python3 -m bot.chart --symbols QQQ TQQQ --tf 5 --hours 7

Draws state/cache/chart.png: one panel per symbol (candles of --tf minutes, the
SuperTrend AI line green/red, for stocks the session VWAP and the opening range),
the bot's buys (^) and sells (v) from today's log, and a last panel with the bot's
equity today against its death line and next target. Look at it with the Read tool.
It also prints the numbers behind it: per symbol the trend (SuperTrend AI), whether
the market trends or chops (efficiency ratio, choppiness index, ADX) and, for
stocks, the opening range and VWAP.

How to read the regime: trend = ER >= 0.3 and CI <= 55; ER under ~0.2 or CI over
~60 = chop, where crossing signals lose the spread again and again (7 Dec).
Needs Pillow (PIL); without it only the brief is printed.
"""
import argparse
import datetime as dt
import json
import sys

from bot import alpaca, guard, indicators as ind

GREEN, RED, GREY, BLUE, ORANGE, BLACK = (22, 150, 80), (200, 50, 50), (150, 150, 150), (40, 90, 200), (230, 140, 20), (20, 20, 20)


def default_symbols(params):
    o = params.get("orb") or {}
    if params.get("mode") == "orb":
        return [o.get("under", "QQQ"), o.get("long", "TQQQ"), o.get("short", "SQQQ")]
    if params.get("hold_symbols"):
        return list(params["hold_symbols"])[:3]
    return (params.get("bars_symbols") or params.get("stocks") or params.get("crypto") or ["SPY"])[:3]


def today_log():
    out = []
    for k in (1, 0):
        day = (guard.now_utc() - dt.timedelta(days=k)).date().isoformat()
        try:
            with open(guard.path("logs", day + ".jsonl"), encoding="utf-8") as fh:
                for line in fh:
                    try:
                        out.append(json.loads(line))
                    except ValueError:
                        pass
        except FileNotFoundError:
            pass
    return out


def brief(sym, bars1, tf):
    bars = ind.resample(bars1, tf)
    if len(bars) < 20:
        return {"text": "%s: too few bars" % sym}
    st = ind.supertrend_ai(bars)
    rg = ind.regime(bars, 14)
    last = bars1[-1]["c"]
    parts = ["%s %.4g" % (sym, last)]
    if st:
        parts.append("SuperTrend AI %s (score %.1f, %d bars since flip)" % ("UP" if st["up"] else "DOWN", st["score"], st["flip_bars"]))
    if rg["er"] is not None:
        parts.append("%s: ER %.2f, CI %.0f%s" % ("TREND" if rg["trend"] else "CHOP", rg["er"], rg["ci"],
                                                  ", ADX %.0f" % rg["adx"] if rg["adx"] is not None else ""))
    extra = {}
    if not alpaca.is_crypto(sym):
        orng, vw = ind.opening_range(bars1, 30), ind.vwap(bars1)
        if orng:
            parts.append("30-min range %.2f-%.2f (%s)" % (orng["low"], orng["high"],
                         "above" if last > orng["high"] else "below" if last < orng["low"] else "inside"))
        if vw:
            parts.append("VWAP %.2f (%s)" % (vw, "above" if last > vw else "below"))
        extra = {"range": orng, "vwap": vw}
    return dict(extra, text=" | ".join(parts), bars=bars, st=st)


def draw(path, panels, equity, floor, target):
    from PIL import Image, ImageDraw, ImageFont
    try:
        font = ImageFont.load_default(size=14)
    except TypeError:
        font = ImageFont.load_default()
    W, PH, EH, L, R = 1400, 300, 200, 70, 20
    H = PH * len(panels) + (EH if equity else 0) + 10
    img = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(img)

    def frame(top, h, lo, hi, label):
        d.rectangle([L, top + 20, W - R, top + h - 10], outline=GREY)
        d.text((L, top + 2), label, fill=BLACK, font=font)
        for k in range(5):
            v = lo + (hi - lo) * k / 4.0
            y = top + h - 10 - (h - 30) * k / 4.0
            d.text((4, y - 7), "%.5g" % v, fill=GREY, font=font)
            d.line([L, y, W - R, y], fill=(235, 235, 235))

    for n, p in enumerate(panels):
        top, bars = n * PH, p["bars"]
        if not bars:
            continue
        line = (p.get("st") or {}).get("line") or []
        vals = [b["h"] for b in bars] + [b["l"] for b in bars] + [x[0] for x in line if x]
        if p.get("range"):
            vals += [p["range"]["high"], p["range"]["low"]]
        lo, hi = min(vals), max(vals)
        hi, lo = hi + (hi - lo) * 0.03 + 1e-9, lo - (hi - lo) * 0.03
        frame(top, PH, lo, hi, p["text"])
        y = lambda v: top + PH - 10 - (PH - 30) * (v - lo) / (hi - lo)
        step = (W - L - R) / float(len(bars))
        t0 = ind._minute(bars[0]["t"])
        tf = max(1, (ind._minute(bars[-1]["t"]) - t0) // max(1, len(bars) - 1))
        xm = lambda t: L + (ind._minute(t) - t0) / float(tf) * step + step / 2
        for i, b in enumerate(bars):
            x = L + i * step + step / 2
            col = GREEN if b["c"] >= b["o"] else RED
            d.line([x, y(b["h"]), x, y(b["l"])], fill=col)
            d.rectangle([x - max(1, step * 0.35), min(y(b["o"]), y(b["c"])), x + max(1, step * 0.35),
                         max(y(b["o"]), y(b["c"])) + 1], fill=col)
            if i < len(line) and i and line[i] and line[i - 1]:
                d.line([x - step, y(line[i - 1][0]), x, y(line[i][0])], fill=GREEN if line[i][1] else RED, width=2)
        if p.get("range"):
            for v in (p["range"]["high"], p["range"]["low"]):
                d.line([L, y(v), W - R, y(v)], fill=ORANGE, width=1)
        if p.get("vwap"):
            d.line([L, y(p["vwap"]), W - R, y(p["vwap"])], fill=BLUE, width=1)
        for o in p.get("orders", []):
            x, py = xm(o["t"]), y(o["price"])
            if L <= x <= W - R:
                tri = [(x, py + 9), (x - 6, py + 19), (x + 6, py + 19)] if o["side"] == "buy" else \
                      [(x, py - 9), (x - 6, py - 19), (x + 6, py - 19)]
                d.polygon(tri, fill=BLUE if o["side"] == "buy" else ORANGE)
    if equity:
        top = PH * len(panels)
        es = [e for _, e in equity]
        # a far death line ($80) would flatten the curve: then it is only named in the label
        vals = es + [v for v in (floor, target) if v and min(es) - 3 <= v <= max(es) + 3]
        lo, hi = min(vals), max(vals)
        hi, lo = hi + (hi - lo) * 0.05 + 0.01, lo - (hi - lo) * 0.05 - 0.01
        frame(top, EH, lo, hi, "equity today $%.2f | death line $%.2f%s" % (
            equity[-1][1], floor, " | next target $%.2f" % target if target else ""))
        y = lambda v: top + EH - 10 - (EH - 30) * (v - lo) / (hi - lo)
        a, b_ = equity[0][0], max(equity[-1][0], equity[0][0] + 1)
        x = lambda t: L + (t - a) / float(b_ - a) * (W - L - R)
        for v, col in ((floor, RED), (target, GREEN)):
            if v and lo <= v <= hi:
                d.line([L, y(v), W - R, y(v)], fill=col, width=1)
        d.line([(x(t), y(e)) for t, e in equity], fill=BLACK, width=2)
    img.save(path)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--symbols", nargs="*")
    ap.add_argument("--tf", type=int, help="minutes per candle (default: 5 for stocks, params bear.tf or 30 for crypto)")
    ap.add_argument("--hours", type=float, help="history to show (default 7 for stocks, 48 for crypto)")
    ap.add_argument("--out", default=None, help="PNG path (default state/cache/chart.png)")
    args = ap.parse_args(argv)
    params = guard.load("strategy/params.json", {})
    syms = args.symbols or default_symbols(params)
    crypto = all(alpaca.is_crypto(s) for s in syms)
    tf = args.tf or ((params.get("bear") or {}).get("tf", 30) if crypto else 5)
    hours = args.hours or (48 if crypto else 7)
    now = guard.now_utc()
    start = guard.iso(now - dt.timedelta(hours=hours + tf / 60.0 * 30))  # extra for the indicators to settle
    bars = {}
    for group in ([s for s in syms if alpaca.is_crypto(s)], [s for s in syms if not alpaca.is_crypto(s)]):
        if group:
            bars.update(alpaca.bars(group, start))
    log = today_log()
    orders = [x for x in log if x.get("type") == "order"]
    panels = []
    for s in syms:
        rows = [{k: b[k] for k in ("t", "o", "h", "l", "c", "v")} for b in bars.get(s, [])]
        if not rows:
            print("%s: no bars" % s)
            continue
        info = brief(s, rows, tf)
        print(info["text"])
        if "bars" not in info:
            continue
        cut = ind._minute(guard.iso(now - dt.timedelta(hours=hours)))
        keep = [i for i, b in enumerate(info["bars"]) if ind._minute(b["t"]) >= cut]
        first = keep[0] if keep else 0
        st = dict(info["st"] or {}, line=((info["st"] or {}).get("line") or [])[first:])
        px = {}
        for o in orders:
            if o["symbol"] == s and o.get("bid") and o.get("ask"):
                px = (o["bid"] + o["ask"]) / 2.0
            elif o["symbol"] == s:
                near = [b for b in rows if b["t"][:16] <= o["t"][:16]]
                px = near[-1]["c"] if near else None
            else:
                continue
            if px:
                info.setdefault("orders", []).append({"t": o["t"], "side": o["side"], "price": px})
        panels.append(dict(info, bars=info["bars"][first:], st=st))
    status = guard.load("state/status.json", {})
    g = guard.genesis()
    born = guard.parse(g["created_at"]).timestamp() if g else now.timestamp()  # this life only
    equity = []
    for x in log:
        if x.get("type") == "tick" and x.get("equity"):
            t = guard.parse(x["t"]).timestamp()
            if t >= max(born, now.timestamp() - 24 * 3600):
                equity.append((t, x["equity"]))
    floor = guard.death_floor(status) if status else guard.RULES["death_equity"]
    nm = guard.next_milestone(g, status) if g and status.get("alive", True) else None
    target = nm["required"] if nm else None
    if equity:
        print("equity now $%.2f (24 h: low $%.2f, high $%.2f) | death line $%.2f%s" % (
            equity[-1][1], min(e for _, e in equity), max(e for _, e in equity), floor,
            " | next target $%.2f" % target if target else ""))
    out = args.out or guard.path("state", "cache", "chart.png")
    try:
        import os
        os.makedirs(os.path.dirname(out), exist_ok=True)
        draw(out, panels, equity, floor, target)
        print("Chart: %s (open it with the Read tool)" % out)
    except ImportError:
        print("No Pillow: brief only (pip install pillow for the chart).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
