"""Stage 1: optimise in-sample, then pick candidates from the passes.

Similar passes (parameters close together) are grouped into families; the best
pass of each strong family becomes a candidate, plus a few passes that are the
most different from everything already picked.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np

from .. import jobs, store
from ..mt5 import setfile

SORT_KEYS = {
    "balance": "profit", "profit_factor": "profit_factor", "expected_payoff": "expected_payoff",
    "drawdown_min": "equity_dd_pct", "recovery_factor": "recovery_factor", "sharpe": "sharpe",
    "custom": "custom", "complex": "result",
}


def _vec(params: dict, opt_inputs: list[dict]) -> np.ndarray:
    v = []
    for inp in opt_inputs:
        x = params.get(inp["name"], inp["value"])
        if inp.get("kind") == "bool":
            v.append(1.0 if x in (True, "true", 1) else 0.0)
            continue
        try:
            a, b = float(inp["start"]), float(inp["stop"])
            v.append((float(x) - a) / (b - a) if b > a else 0.0)
        except (TypeError, ValueError):
            v.append(0.0)
    return np.array(v or [0.0])


def pick_candidates(run: dict, passes: list[dict]) -> tuple[list[dict], dict]:
    f = run.get("filters", {})
    min_tpy = float(f.get("min_trades_per_year", 20))
    min_pf = float(f.get("min_pf", 1.1))
    max_dd = float(f.get("max_equity_dd_pct", 50))
    n_fam = int(f.get("families", 20))
    n_diff = int(f.get("different", 5))
    radius = float(f.get("family_radius", 0.2))
    years = float(run.get("is_years", 1)) or 1
    crit = run.get("criterion", "recovery_factor")
    key = SORT_KEYS.get(crit, "result")
    opt_inputs = [i for i in run["inputs"] if i.get("optimize") and i.get("kind") != "string"]

    losing = below_floor = failed = no_trades = 0
    eligible = []
    for p in passes:
        tpy = (p.get("trades") or 0) / years
        p["trades_per_year"] = round(tpy, 1)
        if not p.get("trades"):
            no_trades += 1
        elif (p.get("profit") or 0) <= 0:
            losing += 1
        elif tpy < min_tpy:
            below_floor += 1
        elif p.get("profit_factor", 0) < min_pf or p.get("equity_dd_pct", 0) > max_dd:
            failed += 1
        else:
            eligible.append(p)
    reverse = crit != "drawdown_min"
    eligible.sort(key=lambda p: p.get(key, 0), reverse=reverse)

    families: list[dict] = []
    for p in eligible:
        v = _vec(p["params"], opt_inputs)
        for fam in families:
            if float(np.max(np.abs(v - fam["vec"]))) <= radius:
                fam["members"] += 1
                p["family"] = fam["id"]
                break
        else:
            fam = {"id": f"F{len(families) + 1}", "vec": v, "leader": p, "members": 1}
            families.append(fam)
            p["family"] = fam["id"]

    picks: list[dict] = []
    for fam in families[:n_fam]:
        picks.append({"pass": fam["leader"], "family": fam["id"], "members": fam["members"],
                      "picked_as": f"best of family {fam['id']} ({fam['members']} similar passes)",
                      "different": False})
    rest = families[n_fam:]
    if rest and picks:
        # only consider the better half of the remaining families
        pool = rest[: max(n_diff * 4, len(rest) // 2)]
        for _ in range(n_diff):
            best, best_d, nearest = None, -1.0, None
            for fam in pool:
                ds = [(float(np.linalg.norm(fam["vec"] - _vec(pk["pass"]["params"], opt_inputs))), pk) for pk in picks]
                d, pk = min(ds, key=lambda t: t[0])
                if d > best_d:
                    best, best_d, nearest = fam, d, pk
            if best is None:
                break
            pool.remove(best)
            picks.append({"pass": best["leader"], "family": best["id"], "members": best["members"],
                          "picked_as": f"most different from the rest; nearest pick is {{near:{nearest['pass']['pass']}}} at {best_d:.2f}",
                          "different": True})
    cands = []
    by_pass = {}
    for i, pk in enumerate(picks):
        cid = f"C{i + 1:02d}"
        by_pass[pk["pass"]["pass"]] = cid
        p = pk["pass"]
        cands.append({
            "cid": cid, "pass": p["pass"], "family": pk["family"], "members": pk["members"],
            "picked_as": pk["picked_as"], "different": pk["different"], "params": p["params"],
            "metrics": {k: p.get(k) for k in ("profit", "profit_factor", "recovery_factor", "expected_payoff",
                                               "sharpe", "equity_dd_pct", "trades", "trades_per_year", "max_dd")},
            "source": "optimisation",
        })
    for c in cands:
        if "{near:" in c["picked_as"]:
            import re
            m = re.search(r"\{near:(\d+)\}", c["picked_as"])
            c["picked_as"] = c["picked_as"].replace(m.group(0), by_pass.get(int(m.group(1)), "?"))
    hint = ""
    if passes and no_trades == len(passes):
        hint = ("No pass opened a single trade. Usual causes: the symbol has no price history for these dates "
                "at this broker (open a chart of it in MT5 and scroll back, or start later), the symbol name is "
                "different (e.g. XAUUSD.r or GOLD), or the EA's inputs keep it from trading.")
    elif passes and no_trades > len(passes) * 0.5:
        hint = f"{no_trades:,} of {len(passes):,} passes opened no trades; check the symbol's history and the EA's inputs."
    summary = {
        "passes": len(passes), "losing": losing, "no_trades": no_trades, "hint": hint, "below_floor": below_floor, "failed": failed,
        "eligible": len(eligible), "families": len(families), "picked": len(cands),
        "text": (f"{len(passes):,} passes: {no_trades:,} with no trades, {losing:,} losing, {below_floor:,} below the trade floor "
                 f"({min_tpy:g} trades/year), {failed:,} failed the PF/drawdown filters, "
                 f"{len(eligible):,} eligible in {len(families):,} families, {len(cands)} picked as candidates."),
    }
    return cands, summary


def start_run(run: dict) -> dict:
    from .metrics import years_between

    run["id"] = store.new_id("run")
    run["status"] = "running"
    run["is_years"] = years_between(run["is_from"], run["is_to"])
    run.setdefault("candidates", [])
    store.save("runs", run)

    def work(job: jobs.Job):
        job.say(f"Optimising {run['symbol']} {run['timeframe']} {run['is_from']} to {run['is_to']}")
        spec = {
            "expert": run["expert"], "symbol": run["symbol"], "timeframe": run["timeframe"],
            "date_from": run["is_from"], "date_to": run["is_to"], "model": run["model"],
            "optimization": run["optimization"], "criterion": run["criterion"],
            "deposit": run["deposit"], "currency": run["currency"], "leverage": run["leverage"],
            "inputs": run["inputs"], "agents": run.get("agents", "local"),
        }
        out = {}

        def on_result(task, res):
            out.update(res)

        jobs.run_tasks(job, [{"label": f"{run['name']} · optimisation", "spec": spec}], on_result, max_workers=1)
        if out.get("error"):
            raise RuntimeError(out["error"])
        passes = out.get("passes", [])
        job.say(f"{len(passes):,} passes back. Grouping into families...")
        cands, summary = pick_candidates(run, passes)
        r = store.load("runs", run["id"])
        r.update(status="done", passes=passes, summary=summary, candidates=cands, job_id=None,
                 report_file=out.get("report_file"))
        store.save("runs", r)
        job.say(summary["text"])
        return {"run_id": run["id"]}

    job = jobs.start("optimize", f"Optimise · {run['name']}", work)
    store.update("runs", run["id"], job_id=job.id)
    return {"run_id": run["id"], "job_id": job.id}


def repick(run_id: str, filters: dict) -> dict:
    run = store.load("runs", run_id)
    rf = run.get("report_file")
    if rf and Path(rf).exists():  # re-read the MT5 report so parser fixes apply to old runs
        from ..mt5 import report as report_mod
        run["passes"] = report_mod.parse_optimization_xml(Path(rf).read_bytes())
    run["filters"] = {**run.get("filters", {}), **filters}
    old = {c["pass"]: c for c in run.get("candidates", []) if c.get("source") == "optimisation"}
    extra = [c for c in run.get("candidates", []) if c.get("source") != "optimisation"]
    cands, summary = pick_candidates(run, run.get("passes", []))
    for c in cands:
        if c["pass"] in old and old[c["pass"]].get("note"):
            c["note"] = old[c["pass"]]["note"]
    run["candidates"] = cands + extra
    run["summary"] = summary
    return store.save("runs", run)


def import_run(name: str, expert: str, symbol: str, timeframe: str, is_from: str, is_to: str,
               set_inputs: list[dict], passes: list[dict], criterion: str, deposit: float) -> dict:
    """Use an optimisation you already ran in MT5 (its exported XML) as a run."""
    from .metrics import years_between

    run = {
        "id": store.new_id("run"), "name": name, "expert": expert, "symbol": symbol, "timeframe": timeframe,
        "is_from": is_from, "is_to": is_to, "model": "ohlc_m1", "optimization": "genetic", "criterion": criterion,
        "deposit": deposit, "currency": "USD", "leverage": 500, "inputs": set_inputs, "status": "done",
        "is_years": years_between(is_from, is_to), "imported": True,
    }
    if not run["inputs"] and passes:
        run["inputs"] = [{"name": k, "value": v, "kind": setfile.kind_of(v), "optimize": False}
                         for k, v in passes[0]["params"].items()]
    cands, summary = pick_candidates(run, passes)
    run.update(passes=passes, candidates=cands, summary=summary)
    return store.save("runs", run)
