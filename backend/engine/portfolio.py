"""Stage 4: combine strategies, size lots to a drawdown target, export .set files."""
from __future__ import annotations

import io
import math
import zipfile
from bisect import bisect_right

import numpy as np

from .. import store
from ..mt5 import setfile
from . import metrics

DEFAULT_SETTINGS = {
    "mode": "risk",            # risk: lots from risk % / own max DD;  fixed: tested lots x multiplier;  equal: equal profits
    "deposit": 10000,
    "risk_pct": 10,
    "multiplier": 1.0,
    "compounding": False,
    "dd_target_on": True,
    "dd_target_pct": 8.0,
    "period_from": "",
    "period_to": "",
}


def guess_lot_input(names: list[str]) -> str:
    for n in names:
        if "lot" in n.lower():
            return n
    return "Lots"


def strategy_from_trades(name: str, trades: list[dict], *, symbol="", timeframe="", source="report",
                         params: dict | None = None, inputs: list[dict] | None = None, expert="",
                         run_id=None, cid=None) -> dict:
    lots = sorted(t["lots"] for t in trades) or [0.01]
    tested = lots[len(lots) // 2] or 0.01
    names = [i["name"] for i in inputs] if inputs else list((params or {}).keys())
    return {
        "sid": store.new_id("s")[-12:], "name": name, "symbol": symbol or (trades[0]["symbol"] if trades else ""),
        "timeframe": timeframe, "source": source, "expert": expert, "params": params or {}, "inputs": inputs or [],
        "run_id": run_id, "cid": cid, "tested_lots": tested, "lot_input": guess_lot_input(names),
        "lot_step": 0.01, "min_lot": 0.01, "include": True, "trades": trades,
        "date_from": trades[0]["time_in"][:10] if trades else "", "date_to": trades[-1]["time_out"][:10] if trades else "",
    }


def _floor_lot(x: float, step: float, min_lot: float) -> float:
    if step <= 0:
        return max(x, min_lot)
    v = math.floor(x / step + 1e-9) * step
    return round(max(v, min_lot), 4)


def _period(trades, s):
    return metrics.in_window(trades, s.get("period_from") or None, s.get("period_to") or None)


def combine(strats: list[dict], lots: dict[str, float], s: dict) -> list[dict]:
    """All trades of the included strategies, re-sized to the chosen lots."""
    dep = float(s["deposit"])
    events = []
    for st in strats:
        for t in _period(st["trades"], s):
            events.append((t["time_out"], st, t))
    events.sort(key=lambda e: e[0])
    out, bal = [], dep
    for _, st, t in events:
        base_lots = lots[st["sid"]]
        if s.get("compounding"):
            use = _floor_lot(base_lots * max(bal, 0) / dep, st["lot_step"], st["min_lot"])
        else:
            use = base_lots
        scale = use / (t["lots"] or st["tested_lots"] or 0.01)
        p = round(t["profit"] * scale, 2)
        bal += p
        out.append({**t, "lots": use, "profit": p, "strategy": st["name"], "sid": st["sid"]})
    return out


def raw_lots(strats: list[dict], s: dict) -> dict[str, float]:
    dep = float(s["deposit"])
    out = {}
    if s["mode"] == "equal":
        nets = {st["sid"]: sum(t["profit"] for t in _period(st["trades"], s)) for st in strats}
        pos = [v for v in nets.values() if v > 0]
        target = float(np.mean(pos)) if pos else 1.0
        for st in strats:
            n = nets[st["sid"]]
            out[st["sid"]] = st["tested_lots"] * (target / n if n > 0 else 0)
        return out
    for st in strats:
        if s["mode"] == "fixed":
            out[st["sid"]] = st["tested_lots"] * float(s.get("multiplier", 1))
        else:
            m = metrics.fast(np.array([t["profit"] for t in st["trades"]]), dep, 1)
            dd = m["max_dd"] or 1
            out[st["sid"]] = st["tested_lots"] * dep * float(s["risk_pct"]) / 100 / dd
    return out


def size(strats: list[dict], s: dict) -> tuple[dict[str, float], float, list[str]]:
    """Final lots per strategy, the common scale factor and notes."""
    raw = raw_lots(strats, s)
    notes = []

    def rounded(k):
        return {st["sid"]: _floor_lot(raw[st["sid"]] * k, st["lot_step"], st["min_lot"]) for st in strats}

    k = 1.0
    if s.get("dd_target_on") and strats:
        target = float(s["dd_target_pct"])

        def dd_pct(k):
            tr = combine(strats, {sid: v * k for sid, v in raw.items()}, {**s, "compounding": False})
            if not tr:
                return 0
            m = metrics.fast(np.array([t["profit"] for t in tr]), float(s["deposit"]), 1)
            return m["max_dd"] / float(s["deposit"]) * 100

        lo, hi = 0.0, 1.0
        while dd_pct(hi) < target and hi < 1000:
            hi *= 2
        for _ in range(30):
            mid = (lo + hi) / 2
            if dd_pct(mid) > target:
                hi = mid
            else:
                lo = mid
        k = lo
    lots = rounded(k)
    for st in strats:
        want = raw[st["sid"]] * k
        if want < st["min_lot"] - 1e-9:
            notes.append(f"{st['name']}: the symbol minimum {st['min_lot']} lots is above the sized "
                         f"{want:.3f}, so it carries more risk than chosen")
    return lots, k, notes


def compute(pf: dict) -> dict:
    s = {**DEFAULT_SETTINGS, **pf.get("settings", {})}
    strats = [st for st in pf.get("strategies", []) if st.get("include", True) and st.get("trades")]
    if not strats:
        return {"empty": True}
    lots, k, notes = size(strats, s)
    trades = combine(strats, lots, s)
    dep = float(s["deposit"])
    m = metrics.full(trades, dep, curve_points=500)
    m["max_dd_pct_of_deposit"] = round(m.get("max_dd", 0) / dep * 100, 2)
    m["net_pct"] = round(m.get("profit", 0) / dep * 100, 1)
    yrs = metrics.years_between(m["date_from"], m["date_to"]) if trades else 1
    m["per_year"] = round(m.get("profit", 0) / yrs, 2)
    m["per_year_pct"] = round(m["per_year"] / dep * 100, 1)
    m["yearly_over_dd"] = round(m["per_year"] / m["max_dd"], 2) if m.get("max_dd") else 0
    months = list(m.get("monthly", {}).values())
    m["months_positive"] = sum(1 for v in months if v > 0)
    m["months_negative"] = sum(1 for v in months if v < 0)
    m["month_avg"] = round(float(np.mean(months)), 2) if months else 0
    m["month_best"] = max(m.get("monthly", {}).items(), key=lambda kv: kv[1]) if months else None
    m["month_worst"] = min(m.get("monthly", {}).items(), key=lambda kv: kv[1]) if months else None
    # individual curves sampled on the total's dates
    dates = [c[0] for c in m["curve"]]
    per = []
    for st in strats:
        mine = [t for t in trades if t["sid"] == st["sid"]]
        days = [t["time_out"][:10] for t in mine]
        cum = np.cumsum([t["profit"] for t in mine]) if mine else []
        series = []
        for d in dates:
            i = bisect_right(days, d)
            series.append(round(float(cum[i - 1]), 2) if i > 0 else 0.0)
        sm = metrics.fast(np.array([t["profit"] for t in mine]), dep, yrs)
        per.append({"sid": st["sid"], "name": st["name"], "symbol": st["symbol"], "timeframe": st.get("timeframe", ""),
                    "lots": lots[st["sid"]], "tested_lots": st["tested_lots"], "lot_input": st["lot_input"],
                    "net": sm["profit"], "max_dd": sm["max_dd"], "pf": sm["profit_factor"], "trades": sm["trades"],
                    "share_pct": round(sm["profit"] / m["profit"] * 100, 1) if m.get("profit") else 0,
                    "curve": series})
    corr = correlation_matrix(pf)
    inc = [st["sid"] for st in strats]
    vals = [corr["matrix"][i][j] for i, a in enumerate(corr["sids"]) for j, b in enumerate(corr["sids"])
            if i < j and a in inc and b in inc]
    m["avg_corr"] = round(float(np.mean(vals)), 3) if vals else 0
    m["strategies"] = len(strats)
    return {"metrics": m, "per_strategy": per, "scale": round(k, 4), "notes": notes, "settings": s,
            "corr": corr, "trades_count": len(trades)}


def correlation_matrix(pf: dict) -> dict:
    strats = [st for st in pf.get("strategies", []) if st.get("trades")]
    daily = {st["sid"]: metrics.daily_series(st["trades"], 1 / (st["tested_lots"] or 0.01)) for st in strats}
    sids = [st["sid"] for st in strats]
    n = len(sids)
    mat = [[1.0 if i == j else 0.0 for j in range(n)] for i in range(n)]
    for i in range(n):
        for j in range(i + 1, n):
            c = metrics.correlation(daily[sids[i]], daily[sids[j]])
            mat[i][j] = mat[j][i] = c
    return {"sids": sids, "names": [st["name"] for st in strats], "matrix": mat}


def find_smoothest(pf: dict, n: int) -> list[str]:
    """Greedy: start with the best single strategy, add whichever makes the combined curve
    straightest per unit of drawdown (R² x recovery factor), until n are picked."""
    s = {**DEFAULT_SETTINGS, **pf.get("settings", {}), "dd_target_on": False, "compounding": False, "mode": "risk"}
    pool = [st for st in pf["strategies"] if st.get("trades")]
    ticked = [st for st in pool if st.get("include", True)] or pool

    def score(group):
        lots = raw_lots(group, s)
        tr = combine(group, lots, s)
        if not tr:
            return -1e9
        m = metrics.full(tr, float(s["deposit"]), curve_points=50)
        return m.get("r2", 0) * max(m.get("recovery_factor", 0), 0)

    chosen = []
    while len(chosen) < min(n, len(ticked)):
        best = max((st for st in ticked if st not in chosen), key=lambda st: score(chosen + [st]))
        chosen.append(best)
    return [st["sid"] for st in chosen]


def export_zip(pf: dict) -> bytes:
    res = compute(pf)
    buf = io.BytesIO()
    by_sid = {st["sid"]: st for st in pf["strategies"]}
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        rows = ["strategy,symbol,timeframe,lot_input,lots,tested_lots,net,max_dd,pf,trades"]
        for p in res.get("per_strategy", []):
            st = by_sid[p["sid"]]
            lot_name = st.get("lot_input") or "Lots"
            if st.get("inputs"):
                text = setfile.build(st["inputs"], {**st.get("params", {}), lot_name: p["lots"]})
                if lot_name not in [i["name"] for i in st["inputs"]]:
                    text += f"{lot_name}={p['lots']}\r\n"
            else:
                params = {**st.get("params", {}), lot_name: p["lots"]}
                text = "; saved by Greenline EA Lab\r\n" + "".join(f"{k}={setfile.fmt(v)}\r\n" for k, v in params.items())
            safe = "".join(ch if ch.isalnum() or ch in "-_." else "_" for ch in st["name"])
            z.writestr(f"{safe}.set", setfile.encode(text))
            rows.append(f"{st['name']},{st['symbol']},{st.get('timeframe', '')},{lot_name},{p['lots']},"
                        f"{st['tested_lots']},{p['net']},{p['max_dd']},{p['pf']},{p['trades']}")
        z.writestr("portfolio.csv", "\n".join(rows))
        m = res.get("metrics", {})
        z.writestr("README.txt", (
            f"Portfolio: {pf['name']}\n"
            f"Deposit {res['settings']['deposit']}, sizing {res['settings']['mode']}, "
            f"compounding {'on' if res['settings']['compounding'] else 'off'}\n"
            f"Backtest net {m.get('profit', 0):,.2f}, max drawdown {m.get('max_dd', 0):,.2f} "
            f"({m.get('max_dd_pct_of_deposit', 0)}% of deposit), recovery factor {m.get('recovery_factor', 0)}\n\n"
            "Each .set file holds that strategy's inputs with the lot size from this portfolio.\n"
            "In MT5: attach the EA to the chart of its symbol and timeframe, Inputs tab > Load > pick the .set file.\n"
        ))
    return buf.getvalue()
