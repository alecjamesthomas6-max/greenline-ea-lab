"""Stage 2: stress test candidates and give each a PASS / CAUTION / FAIL verdict.

A  out-of-sample / full history   - does it hold up on the years the optimiser never saw?
B  real ticks vs 1-minute OHLC    - does it only work on rough data?
C  parameter perturbation         - does it fall apart when the inputs move a little?
D  other symbols                  - does the idea work elsewhere (optional)?
E  higher costs                   - does a wider spread / more slippage kill it?
The overall verdict is the worst of the tests that ran.
"""
from __future__ import annotations

import datetime as dt
import random
import statistics

from .. import jobs, settings, store
from . import metrics

ORDER = {"PASS": 0, "CAUTION": 1, "FAIL": 2, "ERROR": 2}
TEST_NAMES = {
    "A": "Out-of-sample / full history",
    "B": "Real ticks vs 1-minute OHLC",
    "C": "Parameter perturbation",
    "D": "Other symbols",
    "E": "Higher costs",
}


def worst(*vs: str) -> str:
    vs = [v for v in vs if v]
    return max(vs, key=lambda v: ORDER.get(v, 0)) if vs else "PASS"


def today() -> str:
    return dt.date.today().strftime("%Y.%m.%d")


def months_back(date: str, months: int) -> str:
    d = dt.datetime.strptime(date, "%Y.%m.%d").date()
    y, m = d.year, d.month - months
    while m <= 0:
        m += 12
        y -= 1
    return dt.date(y, m, min(d.day, 28)).strftime("%Y.%m.%d")


# --------------------------------------------------------------------------- cost estimate
def money_per_point_per_lot(trades: list[dict]) -> tuple[float, float]:
    """Estimate (point size, money per point per 1 lot) from the trades themselves."""
    digits = 0
    for t in trades[:500]:
        for p in (t["price_in"], t["price_out"]):
            s = f"{p:.6f}".rstrip("0")
            digits = max(digits, len(s.split(".")[1]) if "." in s else 0)
    point = 10 ** -digits if digits else 1.0
    vals = []
    for t in trades:
        move = (t["price_out"] - t["price_in"]) * (1 if t["dir"] == "buy" else -1)
        if abs(move) > point * 5 and t["lots"] > 0:
            v = t["profit"] / (move / point * t["lots"])
            if v > 0:
                vals.append(v)
    return point, (statistics.median(vals) if vals else 1.0)


def with_extra_cost(trades: list[dict], extra_points: float) -> list[dict]:
    point, vpp = money_per_point_per_lot(trades)
    return [{**t, "profit": round(t["profit"] - extra_points * vpp * t["lots"], 2)} for t in trades]


# --------------------------------------------------------------------------- verdicts
def judge_A(res: dict, run: dict, R: dict) -> dict:
    trades = res.get("trades", [])
    m = metrics.full(trades, run["deposit"], res["date_from"], res["date_to"],
                     in_sample=(run["is_from"], run["is_to"]))
    isf, ist = run["is_from"].replace(".", "-"), run["is_to"].replace(".", "-")
    oos = [t for t in trades if not (isf <= t["time_out"][:10] <= ist)]
    ins = [t for t in trades if isf <= t["time_out"][:10] <= ist]
    oos_net = round(sum(t["profit"] for t in oos), 2)
    full_years = metrics.years_between(res["date_from"], res["date_to"])
    is_years = metrics.years_between(run["is_from"], run["is_to"])
    oos_years = max(full_years - is_years, 1e-9)
    is_tpy = len(ins) / is_years
    oos_tpy = len(oos) / oos_years if oos_years > 0.05 else is_tpy
    reasons, v = [], "PASS"
    net = m.get("profit", 0)
    if not oos:
        reasons.append("no out-of-sample trades: widen the history window")
        v = worst(v, "CAUTION")
    elif oos_net <= 0:
        reasons.append(f"out-of-sample net {oos_net:,.0f} is not positive")
        v = "FAIL"
    if m.get("profit_factor", 0) < R["A_fail_min_pf"]:
        reasons.append(f"full-history PF {m.get('profit_factor', 0):.2f} < {R['A_fail_min_pf']}")
        v = "FAIL"
    elif m.get("profit_factor", 0) < R["A_caution_min_pf"]:
        reasons.append(f"full-history PF {m.get('profit_factor', 0):.2f} < {R['A_caution_min_pf']}")
        v = worst(v, "CAUTION")
    if m.get("r2", 0) < R["A_caution_min_r2"]:
        reasons.append(f"curve R² {m.get('r2', 0):.2f} < {R['A_caution_min_r2']} (uneven growth)")
        v = worst(v, "CAUTION")
    tags = m.get("yearly_tags", {})
    bad = [(y, p) for y, p in m.get("yearly", {}).items()
           if tags.get(y) == "out-of-sample" and p < 0 and net > 0 and -p > net * R["A_caution_year_loss_pct"] / 100]
    if bad:
        reasons.append("losing out-of-sample year(s): " + ", ".join(f"{y} {p:,.0f}" for y, p in bad)
                       + f" (more than {R['A_caution_year_loss_pct']}% of net)")
        v = worst(v, "CAUTION")
    if oos and is_tpy > 0 and oos_tpy < is_tpy * R["A_caution_trade_drop_pct"] / 100:
        reasons.append(f"trades/year drop out-of-sample: {oos_tpy:.0f} vs {is_tpy:.0f} in-sample")
        v = worst(v, "CAUTION")
    g = m["shape"]["grade"]
    if metrics.grade_at_or_below(g, R["A_fail_shape"]):
        reasons.append(f"curve shape {g}")
        v = "FAIL"
    elif metrics.grade_at_or_below(g, R["A_caution_shape"]):
        reasons.append(f"curve shape {g}")
        v = worst(v, "CAUTION")
    summary = (f"net {net:,.0f} · PF {m.get('profit_factor', 0):.2f} · RF {m.get('recovery_factor', 0):.2f} · "
               f"DD {m.get('max_dd', 0):,.0f} · {m.get('trades_per_year', 0):.0f} tr/y · R² {m.get('r2', 0):.2f}")
    return {"verdict": v, "reasons": reasons, "summary": summary, "metrics": m, "oos_net": oos_net,
            "oos_trades": len(oos), "is_tpy": round(is_tpy, 1), "oos_tpy": round(oos_tpy, 1), "shape": m["shape"]}


def judge_B(ohlc: dict, ticks: dict, run: dict, R: dict) -> dict:
    mo = metrics.full(ohlc.get("trades", []), run["deposit"], ohlc.get("date_from"), ohlc.get("date_to"))
    mt = metrics.full(ticks.get("trades", []), run["deposit"], ticks.get("date_from"), ticks.get("date_to"))
    pfo, pft = mo.get("profit_factor", 0), mt.get("profit_factor", 0)
    ratio = round(pft / pfo, 3) if pfo else 0
    reasons = []
    if pft < 1:
        v = "FAIL"
        reasons.append(f"real-tick PF {pft:.2f} below 1")
    elif ratio >= R["B_pass_ratio"]:
        v = "PASS"
    elif ratio >= R["B_caution_ratio"]:
        v = "CAUTION"
        reasons.append(f"PF ratio {ratio:.2f} < {R['B_pass_ratio']}")
    else:
        v = "FAIL"
        reasons.append(f"PF ratio {ratio:.2f} < {R['B_caution_ratio']}")
    summary = (f"PF {pft:.2f} ticks / {pfo:.2f} OHLC · ratio {ratio:.2f} · trades {mt.get('trades', 0)} / "
               f"{mo.get('trades', 0)} · win rate {mt.get('win_rate', 0)}% / {mo.get('win_rate', 0)}%")
    return {"verdict": v, "reasons": reasons, "summary": summary, "ratio": ratio,
            "ohlc": _slim(mo), "ticks": _slim(mt)}


def judge_C(base_pf: float, variants: list[dict], R: dict) -> dict:
    ok = [x for x in variants if not x.get("error")]
    if not ok:
        return {"verdict": "ERROR", "reasons": ["no variant finished"], "summary": "", "variants": variants}
    prof = sum(1 for x in ok if x["net"] > 0) / len(ok) * 100
    med = statistics.median(x["pf"] for x in ok)
    reasons = []
    if prof >= R["C_pass_profitable_pct"]:
        v = "PASS"
    elif prof >= R["C_caution_profitable_pct"]:
        v = "CAUTION"
        reasons.append(f"only {prof:.0f}% of the variants are profitable")
    else:
        v = "FAIL"
        reasons.append(f"only {prof:.0f}% of the variants are profitable")
    if base_pf and med < base_pf * R["C_min_median_pf_ratio"]:
        v = worst(v, "CAUTION")
        reasons.append(f"median PF {med:.2f} is under {R['C_min_median_pf_ratio']:.0%} of the base {base_pf:.2f}")
    summary = f"{prof:.0f}% of {len(ok)} variants profitable · median PF {med:.2f} vs {base_pf:.2f} base"
    return {"verdict": v, "reasons": reasons, "summary": summary, "variants": variants,
            "profitable_pct": round(prof), "median_pf": round(med, 2)}


def judge_D(rows: list[dict], R: dict) -> dict:
    ok = [x for x in rows if not x.get("error")]
    if not ok:
        return {"verdict": "ERROR", "reasons": ["no symbol finished"], "summary": "", "symbols": rows}
    prof = sum(1 for x in ok if x["net"] > 0) / len(ok) * 100
    reasons = []
    if prof >= R["D_pass_profitable_pct"]:
        v = "PASS"
    elif prof >= R["D_caution_profitable_pct"] or not R.get("D_can_fail"):
        v = "CAUTION"
        reasons.append(f"profitable on {prof:.0f}% of the other symbols")
    else:
        v = "FAIL"
        reasons.append(f"profitable on {prof:.0f}% of the other symbols")
    summary = " · ".join(f"{x['symbol']} PF {x['pf']:.2f}" for x in ok)
    return {"verdict": v, "reasons": reasons, "summary": summary, "symbols": rows, "profitable_pct": round(prof)}


def judge_E(trades: list[dict], run: dict, R: dict, date_from: str, date_to: str) -> dict:
    hi = with_extra_cost(trades, R["E_extra_points"])
    m0 = metrics.full(trades, run["deposit"], date_from, date_to)
    m1 = metrics.full(hi, run["deposit"], date_from, date_to)
    pf = m1.get("profit_factor", 0)
    reasons = []
    if pf >= R["E_pass_min_pf"]:
        v = "PASS"
    elif pf >= R["E_caution_min_pf"]:
        v = "CAUTION"
        reasons.append(f"PF with +{R['E_extra_points']} pts per trade is {pf:.2f}")
    else:
        v = "FAIL"
        reasons.append(f"PF with +{R['E_extra_points']} pts per trade is {pf:.2f}")
    summary = (f"+{R['E_extra_points']} pts/trade: PF {m0.get('profit_factor', 0):.2f} → {pf:.2f} · "
               f"net {m0.get('profit', 0):,.0f} → {m1.get('profit', 0):,.0f}")
    return {"verdict": v, "reasons": reasons, "summary": summary, "pf_after": pf,
            "net_after": m1.get("profit", 0), "curve": m1.get("curve", [])}


def _slim(m: dict) -> dict:
    return {k: m.get(k) for k in ("profit", "profit_factor", "recovery_factor", "trades", "win_rate",
                                  "max_dd", "r2", "curve", "date_from", "date_to")}


# --------------------------------------------------------------------------- perturbation
def perturb(inputs: list[dict], values: dict, n: int, pct: float, seed: str) -> list[dict]:
    rng = random.Random(seed)
    opt = [i for i in inputs if i.get("optimize") and i.get("kind") in ("int", "float")]
    out = []
    for _ in range(n):
        v = dict(values)
        for inp in opt:
            cur = float(values.get(inp["name"], inp["value"]))
            step = float(inp.get("step") or 0) or abs(cur) * 0.01 or 1
            span = max(abs(cur) * pct / 100, step)
            new = cur + rng.uniform(-span, span)
            new = round(new / step) * step
            if inp["kind"] == "int":
                new = int(round(new))
                if new == int(cur) and span >= 1:
                    new = int(cur + rng.choice([-1, 1]) * max(1, int(step)))
            else:
                new = round(new, 6)
            v[inp["name"]] = new
        out.append(v)
    return out


# --------------------------------------------------------------------------- batch
def start_batch(run_id: str, cids: list[str], tests: list[str], overrides: dict) -> dict:
    s = settings.get()
    R = {**s["rules"], **overrides.get("rules", {})}
    run = store.load("runs", run_id)
    cands = {c["cid"]: c for c in run["candidates"]}
    hist_from = overrides.get("history_from") or s["history_start"]
    hist_to = overrides.get("history_to") or today()
    b_from = months_back(hist_to, int(R["B_window_months"]))
    batch = {
        "id": store.new_id("stress"), "run_id": run_id, "run_name": run["name"], "cids": cids,
        "tests": tests, "rules": R, "history_from": hist_from, "history_to": hist_to,
        "status": "running", "results": {c: {"cid": c, "tests": {}} for c in cids},
    }
    store.save("stress", batch)
    base_spec = {"expert": run["expert"], "symbol": run["symbol"], "timeframe": run["timeframe"],
                 "deposit": run["deposit"], "currency": run["currency"], "leverage": run["leverage"],
                 "inputs": run["inputs"], "optimization": "none"}
    tasks = []
    for cid in cids:
        vals = cands[cid]["params"]
        if "A" in tests or "E" in tests:
            tasks.append({"label": f"{cid} · A · full history", "cid": cid, "test": "A",
                          "spec": {**base_spec, "values": vals, "model": run["model"],
                                   "date_from": hist_from, "date_to": hist_to}})
        if "B" in tests:
            for model, tag in (("ohlc_m1", "B_ohlc"), ("real_ticks", "B_ticks")):
                tasks.append({"label": f"{cid} · B · {'OHLC' if model == 'ohlc_m1' else 'real ticks'}", "cid": cid,
                              "test": tag, "spec": {**base_spec, "values": vals, "model": model,
                                                    "date_from": b_from, "date_to": hist_to}})
        if "C" in tests:
            for k, pv in enumerate(perturb(run["inputs"], vals, int(R["C_variants"]), float(R["C_jitter_pct"]),
                                           f"{batch['id']}{cid}")):
                tasks.append({"label": f"{cid} · C · variant {k + 1}", "cid": cid, "test": "C", "k": k,
                              "spec": {**base_spec, "values": pv, "model": run["model"],
                                       "date_from": run["is_from"], "date_to": hist_to}})
        if "D" in tests:
            for sym in [x.strip() for x in str(R["D_symbols"]).split(",") if x.strip() and x.strip() != run["symbol"]]:
                tasks.append({"label": f"{cid} · D · {sym}", "cid": cid, "test": "D", "symbol": sym,
                              "spec": {**base_spec, "symbol": sym, "values": vals, "model": run["model"],
                                       "date_from": hist_from, "date_to": hist_to}})
    raw: dict[str, dict] = {cid: {"C": [], "D": []} for cid in cids}

    def on_result(task, res):
        r = raw[task["cid"]]
        res = {**res, "date_from": task["spec"]["date_from"], "date_to": task["spec"]["date_to"]}
        t = task["test"]
        if t == "C":
            m = metrics.full(res.get("trades", []), run["deposit"], res["date_from"], res["date_to"]) if not res.get("error") else {}
            r["C"].append({"k": task["k"], "values": task["spec"]["values"], "error": res.get("error"),
                           "net": m.get("profit", 0), "pf": m.get("profit_factor", 0), "trades": m.get("trades", 0),
                           "curve": m.get("curve", [])[::4]})
        elif t == "D":
            m = metrics.full(res.get("trades", []), run["deposit"], res["date_from"], res["date_to"]) if not res.get("error") else {}
            r["D"].append({"symbol": task["symbol"], "error": res.get("error"), "net": m.get("profit", 0),
                           "pf": m.get("profit_factor", 0), "trades": m.get("trades", 0)})
        else:
            r[t] = res
        finish_candidate(task["cid"])

    def finish_candidate(cid: str):
        """Judge whatever tests of this candidate are complete; save."""
        r, out = raw[cid], batch["results"][cid]["tests"]
        if "A" in r and "A" not in out and "A" in tests:
            out["A"] = judge_A(r["A"], run, R) if not r["A"].get("error") else _err(r["A"])
        if "B_ohlc" in r and "B_ticks" in r and "B" not in out:
            bad = r["B_ohlc"].get("error") or r["B_ticks"].get("error")
            out["B"] = _err({"error": bad}) if bad else judge_B(r["B_ohlc"], r["B_ticks"], run, R)
        n_c = int(R["C_variants"]) if "C" in tests else 0
        if n_c and len(r["C"]) == n_c and "C" not in out:
            base_pf = (out.get("A") or {}).get("metrics", {}).get("profit_factor") or cands[cid]["metrics"].get("profit_factor", 0)
            out["C"] = judge_C(base_pf, sorted(r["C"], key=lambda x: x["k"]), R)
        n_d = len([x for x in str(R["D_symbols"]).split(",") if x.strip() and x.strip() != run["symbol"]]) if "D" in tests else 0
        if n_d and len(r["D"]) == n_d and "D" not in out:
            out["D"] = judge_D(r["D"], R)
        if "E" in tests and "A" in r and "E" not in out and not r["A"].get("error"):
            out["E"] = judge_E(r["A"]["trades"], run, R, r["A"]["date_from"], r["A"]["date_to"])
        done = all(k in out for k in tests)
        batch["results"][cid]["overall"] = worst(*[out[k]["verdict"] for k in out]) if out else ""
        batch["results"][cid]["complete"] = done
        batch["results"][cid]["reasons"] = [f"{k}: {x}" for k in sorted(out) for x in out[k].get("reasons", [])]
        store.save("stress", batch)

    def work(job: jobs.Job):
        job.say(f"{len(tasks)} backtests for {len(cids)} candidates")
        jobs.run_tasks(job, tasks, on_result)
        # duplicates: daily P/L correlation between candidates (from test A)
        daily = {cid: metrics.daily_series(raw[cid]["A"]["trades"]) for cid in cids
                 if "A" in raw[cid] and not raw[cid]["A"].get("error")}
        ids = list(daily)
        for i, a in enumerate(ids):
            for b in ids[i + 1:]:
                c = metrics.correlation(daily[a], daily[b])
                if c >= R["dup_corr"]:
                    ra = batch["results"][a]["tests"].get("A", {}).get("metrics", {}).get("recovery_factor", 0)
                    rb = batch["results"][b]["tests"].get("A", {}).get("metrics", {}).get("recovery_factor", 0)
                    keep, drop = (a, b) if ra >= rb else (b, a)
                    batch["results"][drop]["duplicate_of"] = {"cid": keep, "corr": c}
        batch["status"] = "done"
        store.save("stress", batch)
        return {"batch_id": batch["id"]}

    job = jobs.start("stress", f"Stress test · {run['name']} · {len(cids)} candidates", work)
    batch["job_id"] = job.id
    store.save("stress", batch)
    return {"batch_id": batch["id"], "job_id": job.id}


def _err(res: dict) -> dict:
    return {"verdict": "ERROR", "reasons": [str(res.get("error"))], "summary": "test did not finish"}


def overview(run_id: str) -> list[dict]:
    """One row per candidate with its latest result for each test across all batches."""
    run = store.load("runs", run_id)
    rows = {c["cid"]: {"cid": c["cid"], "pass": c.get("pass"), "symbol": run["symbol"], "timeframe": run["timeframe"],
                       "params": c["params"], "note": c.get("note", ""), "tests": {}, "batches": []}
            for c in run.get("candidates", [])}
    batches = sorted([b for b in store.list_all("stress") if b["run_id"] == run_id], key=lambda b: b["created"])
    for b in batches:
        for cid, res in b["results"].items():
            if cid not in rows:
                continue
            rows[cid]["batches"].append(b["id"])
            for k, t in res.get("tests", {}).items():
                rows[cid]["tests"][k] = {"verdict": t["verdict"], "summary": t.get("summary", ""), "batch": b["id"]}
            if res.get("duplicate_of"):
                rows[cid]["duplicate_of"] = res["duplicate_of"]
    for r in rows.values():
        r["overall"] = worst(*[t["verdict"] for t in r["tests"].values()]) if r["tests"] else ""
    return [r for r in rows.values()]
