"""Indicators the strategies may use, rebuilt in Python from three TradingView scripts.

  from bot import indicators as ind
  st = ind.supertrend_ai(bars)      # SuperTrend AI (Clustering), after LuxAlgo
  ps = ind.patterns(bars)           # Pattern Scanner, after AI AlgoCode
  ai = ind.ai_trend(bars, key=sym)  # AI Trend Detector, after Alien_Algorithms (NeuraLib)
  five = ind.resample(bars, 5)      # 1-minute bars -> 5-minute bars

`bars` is a list of {"t","o","h","l","c","v"} dicts, oldest first (ctx["bars"][sym]).
Written from the scripts' public descriptions (6 Dec 2026), not from their Pine
code; credit for the ideas belongs to their authors. SuperTrend AI follows its
published formula closely. The pattern scanner uses our own default thresholds
(the page gives none) and leaves wedges out. The AI trend model is our own
compact softmax classifier with the same inputs and outputs as the original,
not its Conv1D network. All three use confirmed bars only.
"""
import datetime as _dt
import math


# ---------------------------------------------------------------- basics

def _minute(t):
    if isinstance(t, (int, float)):
        return int(t // 60)
    return int(_dt.datetime.fromisoformat(t.replace("Z", "+00:00")).timestamp() // 60)


def resample(bars, minutes, closed_only=True):
    """Group 1-minute bars into clock-aligned `minutes`-minute bars (:00, :05, ...).

    The groups stay put as the bar window slides (grouping by bar order shifted every
    group each minute). With closed_only the last group is left out until its last
    minute has arrived, so signals use finished bars only."""
    if minutes <= 1:
        return list(bars)
    out, key = [], None
    for b in bars:
        k = _minute(b["t"]) // minutes
        if k != key:
            out.append({"t": b["t"], "o": b["o"], "h": b["h"], "l": b["l"], "c": b["c"], "v": b.get("v", 0)})
            key = k
        else:
            g = out[-1]
            g["h"], g["l"], g["c"] = max(g["h"], b["h"]), min(g["l"], b["l"]), b["c"]
            g["v"] += b.get("v", 0)
    if closed_only and out and (_minute(bars[-1]["t"]) + 1) % minutes:
        out.pop()
    return out


def atr(bars, n=14):
    """Wilder's ATR for every bar (None until there is enough data)."""
    out, acc, prev = [], 0.0, None
    for i, b in enumerate(bars):
        tr = b["h"] - b["l"] if i == 0 else max(b["h"] - b["l"], abs(b["h"] - bars[i - 1]["c"]), abs(b["l"] - bars[i - 1]["c"]))
        if prev is None:
            acc += tr
            if i == n - 1:
                prev = acc / n
            out.append(prev)
        else:
            prev = (prev * (n - 1) + tr) / n
            out.append(prev)
    return out


def ema_series(values, n):
    k, out, e = 2.0 / (n + 1), [], None
    for v in values:
        e = v if e is None else e + k * (v - e)
        out.append(e)
    return out


# ---------------------------------------------------------------- SuperTrend AI (clustering)

def _kmeans3(data, iters=100):
    """1-D k-means with K=3, centroids started at the 25th/50th/75th percentiles."""
    s = sorted(data)
    pct = lambda q: s[min(len(s) - 1, max(0, int(round(q * (len(s) - 1)))))]
    cent = [pct(0.25), pct(0.5), pct(0.75)]
    groups = [[], [], []]
    for _ in range(iters):
        groups = [[], [], []]
        for i, x in enumerate(data):
            groups[min(range(3), key=lambda j: abs(x - cent[j]))].append(i)
        new = [sum(data[i] for i in g) / len(g) if g else cent[j] for j, g in enumerate(groups)]
        if new == cent:
            break
        cent = new
    return cent, groups


def supertrend_ai(bars, atr_len=10, fmin=1.0, fmax=5.0, step=0.5, memory=10, cluster="best"):
    """SuperTrend whose factor adapts: run SuperTrends for every factor in [fmin, fmax],
    score each with P(t) = P(t-1) + a*(dC(t)*S(t-1) - P(t-1)), a = 2/(memory+1),
    k-means the scores into worst/average/best and use the mean factor of `cluster`.

    Returns for the last bar: {"up": bool, "stop", "factor", "score" 0-10,
    "flip_bars" (bars since the direction last changed), "ama"} or None if too few bars.
    """
    if len(bars) < atr_len + 5:
        return None
    factors = [round(fmin + i * step, 6) for i in range(int(round((fmax - fmin) / step)) + 1)]
    a = 2.0 / (memory + 1)
    av = atr(bars, atr_len)
    n_f = len(factors)
    upper = [None] * n_f
    lower = [None] * n_f
    trend = [1] * n_f
    perf = [0.0] * n_f
    f_upper = f_lower = None
    f_trend, f_prev_trend, flip_bars = 1, 1, 0
    den = None
    ama = None
    target = factors[n_f // 2]
    stop = None
    score = 0.0
    line = [None] * len(bars)  # (stop, up) per bar, for charts
    for i in range(1, len(bars)):
        c, pc = bars[i]["c"], bars[i - 1]["c"]
        if av[i] is None:
            continue
        hl2 = (bars[i]["h"] + bars[i]["l"]) / 2.0
        dc = c - pc
        den = abs(dc) if den is None else den + a * (abs(dc) - den)
        for j, f in enumerate(factors):
            up_b, dn_b = hl2 + f * av[i], hl2 - f * av[i]
            prev_trend = trend[j]
            if upper[j] is None:
                upper[j], lower[j] = up_b, dn_b
            else:
                upper[j] = up_b if (up_b < upper[j] or pc > upper[j]) else upper[j]
                lower[j] = dn_b if (dn_b > lower[j] or pc < lower[j]) else lower[j]
            trend[j] = 1 if c > upper[j] else 0 if c < lower[j] else trend[j]
            perf[j] += a * (dc * (1 if prev_trend else -1) - perf[j])
        cent, groups = _kmeans3(perf)
        idx = {"worst": 0, "average": 1, "best": 2}[cluster]
        chosen = groups[idx] or max(groups, key=len)
        target = sum(factors[k] for k in chosen) / len(chosen)
        cl_perf = sum(perf[k] for k in chosen) / len(chosen)
        up_b, dn_b = hl2 + target * av[i], hl2 - target * av[i]
        if f_upper is None:
            f_upper, f_lower = up_b, dn_b
        else:
            f_upper = up_b if (up_b < f_upper or pc > f_upper) else f_upper
            f_lower = dn_b if (dn_b > f_lower or pc < f_lower) else f_lower
        f_prev_trend = f_trend
        f_trend = 1 if c > f_upper else 0 if c < f_lower else f_trend
        flip_bars = 0 if f_trend != f_prev_trend else flip_bars + 1
        stop = f_lower if f_trend else f_upper
        line[i] = (stop, bool(f_trend))
        perf_idx = max(cl_perf, 0.0) / den if den else 0.0
        ama = stop if ama is None else ama + min(1.0, perf_idx) * (stop - ama)
        score = min(10.0, perf_idx * 10)
    if stop is None:
        return None
    return {"up": bool(f_trend), "stop": stop, "factor": round(target, 3), "score": round(score, 1),
            "flip_bars": flip_bars, "ama": ama, "line": line}


# ---------------------------------------------------------------- Pattern Scanner

def pivots(bars, left=5, right=5):
    """Confirmed swing points: (index, price, "H"/"L"), each confirmed `right` bars later."""
    out = []
    for i in range(left, len(bars) - right):
        h, l = bars[i]["h"], bars[i]["l"]
        if all(h >= bars[k]["h"] for k in range(i - left, i + right + 1)):
            out.append((i, h, "H"))
        elif all(l <= bars[k]["l"] for k in range(i - left, i + right + 1)):
            out.append((i, l, "L"))
    return out


def patterns(bars, left=5, right=5, tol_atr=0.6, min_height_atr=1.5, min_width=8, max_width=120,
             buffer_atr=0.1, stop_atr=0.3, tp2_mult=1.618, min_rr=1.2, fresh=3, body_close=True):
    """Double/triple top and bottom, head & shoulders and inverse, confirmed by a breakout
    of the neckline (close beyond it by buffer_atr x ATR) within the last `fresh` bars.

    Returns the newest setup or None: {"pattern", "side" ("long"/"short"), "entry",
    "stop", "tp1", "tp2", "rr" (reward to tp2 over risk), "bars_ago"}.
    """
    if len(bars) < left + right + 20:
        return None
    av = atr(bars, 14)
    a_now = av[-1] or 0.0
    if not a_now:
        return None
    pv = pivots(bars, left, right)
    highs = [p for p in pv if p[2] == "H"]
    lows = [p for p in pv if p[2] == "L"]
    tol = tol_atr * a_now
    found = []

    def lows_between(i0, i1):
        return [p for p in lows if i0 < p[0] < i1]

    def highs_between(i0, i1):
        return [p for p in highs if i0 < p[0] < i1]

    def breakout(level, side, start):
        for k in range(max(start, len(bars) - fresh), len(bars)):
            b = bars[k]
            close_ok = (b["c"] < level - buffer_atr * a_now) if side == "short" else (b["c"] > level + buffer_atr * a_now)
            body_ok = (not body_close) or ((max(b["o"], b["c"]) < level) if side == "short" else (min(b["o"], b["c"]) > level))
            if close_ok and body_ok:
                return len(bars) - 1 - k
        return None

    def add(name, side, neck, extreme, height, start):
        if height < min_height_atr * a_now:
            return
        ago = breakout(neck, side, start)
        if ago is None:
            return
        if side == "short":
            stop, tp1, tp2 = extreme + stop_atr * a_now, neck - height, neck - tp2_mult * height
            rr = (neck - tp2) / (stop - neck) if stop > neck else 0
        else:
            stop, tp1, tp2 = extreme - stop_atr * a_now, neck + height, neck + tp2_mult * height
            rr = (tp2 - neck) / (neck - stop) if neck > stop else 0
        if rr >= min_rr:
            found.append({"pattern": name, "side": side, "entry": neck, "stop": stop, "tp1": tp1, "tp2": tp2,
                          "rr": round(rr, 2), "bars_ago": ago})

    for seq, kind in ((highs, "top"), (lows, "bottom")):
        for n in (2, 3):
            if len(seq) < n:
                continue
            pts = seq[-n:]
            if not (min_width <= pts[-1][0] - pts[0][0] <= max_width):
                continue
            prices = [p[1] for p in pts]
            if max(prices) - min(prices) > tol:
                continue
            between = lows_between(pts[0][0], pts[-1][0]) if kind == "top" else highs_between(pts[0][0], pts[-1][0])
            if len(between) < n - 1:
                continue
            if kind == "top":
                neck = min(p[1] for p in between)
                add("%s top" % ("double" if n == 2 else "triple"), "short", neck, max(prices), max(prices) - neck, pts[-1][0])
            else:
                neck = max(p[1] for p in between)
                add("%s bottom" % ("double" if n == 2 else "triple"), "long", neck, min(prices), neck - min(prices), pts[-1][0])
    for seq, kind in ((highs, "hs"), (lows, "ihs")):
        if len(seq) < 3:
            continue
        ls, hd, rs = seq[-3:]
        if not (min_width <= rs[0] - ls[0] <= max_width) or abs(ls[1] - rs[1]) > tol:
            continue
        if kind == "hs" and hd[1] > max(ls[1], rs[1]) + tol:
            troughs = lows_between(ls[0], rs[0])
            if len(troughs) >= 2:
                neck = sum(p[1] for p in troughs[-2:]) / 2.0
                add("head and shoulders", "short", neck, hd[1], hd[1] - neck, rs[0])
        if kind == "ihs" and hd[1] < min(ls[1], rs[1]) - tol:
            peaks = highs_between(ls[0], rs[0])
            if len(peaks) >= 2:
                neck = sum(p[1] for p in peaks[-2:]) / 2.0
                add("inverse head and shoulders", "long", neck, hd[1], neck - hd[1], rs[0])
    return min(found, key=lambda x: x["bars_ago"]) if found else None


# ---------------------------------------------------------------- AI trend (compact classifier)

_AI_CACHE = {}


def _features(bars):
    closes = [b["c"] for b in bars]
    av = atr(bars, 14)
    ama = ema_series(closes, 21)
    gains = [max(0.0, closes[i] - closes[i - 1]) if i else 0.0 for i in range(len(closes))]
    losses = [max(0.0, closes[i - 1] - closes[i]) if i else 0.0 for i in range(len(closes))]
    ag, al = ema_series(gains, 14), ema_series(losses, 14)
    rows = []
    for i in range(len(bars)):
        a = av[i]
        if a is None or i < 6 or not a:
            rows.append(None)
            continue
        rsi = 100 - 100 / (1 + ag[i] / al[i]) if al[i] else 100.0
        rows.append([(closes[i] - closes[i - 1]) / a, (closes[i] - closes[i - 5]) / a, (closes[i] - ama[i]) / a,
                     (ama[i] - ama[i - 5]) / a, rsi / 100.0 - 0.5])
    return rows, av


def ai_trend(bars, key=None, window=4, horizon=10, threshold=0.5, train_bars=300, epochs=40,
             lr=0.2, l2=1e-3, retrain_every=10):
    """Estimate Bear / Neutral / Bull pressure with a small classifier trained on the most
    recent `train_bars` bars (labels: move over the next `horizon` bars beyond
    +-threshold x ATR), applied to the latest `window` feature rows.

    Returns {"bull", "neutral", "bear"} probabilities, "oscillator" 0-100 (inverted like
    the original: low = bullish, high = bearish) and "confidence" 0-100, or None.
    The fit is cached per `key` and redone every `retrain_every` new bars.
    """
    rows, av = _features(bars)
    closes = [b["c"] for b in bars]
    n = len(bars)

    def x_at(i):
        win = rows[i - window + 1:i + 1]
        if len(win) < window or any(r is None for r in win):
            return None
        return [v for r in win for v in r]

    cache = _AI_CACHE.get(key) if key else None
    last_t = bars[-1]["t"] if bars else None
    if cache and cache["n_seen"] and cache["last_t"] != last_t:
        cache["new_bars"] += 1
    need_fit = not cache or cache["new_bars"] >= retrain_every
    if need_fit:
        X, Y = [], []
        for i in range(max(window, n - horizon - train_bars), n - horizon):
            x = x_at(i)
            if x is None or not av[i]:
                continue
            move = (closes[i + horizon] - closes[i]) / av[i]
            X.append(x)
            Y.append(2 if move > threshold else 0 if move < -threshold else 1)
        if len(X) < 50 or len(set(Y)) < 2:
            return None
        d = len(X[0])
        mu = [sum(r[j] for r in X) / len(X) for j in range(d)]
        sd = [math.sqrt(sum((r[j] - mu[j]) ** 2 for r in X) / len(X)) or 1.0 for j in range(d)]
        Xn = [[(r[j] - mu[j]) / sd[j] for j in range(d)] for r in X]
        W = [[0.0] * d for _ in range(3)]
        b = [0.0, 0.0, 0.0]
        for _ in range(epochs):
            gW = [[0.0] * d for _ in range(3)]
            gb = [0.0, 0.0, 0.0]
            for x, y in zip(Xn, Y):
                z = [sum(W[c][j] * x[j] for j in range(d)) + b[c] for c in range(3)]
                m = max(z)
                e = [math.exp(v - m) for v in z]
                s = sum(e)
                for c in range(3):
                    g = e[c] / s - (1.0 if c == y else 0.0)
                    gb[c] += g
                    for j in range(d):
                        gW[c][j] += g * x[j]
            for c in range(3):
                b[c] -= lr * gb[c] / len(Xn)
                for j in range(d):
                    W[c][j] -= lr * (gW[c][j] / len(Xn) + l2 * W[c][j])
        cache = {"W": W, "b": b, "mu": mu, "sd": sd, "new_bars": 0, "last_t": last_t, "n_seen": 1}
        if key:
            _AI_CACHE[key] = cache
    else:
        cache["last_t"] = last_t
    x = x_at(n - 1)
    if x is None:
        return None
    xn = [(x[j] - cache["mu"][j]) / cache["sd"][j] for j in range(len(x))]
    z = [sum(cache["W"][c][j] * xn[j] for j in range(len(xn))) + cache["b"][c] for c in range(3)]
    m = max(z)
    e = [math.exp(v - m) for v in z]
    s = sum(e)
    bear, neutral, bull = (v / s for v in e)
    return {"bull": round(bull, 3), "neutral": round(neutral, 3), "bear": round(bear, 3),
            "oscillator": round(50 + 50 * (bear - bull), 1), "confidence": round(100 * max(bull, bear), 1)}


# ---------------------------------------------------------------- regime and session (owner, 7 Dec 2026)
# Every bot lost on 7 Dec in a sideways day: signals flipped back and forth and each
# entry paid the spread. These measure whether the market trends or chops, and
# give the regular stock session's opening range and VWAP.

def efficiency_ratio(closes, n):
    """Kaufman's efficiency ratio of the last n moves: |net move| / sum of |moves|.
    1 = a straight line, near 0 = back and forth. None without n + 1 closes."""
    if n < 1 or len(closes) < n + 1:
        return None
    c = closes[-(n + 1):]
    path = sum(abs(c[i] - c[i - 1]) for i in range(1, len(c)))
    return abs(c[-1] - c[0]) / path if path else 0.0


def choppiness(bars, n=14):
    """Choppiness Index of the last n bars: 100 * log10(sum TR / (max high - min low)) / log10(n).
    Above ~61.8 the market chops, below ~38.2 it trends. None without n + 1 bars."""
    if n < 2 or len(bars) < n + 1:
        return None
    w = bars[-(n + 1):]
    tr = sum(max(b["h"] - b["l"], abs(b["h"] - w[i]["c"]), abs(b["l"] - w[i]["c"])) for i, b in enumerate(w[1:]))
    rng = max(b["h"] for b in w[1:]) - min(b["l"] for b in w[1:])
    if rng <= 0 or tr <= 0:
        return 100.0
    return 100.0 * math.log10(tr / rng) / math.log10(n)


def adx(bars, n=14):
    """Wilder's ADX of the last bar, with +DI and -DI: {"adx", "pdi", "mdi"}.
    Above ~25 a trend, below ~20 no trend. None without 2n + 1 bars."""
    if len(bars) < 2 * n + 1:
        return None
    trs, pdm, mdm = [], [], []
    for i in range(1, len(bars)):
        b, p = bars[i], bars[i - 1]
        up, dn = b["h"] - p["h"], p["l"] - b["l"]
        pdm.append(up if up > dn and up > 0 else 0.0)
        mdm.append(dn if dn > up and dn > 0 else 0.0)
        trs.append(max(b["h"] - b["l"], abs(b["h"] - p["c"]), abs(b["l"] - p["c"])))
    atr_, sp, sm = sum(trs[:n]), sum(pdm[:n]), sum(mdm[:n])
    dxs, pdi, mdi = [], 0.0, 0.0
    for i in range(n, len(trs) + 1):
        if i > n:
            atr_ = atr_ - atr_ / n + trs[i - 1]
            sp = sp - sp / n + pdm[i - 1]
            sm = sm - sm / n + mdm[i - 1]
        pdi = 100.0 * sp / atr_ if atr_ else 0.0
        mdi = 100.0 * sm / atr_ if atr_ else 0.0
        dxs.append(100.0 * abs(pdi - mdi) / (pdi + mdi) if pdi + mdi else 0.0)
    a = sum(dxs[:n]) / n
    for d in dxs[n:]:
        a = (a * (n - 1) + d) / n
    return {"adx": a, "pdi": pdi, "mdi": mdi}


def regime(bars, n=14, er_min=0.3, ci_max=55.0):
    """Trend or chop on finished bars: {"trend", "dir", "er", "ci", "adx"}.
    trend: the efficiency ratio is at least er_min and the choppiness index at most
    ci_max. dir: +1 up, -1 down (net move of the last n bars), 0 without data."""
    closes = [b["c"] for b in bars]
    er, ci, ax = efficiency_ratio(closes, n), choppiness(bars, n), adx(bars, n)
    if er is None or ci is None:
        return {"trend": False, "dir": 0, "er": er, "ci": ci, "adx": ax and ax["adx"]}
    d = 1 if closes[-1] > closes[-(n + 1)] else (-1 if closes[-1] < closes[-(n + 1)] else 0)
    return {"trend": er >= er_min and ci <= ci_max, "dir": d, "er": er, "ci": ci, "adx": ax and ax["adx"]}


def _ny(t):
    when = _dt.datetime.fromtimestamp(_minute(t) * 60, _dt.timezone.utc)
    try:
        from zoneinfo import ZoneInfo
        return when.astimezone(ZoneInfo("America/New_York"))
    except Exception:  # no tz database: EST
        return when - _dt.timedelta(hours=5)


def session_bars(bars, day=None):
    """The regular session's (9:30-16:00 New York) 1-minute bars of `day` (a NY date;
    default: the day of the last bar)."""
    if not bars:
        return []
    day = day or _ny(bars[-1]["t"]).date()
    out = []
    for b in bars:
        ny = _ny(b["t"])
        if ny.date() == day and (9, 30) <= (ny.hour, ny.minute) < (16, 0):
            out.append(b)
    return out


def opening_range(bars, minutes=30):
    """{"high", "low", "mid", "end"} of the first `minutes` of the last bar's session,
    once that time has passed (None before, or without bars from the open)."""
    s = session_bars(bars)
    if not s:
        return None
    first = _ny(s[0]["t"])
    if (first.hour, first.minute) > (9, 30 + min(5, minutes - 1)):
        return None  # the bars do not reach back to the open
    rng = [b for b in s if (_ny(b["t"]) - first).total_seconds() < minutes * 60]
    if (_ny(s[-1]["t"]) - first).total_seconds() < minutes * 60:
        return None  # still inside the range
    hi, lo = max(b["h"] for b in rng), min(b["l"] for b in rng)
    return {"high": hi, "low": lo, "mid": (hi + lo) / 2.0, "end": rng[-1]["t"]}


def vwap(bars):
    """Volume-weighted average price of the last bar's session (typical price); None without volume."""
    s = session_bars(bars)
    pv = sum((b["h"] + b["l"] + b["c"]) / 3.0 * b.get("v", 0) for b in s)
    v = sum(b.get("v", 0) for b in s)
    return pv / v if v else None
