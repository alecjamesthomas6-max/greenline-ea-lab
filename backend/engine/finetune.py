"""Stage 3: re-optimise a candidate on a chosen window, then keep only variants
that also improve (or at least hold) on the history the tuning never saw.
"""
from __future__ import annotations

import copy

from .. import jobs, settings, store
from . import metrics
from .stress import today


def _pdd(trades: list[dict]) -> tuple[float, float, float]:
    """(net, max drawdown, net/maxDD) for a set of trades."""
    if not trades:
        return 0.0, 0.0, 0.0
    m = metrics.fast(__import__("numpy").array([t["profit"] for t in trades]), 100000, 1)
    net, dd = m["profit"], m["max_dd"]
    return net, dd, round(net / dd, 2) if dd > 0 else (99.0 if net > 0 else 0.0)


def split(trades, wf, wt):
    wf, wt = wf.replace(".", "-"), wt.replace(".", "-")
    tuned = [t for t in trades if wf <= t["time_out"][:10] <= wt]
    untouched = [t for t in trades if not (wf <= t["time_out"][:10] <= wt)]
    return tuned, untouched


def judge(orig: dict, var: dict, R: dict) -> dict:
    checks, verdict = [], "accept"

    def flag(level, text):
        nonlocal verdict
        checks.append({"level": level, "text": text})
        if level == "reject":
            verdict = "reject"
        elif level == "caution" and verdict == "accept":
            verdict = "caution"

    if var["tuned_pdd"] <= orig["tuned_pdd"]:
        flag("reject", f"not better in the tuned window (P/DD {var['tuned_pdd']} vs {orig['tuned_pdd']})")
    if orig["untouched_pdd"] > 0:
        drop = (orig["untouched_pdd"] - var["untouched_pdd"]) / orig["untouched_pdd"] * 100
        if drop > R["max_untouched_drop_pct"]:
            flag("reject", f"untouched P/DD falls {drop:.0f}% (limit {R['max_untouched_drop_pct']}%)")
        elif drop > 0:
            flag("caution", f"untouched P/DD falls {drop:.0f}%")
    elif var["untouched_pdd"] <= 0:
        flag("caution", "untouched period not profitable for either")
    if var["full_rf"] < orig["full_rf"]:
        flag("caution" if var["full_rf"] >= orig["full_rf"] * 0.8 else "reject",
             f"full-history RF {var['full_rf']} vs {orig['full_rf']}")
    if var["losing_untouched_years"] > orig["losing_untouched_years"] + R["max_extra_losing_years"]:
        flag("reject", f"{var['losing_untouched_years']} losing untouched years vs {orig['losing_untouched_years']}")
    if orig["untouched_trades"] and var["untouched_trades"] < orig["untouched_trades"] * 0.7:
        flag("caution", f"untouched trades {var['untouched_trades']} vs {orig['untouched_trades']}")
    return {"verdict": verdict, "checks": checks}


def describe(bt: dict, wf: str, wt: str, deposit: float) -> dict:
    trades = bt.get("trades", [])
    tuned, untouched = split(trades, wf, wt)
    tn, tdd, tpdd = _pdd(tuned)
    un, udd, updd = _pdd(untouched)
    m = metrics.full(trades, deposit, bt.get("date_from"), bt.get("date_to"))
    yearly_un = metrics.full(untouched, deposit).get("yearly", {}) if untouched else {}
    return {
        "tuned_net": tn, "tuned_dd": tdd, "tuned_pdd": tpdd,
        "untouched_net": un, "untouched_dd": udd, "untouched_pdd": updd, "untouched_trades": len(untouched),
        "losing_untouched_years": sum(1 for v in yearly_un.values() if v < 0),
        "full_net": m.get("profit", 0), "full_rf": m.get("recovery_factor", 0), "pf": m.get("profit_factor", 0),
        "ep": m.get("expected_payoff", 0), "sharpe": m.get("sharpe", 0), "max_dd": m.get("max_dd", 0),
        "trades": m.get("trades", 0), "curve": m.get("curve", []), "yearly": m.get("yearly", {}),
    }


def start(run_id: str, cid: str, window_from: str, window_to: str, inputs: list[dict],
          top_k: int = 10, history_from: str | None = None, history_to: str | None = None,
          criterion: str = "recovery_factor", rules: dict | None = None) -> dict:
    s = settings.get()
    run = store.load("runs", run_id)
    cand = next(c for c in run["candidates"] if c["cid"] == cid)
    R = {"max_untouched_drop_pct": 20, "max_extra_losing_years": 1, **(rules or {})}
    hf = history_from or s["history_start"]
    ht = history_to or today()
    ft = {"id": store.new_id("tune"), "run_id": run_id, "run_name": run["name"], "cid": cid,
          "window_from": window_from, "window_to": window_to, "history_from": hf, "history_to": ht,
          "inputs": inputs, "criterion": criterion, "rules": R, "status": "running", "variants": []}
    store.save("finetune", ft)
    base = {"expert": run["expert"], "symbol": run["symbol"], "timeframe": run["timeframe"],
            "deposit": run["deposit"], "currency": run["currency"], "leverage": run["leverage"],
            "model": run["model"]}

    def work(job: jobs.Job):
        job.say(f"Re-optimising {cid} on {window_from} to {window_to}")
        out = {}
        spec = {**base, "inputs": inputs, "optimization": "genetic", "criterion": criterion,
                "date_from": window_from, "date_to": window_to}
        jobs.run_tasks(job, [{"label": f"{cid} · tune window", "spec": spec}],
                       lambda t, r: out.update(r), max_workers=1)
        passes = out.get("passes", [])
        if not passes:
            raise RuntimeError(out.get("error") or "the optimisation returned no passes")
        picks, seen = [], set()

        def take(key, n, label, reverse=True):
            for p in sorted([p for p in passes if p.get("profit", 0) > 0], key=lambda p: p.get(key, 0), reverse=reverse):
                if len([x for x in picks if x[1] == label]) >= n or len(picks) >= top_k:
                    break
                if p["pass"] in seen:
                    continue
                seen.add(p["pass"])
                picks.append((p, label))

        take("profit", 2, "profit")
        take("recovery_factor", 3, "recovery factor")
        take("equity_dd_pct", 2, "smallest drawdown", reverse=False)
        take("sharpe", 2, "Sharpe ratio")
        take("result", top_k, "criterion")
        job.say(f"{len(passes):,} passes. Backtesting the original and {len(picks)} variants on the full history")
        fixed = {i["name"]: i["value"] for i in run["inputs"]}
        tasks = [{"label": f"{cid} · original", "key": "orig",
                  "spec": {**base, "inputs": run["inputs"], "optimization": "none",
                           "values": {**fixed, **cand["params"]}, "date_from": hf, "date_to": ht}}]
        for i, (p, label) in enumerate(picks):
            tasks.append({"label": f"V{i + 1:02d} · pass {p['pass']}", "key": f"V{i + 1:02d}", "pass": p["pass"],
                          "why": label, "params": p["params"],
                          "spec": {**base, "inputs": run["inputs"], "optimization": "none",
                                   "values": {**fixed, **cand["params"], **p["params"]}, "date_from": hf, "date_to": ht}})
        res = {}
        jobs.run_tasks(job, tasks, lambda t, r: res.__setitem__(t["key"], (t, {**r, "date_from": hf, "date_to": ht})))
        orig = describe(res["orig"][1], window_from, window_to, run["deposit"])
        variants = []
        for key, (t, r) in sorted(res.items()):
            if key == "orig":
                continue
            if r.get("error"):
                variants.append({"key": key, "pass": t["pass"], "why": t["why"], "verdict": "error",
                                 "checks": [{"level": "reject", "text": r["error"]}]})
                continue
            d = describe(r, window_from, window_to, run["deposit"])
            j = judge(orig, d, R)
            variants.append({"key": key, "pass": t["pass"], "why": t["why"],
                             "params": {**cand["params"], **t["params"]}, **d, **j})
        rec = store.load("finetune", ft["id"])
        rec.update(status="done", original=orig, variants=variants, passes=len(passes),
                   summary=(f"{sum(1 for v in variants if v['verdict'] == 'accept')} of {len(variants)} variants pass "
                            f"all checks, {sum(1 for v in variants if v['verdict'] == 'caution')} with a caution."))
        store.save("finetune", rec)
        job.say(rec["summary"])
        return {"finetune_id": ft["id"]}

    job = jobs.start("finetune", f"Finetune · {cid}", work)
    store.update("finetune", ft["id"], job_id=job.id)
    return {"finetune_id": ft["id"], "job_id": job.id}


def accept(ft_id: str, key: str) -> dict:
    ft = store.load("finetune", ft_id)
    v = next(x for x in ft["variants"] if x["key"] == key)
    run = store.load("runs", ft["run_id"])
    n = sum(1 for c in run["candidates"] if c["cid"].startswith(ft["cid"] + "t")) + 1
    cid = f"{ft['cid']}t{n}"
    run["candidates"].append({
        "cid": cid, "pass": v["pass"], "family": "tuned", "members": 1, "params": copy.deepcopy(v["params"]),
        "picked_as": f"finetuned from {ft['cid']} on {ft['window_from']} to {ft['window_to']} ({v['why']})",
        "different": False, "source": "finetune", "finetune_id": ft_id,
        "metrics": {"profit": v["full_net"], "profit_factor": v["pf"], "recovery_factor": v["full_rf"],
                    "expected_payoff": v["ep"], "sharpe": v["sharpe"], "max_dd": v["max_dd"], "trades": v["trades"]},
    })
    store.save("runs", run)
    v["accepted_as"] = cid
    store.save("finetune", ft)
    return {"cid": cid}
