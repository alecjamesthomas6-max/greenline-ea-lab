"""Strategy statistics computed from a list of closed trades.

A trade is a dict: time_in, time_out (ISO strings), symbol, dir, lots,
price_in, price_out, profit (money, after commission and swap).
"""
from __future__ import annotations

import math
from collections import defaultdict
from datetime import datetime

import numpy as np

GRADES = ["A", "B", "C", "D", "E"]


def _dt(s: str) -> datetime:
    return datetime.fromisoformat(s[:19])


def in_window(trades: list[dict], date_from: str | None, date_to: str | None) -> list[dict]:
    """Filter by close time. Dates are YYYY.MM.DD or ISO."""
    f = (date_from or "").replace(".", "-")
    t = (date_to or "").replace(".", "-")
    out = []
    for tr in trades:
        d = tr["time_out"][:10]
        if f and d < f:
            continue
        if t and d > t:
            continue
        out.append(tr)
    return out


def fast(pnl: np.ndarray, deposit: float, years: float) -> dict:
    """Quick stats from a P/L array only (used for thousands of optimisation passes)."""
    n = len(pnl)
    if n == 0:
        return {"profit": 0.0, "trades": 0, "profit_factor": 0.0, "recovery_factor": 0.0,
                "expected_payoff": 0.0, "sharpe": 0.0, "max_dd": 0.0, "equity_dd_pct": 0.0,
                "trades_per_year": 0.0}
    bal = deposit + np.cumsum(pnl)
    peak = np.maximum.accumulate(np.concatenate([[deposit], bal]))[1:]
    dd = peak - bal
    max_dd = float(dd.max())
    i = int(dd.argmax())
    dd_pct = float(dd[i] / peak[i] * 100) if peak[i] > 0 else 0.0
    gp = float(pnl[pnl > 0].sum())
    gl = float(-pnl[pnl < 0].sum())
    net = float(pnl.sum())
    std = float(pnl.std())
    tpy = n / years if years > 0 else n
    return {
        "profit": round(net, 2),
        "trades": n,
        "profit_factor": round(gp / gl, 2) if gl > 0 else (99.0 if gp > 0 else 0.0),
        "recovery_factor": round(net / max_dd, 2) if max_dd > 0 else (99.0 if net > 0 else 0.0),
        "expected_payoff": round(net / n, 2),
        "sharpe": round(float(pnl.mean()) / std * math.sqrt(tpy), 2) if std > 0 else 0.0,
        "max_dd": round(max_dd, 2),
        "equity_dd_pct": round(dd_pct, 2),
        "trades_per_year": round(tpy, 1),
    }


def years_between(date_from: str, date_to: str) -> float:
    a = _dt(date_from.replace(".", "-") + "T00:00:00" if len(date_from) <= 10 else date_from)
    b = _dt(date_to.replace(".", "-") + "T23:59:59" if len(date_to) <= 10 else date_to)
    return max((b - a).days / 365.25, 1 / 365.25)


def full(trades: list[dict], deposit: float = 100000, date_from: str | None = None,
         date_to: str | None = None, in_sample: tuple[str, str] | None = None,
         curve_points: int = 400) -> dict:
    """Full statistics, yearly P/L, curve and shape grade."""
    trades = sorted(trades, key=lambda t: t["time_out"])
    if not trades:
        return {"empty": True, "trades": 0, "profit": 0, "net_profit": 0, "profit_factor": 0,
                "recovery_factor": 0, "r2": 0, "curve": [], "yearly": {}, "shape": shape_empty()}
    date_from = date_from or trades[0]["time_in"][:10]
    date_to = date_to or trades[-1]["time_out"][:10]
    years = years_between(date_from, date_to)
    pnl = np.array([t["profit"] for t in trades], dtype=float)
    s = fast(pnl, deposit, years)
    s["net_profit"] = s["profit"]
    s["win_rate"] = round(float((pnl > 0).mean() * 100), 1)
    s["deposit"] = deposit
    s["date_from"], s["date_to"] = date_from, date_to
    # losing streak
    streak = best = 0
    for p in pnl:
        streak = streak + 1 if p < 0 else 0
        best = max(best, streak)
    s["longest_losing_streak"] = best
    # time based
    t0 = _dt(trades[0]["time_out"])
    days = np.array([(_dt(t["time_out"]) - t0).total_seconds() / 86400 for t in trades])
    bal = np.cumsum(pnl)
    if len(trades) > 2 and days.max() > 0:
        r = np.corrcoef(days, bal)[0, 1]
        s["r2"] = round(float(r * r) if not np.isnan(r) else 0.0, 3)
    else:
        s["r2"] = 0.0
    # longest flat period: days between new balance highs
    peak_val, peak_day, flat = -1e18, 0.0, 0.0
    for d, b in zip(days, bal):
        if b > peak_val:
            flat = max(flat, d - peak_day)
            peak_val, peak_day = b, d
    flat = max(flat, days[-1] - peak_day)
    s["longest_flat_days"] = int(flat)
    # yearly / monthly
    yearly, monthly = defaultdict(float), defaultdict(float)
    for t in trades:
        yearly[t["time_out"][:4]] += t["profit"]
        monthly[t["time_out"][:7]] += t["profit"]
    s["yearly"] = {k: round(v, 2) for k, v in sorted(yearly.items())}
    s["monthly"] = {k: round(v, 2) for k, v in sorted(monthly.items())}
    if in_sample:
        a, b = in_sample[0][:4], in_sample[1][:4]
        s["yearly_tags"] = {y: ("in-sample" if a <= y <= b else "out-of-sample") for y in s["yearly"]}
    # curve, downsampled
    step = max(1, len(trades) // curve_points)
    curve = [[trades[0]["time_in"][:10], deposit]]
    for i in range(0, len(trades), step):
        curve.append([trades[i]["time_out"][:10], round(deposit + float(bal[i]), 2)])
    if curve[-1][0] != trades[-1]["time_out"][:10]:
        curve.append([trades[-1]["time_out"][:10], round(deposit + float(bal[-1]), 2)])
    s["curve"] = curve
    s["window_days"] = int((years) * 365.25)
    s["shape"] = shape(s)
    return s


def shape_empty() -> dict:
    return {"grade": "E", "score": 0, "parts": {}, "text": "no trades"}


def shape(s: dict) -> dict:
    """Curve quality grade A-E from five parts, each 0-1.

    straightness  = R^2 of the closed balance curve
    positive years = share of full calendar years that made money
    drawdown      = 1 - max drawdown / net profit (clipped)
    stagnation    = 1 - longest flat period / window length
    concentration = 1 - share of the net made in the single best year (above a fair share)
    """
    net = s.get("profit", 0)
    yearly = s.get("yearly", {})
    vals = list(yearly.values())
    straight = max(0.0, min(1.0, s.get("r2", 0)))
    pos_years = (sum(1 for v in vals if v > 0) / len(vals)) if vals else 0
    ddp = max(0.0, min(1.0, 1 - s.get("max_dd", 0) / net)) if net > 0 else 0.0
    stag = max(0.0, 1 - s.get("longest_flat_days", 0) / max(s.get("window_days", 1), 1))
    if net > 0 and vals:
        best_share = max(vals) / net
        fair = 1 / len(vals)
        conc = max(0.0, min(1.0, 1 - (best_share - fair) / max(1 - fair, 1e-9)))
    else:
        conc = 0.0
    w = {"straightness": 0.30, "positive_years": 0.25, "drawdown": 0.20, "stagnation": 0.15, "concentration": 0.10}
    parts = {"straightness": straight, "positive_years": pos_years, "drawdown": ddp,
             "stagnation": stag, "concentration": conc}
    score = 100 * sum(parts[k] * w[k] for k in w)
    if net <= 0:
        score = min(score, 30)
    grade = "A" if score >= 85 else "B" if score >= 72 else "C" if score >= 58 else "D" if score >= 42 else "E"
    full_years = len(vals)
    text = (f"R² {straight:.2f}; {sum(1 for v in vals if v > 0)} of {full_years} years positive; "
            f"max drawdown {s.get('max_dd', 0):,.0f} = {(s.get('max_dd', 0) / net * 100) if net > 0 else 0:.0f}% of net; "
            f"longest flat period {s.get('longest_flat_days', 0)} days")
    return {"grade": grade, "score": round(score), "parts": {k: round(v, 2) for k, v in parts.items()}, "text": text}


def grade_at_or_below(grade: str, limit: str) -> bool:
    return GRADES.index(grade) >= GRADES.index(limit)


def daily_series(trades: list[dict], scale: float = 1.0) -> dict[str, float]:
    out = defaultdict(float)
    for t in trades:
        out[t["time_out"][:10]] += t["profit"] * scale
    return dict(out)


def correlation(a: dict[str, float], b: dict[str, float]) -> float:
    """Pearson correlation of two daily P/L series over the days where either traded."""
    days = sorted(set(a) | set(b))
    if len(days) < 10:
        return 0.0
    x = np.array([a.get(d, 0.0) for d in days])
    y = np.array([b.get(d, 0.0) for d in days])
    if x.std() == 0 or y.std() == 0:
        return 0.0
    return round(float(np.corrcoef(x, y)[0, 1]), 3)
