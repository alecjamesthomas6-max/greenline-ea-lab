"""Demo mode: a simulated MT5 tester.

It lets you click through every page on a Mac or without MT5. Results are
synthetic but behave like real ones: some parameter areas have a real edge,
others only look good in-sample (luck), real ticks cost a little, and extra
costs eat into thin edges. The same parameters always give the same trades.
"""
from __future__ import annotations

import hashlib
import math
from datetime import datetime, timedelta

import numpy as np

from . import setfile

SYMBOLS = {
    # symbol: (base price, point, money per point per 1.0 lot)
    "EURUSD": (1.10, 0.00001, 1.0), "GBPUSD": (1.27, 0.00001, 1.0), "USDJPY": (145.0, 0.001, 0.68),
    "EURJPY": (160.0, 0.001, 0.68), "XAUUSD": (2300.0, 0.01, 1.0), "BTCUSD": (60000.0, 0.01, 0.01),
    "US30": (39000.0, 0.1, 0.1), "GER40": (18000.0, 0.1, 0.11), "NAS100": (18000.0, 0.1, 0.1),
    "ETHUSD": (3000.0, 0.01, 0.01), "US500": (5200.0, 0.1, 0.1), "GBPJPY": (190.0, 0.001, 0.68),
}

DEMO_EXPERT = "Demo\\Range Breakout.ex5"
DEMO_INPUTS = [
    {"name": "InpRangeBars", "value": 12, "start": 6, "step": 2, "stop": 30, "optimize": True, "kind": "int"},
    {"name": "InpATRPeriod", "value": 14, "start": 5, "step": 1, "stop": 40, "optimize": True, "kind": "int"},
    {"name": "InpMaxRangeATR", "value": 1.2, "start": 0.6, "step": 0.1, "stop": 2.0, "optimize": True, "kind": "float"},
    {"name": "InpTakeProfitATR", "value": 2.0, "start": 0.5, "step": 0.25, "stop": 4.0, "optimize": True, "kind": "float"},
    {"name": "InpStopLossATR", "value": 1.0, "start": 0.5, "step": 0.25, "stop": 3.0, "optimize": True, "kind": "float"},
    {"name": "InpLots", "value": 1.0, "start": 0.01, "step": 0.01, "stop": 1.0, "optimize": False, "kind": "float"},
    {"name": "InpMagic", "value": 4242, "optimize": False, "kind": "int"},
    {"name": "InpComment", "value": "range-bo", "optimize": False, "kind": "string"},
]


def _seed(*parts) -> int:
    h = hashlib.sha1("|".join(str(p) for p in parts).encode()).digest()
    return int.from_bytes(h[:8], "little")


def _norm_vec(inputs: list[dict], values: dict) -> np.ndarray:
    vec = []
    for inp in inputs:
        if not inp.get("optimize") or inp.get("kind") == "string":
            continue
        v = values.get(inp["name"], inp["value"])
        if inp.get("kind") == "bool":
            vec.append(1.0 if v else 0.0)
            continue
        a, b = float(inp["start"]), float(inp["stop"])
        vec.append((float(v) - a) / (b - a) if b > a else 0.5)
    return np.clip(np.array(vec or [0.5]), -0.5, 1.5)


def _key(inputs, values) -> str:
    return ",".join(f"{k}={values.get(k)}" for k in sorted(i["name"] for i in inputs if i.get("optimize")))


def _edge(x: np.ndarray, symbol: str, expert: str) -> float:
    """Smooth 'true' edge over the normalised parameter space, in R per trade."""
    d = len(x)
    rng = np.random.default_rng(_seed("centres", expert, d))
    centres = rng.uniform(0.15, 0.85, size=(3, d))
    heights = np.array([0.11, 0.08, 0.06])
    widths = np.array([0.30, 0.22, 0.18]) * math.sqrt(d / 3)
    srng = np.random.default_rng(_seed("sym", symbol))
    shift = srng.normal(0, 0.12, size=d)
    e = 0.0
    for c, h, w in zip(centres, heights, widths):
        e += h * math.exp(-float(np.sum((x - c - shift * 0.5) ** 2)) / (2 * w * w))
    sym_bias = srng.normal(0, 0.03)
    return e - 0.075 + sym_bias


def _year_pnl(task: dict, year: int, x: np.ndarray, key: str):
    symbol = task.get("symbol", "EURUSD")
    expert = task.get("expert", DEMO_EXPERT)
    base, point, ppl = SYMBOLS.get(symbol.split(".")[0].upper(), (1.0, 0.00001, 1.0))
    lots_name = next((i["name"] for i in task.get("inputs", []) if "lot" in i["name"].lower()), None)
    lots = float(task.get("values", {}).get(lots_name, 1.0)) if lots_name else 1.0
    rng = np.random.default_rng(_seed("trades", expert, symbol, key, year))
    lucky = np.random.default_rng(_seed("luck", expert, symbol, key, year)).normal(0, 0.10)
    edge = _edge(x, symbol, expert) + lucky
    n = int(max(8, (60 + 220 * (1 - float(np.clip(x[0], 0, 1)))) * rng.uniform(0.8, 1.2)))
    model = task.get("model", "ohlc_m1")
    if model == "real_ticks":
        sens = np.random.default_rng(_seed("tick", key)).uniform(0, 1)
        edge -= 0.01 + 0.04 * sens
    elif model == "open_prices":
        edge += 0.02
    risk_money = 300 * lots  # money risked per trade at the tested lots (about 30 pips on EURUSD at 1 lot)
    r = rng.normal(edge, 1.0, size=n)
    pnl = r * risk_money
    extra = float(task.get("extra_cost_points", 0) or 0)
    if extra:
        pnl -= extra * ppl * lots
    return pnl, rng, (symbol, base, point, ppl, lots)


def _year_trades(task: dict, year: int, x: np.ndarray, key: str) -> list[dict]:
    pnl, rng, (symbol, base, point, ppl, lots) = _year_pnl(task, year, x, key)
    n = len(pnl)
    digits = max(0, int(round(-math.log10(point))))
    start = datetime(year, 1, 2)
    secs = np.sort(rng.uniform(0, 360 * 86400, size=n))
    dur = rng.uniform(600, 2 * 86400, size=n)
    out = []
    for i in range(n):
        tin = start + timedelta(seconds=float(secs[i]))
        tout = tin + timedelta(seconds=float(dur[i]))
        d = "buy" if rng.uniform() < 0.5 else "sell"
        move_pts = pnl[i] / (ppl * lots) if ppl * lots else 0
        pin = round(base * (1 + rng.normal(0, 0.03)), digits)
        pout = pin + (move_pts * point if d == "buy" else -move_pts * point)
        out.append({"time_in": tin.isoformat(timespec="seconds"), "time_out": tout.isoformat(timespec="seconds"),
                    "symbol": symbol, "dir": d, "lots": lots, "price_in": round(pin, digits),
                    "price_out": round(pout, digits), "profit": round(float(pnl[i]), 2)})
    return out


def backtest(task: dict) -> dict:
    inputs = task.get("inputs") or DEMO_INPUTS
    values = {i["name"]: i["value"] for i in inputs}
    values.update(task.get("values", {}))
    task = {**task, "inputs": inputs, "values": values}
    x = _norm_vec(inputs, values)
    key = _key(inputs, values)
    f, t = task["date_from"].replace(".", "-"), task["date_to"].replace(".", "-")
    trades = []
    for y in range(int(f[:4]), int(t[:4]) + 1):
        trades += _year_trades(task, y, x, key)
    trades = [tr for tr in trades if f <= tr["time_out"][:10] <= t]
    trades.sort(key=lambda tr: tr["time_out"])
    return {"trades": trades, "params": values, "summary": {}, "settings": {
        "expert": task.get("expert"), "symbol": task.get("symbol"), "timeframe": task.get("timeframe"),
        "date_from": task["date_from"], "date_to": task["date_to"]}}


def backtest_pnl(task: dict) -> np.ndarray:
    """P/L only (no timestamps); same numbers as backtest() for whole calendar years."""
    inputs = task.get("inputs") or DEMO_INPUTS
    values = {i["name"]: i["value"] for i in inputs}
    values.update(task.get("values", {}))
    task = {**task, "inputs": inputs, "values": values}
    x = _norm_vec(inputs, values)
    key = _key(inputs, values)
    f, t = task["date_from"], task["date_to"]
    parts = []
    for y in range(int(f[:4]), int(t[:4]) + 1):
        pnl = _year_pnl(task, y, x, key)[0]
        # approximate partial years by keeping a share of the trades
        a = 0.0 if y > int(f[:4]) else (int(f[5:7]) - 1) / 12
        b = 1.0 if y < int(t[:4]) else int(t[5:7]) / 12
        k0, k1 = int(len(pnl) * a), int(len(pnl) * b)
        parts.append(pnl[k0:k1])
    return np.concatenate(parts) if parts else np.array([])


def optimize(task: dict, progress=None, max_passes: int = 2500) -> list[dict]:
    """Genetic-style sampling of the input grid; returns passes with quick stats."""
    from ..engine.metrics import fast, years_between

    inputs = task.get("inputs") or DEMO_INPUTS
    opt = [i for i in inputs if i.get("optimize") and i.get("kind") != "string"]
    grids = {i["name"]: setfile.grid(i) for i in opt}
    total = 1
    for g in grids.values():
        total *= len(g)
    n = min(total, max_passes)
    rng = np.random.default_rng(_seed("opt", task.get("symbol"), task["date_from"], task["date_to"]))
    seen, combos = set(), []

    def add(vals):
        k = tuple(vals[i["name"]] for i in opt)
        if k not in seen:
            seen.add(k)
            combos.append(dict(vals))

    tries = 0
    while len(combos) < int(n * 0.6) and tries < n * 5:
        tries += 1
        add({name: g[rng.integers(len(g))] for name, g in grids.items()})
    years = years_between(task["date_from"], task["date_to"])
    base_vals = {i["name"]: i["value"] for i in inputs}
    passes = []

    def run(vals):
        pnl = backtest_pnl({**task, "values": {**base_vals, **vals}})
        s = fast(pnl, float(task.get("deposit", 100000)), years)
        crit = task.get("criterion", "recovery_factor")
        s["result"] = {"balance": s["profit"], "profit_factor": s["profit_factor"],
                       "expected_payoff": s["expected_payoff"], "drawdown_min": -s["equity_dd_pct"],
                       "recovery_factor": s["recovery_factor"], "sharpe": s["sharpe"]}.get(crit, s["recovery_factor"])
        s["params"] = {**base_vals, **vals}
        return s

    for i, c in enumerate(combos):
        passes.append(run(c))
        if progress and i % 50 == 0:
            progress(len(passes), n)
    # refine around the best (genetic generations)
    while len(passes) < n and len(seen) < total:
        top = sorted(passes, key=lambda p: p["result"], reverse=True)[:40]
        before = len(passes)
        for p in top:
            for _ in range(6):
                vals = {}
                for name, g in grids.items():
                    cur = p["params"][name]
                    idx = g.index(cur) if cur in g else 0
                    j = int(np.clip(idx + rng.integers(-2, 3), 0, len(g) - 1))
                    vals[name] = g[j]
                k = tuple(vals[i["name"]] for i in opt)
                if k in seen:
                    continue
                seen.add(k)
                passes.append(run(vals))
                if len(passes) >= n:
                    break
            if len(passes) >= n:
                break
        if progress:
            progress(len(passes), n)
        if len(passes) == before:
            break
    for i, p in enumerate(passes):
        p["pass"] = i + 1
    return passes


def live_history(trades: list[dict], seed: str = "live") -> list[dict]:
    """Make a fake 'live' account history from backtest trades: slippage, a few misses."""
    rng = np.random.default_rng(_seed(seed))
    out = []
    for i, t in enumerate(trades):
        if rng.uniform() < 0.015:
            continue  # missed on live
        base, point, ppl = SYMBOLS.get(t["symbol"].split(".")[0].upper(), (1.0, 0.00001, 1.0))
        e_slip = rng.normal(3, 12)  # points, positive = worse
        x_slip = rng.normal(1, 10)
        sec_in = int(rng.integers(0, 4))
        sec_out = int(rng.normal(0, 30))
        sign = 1 if t["dir"] == "buy" else -1
        digits = max(0, int(round(-math.log10(point))))
        pin = round(t["price_in"] + sign * e_slip * point, digits)
        pout = round(t["price_out"] - sign * x_slip * point, digits)
        profit = t["profit"] - (e_slip + x_slip) * ppl * t["lots"]
        tin = (datetime.fromisoformat(t["time_in"]) + timedelta(seconds=sec_in)).isoformat(timespec="seconds")
        tout = (datetime.fromisoformat(t["time_out"]) + timedelta(seconds=sec_out)).isoformat(timespec="seconds")
        out.append({**t, "time_in": tin, "time_out": tout, "price_in": round(pin, 5),
                    "price_out": round(pout, 5), "profit": round(profit, 2), "position": 100000 + i})
        if rng.uniform() < 0.01:  # an extra live-only trade
            out.append({**out[-1], "position": 900000 + i, "profit": round(rng.normal(0, 50), 2)})
    return out
