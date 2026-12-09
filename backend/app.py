"""Greenline EA Lab - FastAPI backend. Start with:  python run.py"""
from __future__ import annotations

import csv
import io
import platform
from pathlib import Path

from fastapi import Body, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from . import jobs, settings, store
from .engine import finetune, live, optimize, portfolio, stress
from .engine import metrics as M
from .mt5 import demo, ini, report, setfile
from .mt5 import terminals as terminals_mod

VERSION = "0.1.0"
FRONTEND = Path(__file__).resolve().parent.parent / "frontend"
app = FastAPI(title="Greenline EA Lab", version=VERSION)


def need(rec, what="record"):
    if rec is None:
        raise HTTPException(404, f"{what} not found")
    return rec


# --------------------------------------------------------------------------- status & settings
@app.get("/api/status")
def status():
    s = settings.get()
    try:
        import MetaTrader5  # noqa: F401
        mt5_pkg = True
    except ImportError:
        mt5_pkg = False
    active = [j.to_dict() | {"result": None, "log": []} for j in jobs.JOBS.values() if j.status == "running"]
    terms = jobs.terminals()
    ready = len(terms) if s["demo_mode"] else sum(1 for t in terms if not terminals_mod.check(t, s.get("portable", True)))
    return {"version": VERSION, "demo_mode": s["demo_mode"], "platform": platform.system(),
            "terminals": ready, "terminals_total": len(terms), "mt5_package": mt5_pkg, "active_jobs": active,
            "counts": {c: len(store.list_all(c)) for c in ("runs", "stress", "finetune", "portfolios", "live")}}


@app.get("/api/settings")
def get_settings():
    return settings.get()


@app.put("/api/settings")
def put_settings(body: dict = Body(...)):
    return settings.put(body)


@app.post("/api/settings/check_terminals")
def check_terminals(body: dict = Body(default={})):
    """Check the terminals given (unsaved rows from the Settings page) or the saved ones."""
    s = settings.get()
    rows = body.get("terminals") or s["terminals"]
    portable = body.get("portable", s.get("portable", True))
    return [{"name": t.get("name"), "path": t.get("path"),
             "problems": terminals_mod.check(t, portable, body.get("expert"))} for t in rows]


@app.get("/api/settings/detect_terminals")
def detect_terminals():
    if platform.system() != "Windows":
        return {"found": [], "note": "MT5 installs can only be detected on Windows."}
    return {"found": terminals_mod.detect()}


@app.get("/api/meta")
def meta():
    return {"models": ini.MODEL_LABELS, "criteria": ini.CRITERIA_LABELS, "timeframes": ini.TIMEFRAMES,
            "demo_expert": demo.DEMO_EXPERT, "demo_inputs": demo.DEMO_INPUTS, "demo_symbols": list(demo.SYMBOLS),
            "tests": stress.TEST_NAMES}


@app.post("/api/setfile/parse")
async def parse_set(file: UploadFile = File(...)):
    return {"inputs": setfile.parse(setfile.decode(await file.read()))}


# --------------------------------------------------------------------------- jobs
@app.get("/api/jobs/{job_id}")
def job(job_id: str):
    j = jobs.JOBS.get(job_id)
    if not j:
        return {"id": job_id, "status": "gone", "message": "This job ended before the app restarted."}
    return j.to_dict()


@app.post("/api/jobs/{job_id}/stop")
def stop_job(job_id: str):
    j = need(jobs.JOBS.get(job_id), "job")
    j.stop_flag.set()
    return {"ok": True}


# --------------------------------------------------------------------------- stage 1: runs
def _light_run(r):
    return {k: v for k, v in r.items() if k != "passes"}


@app.get("/api/runs")
def runs():
    return [{k: r.get(k) for k in ("id", "name", "symbol", "timeframe", "is_from", "is_to", "status", "created",
                                   "summary", "job_id", "expert", "imported")}
            | {"candidates": len(r.get("candidates", []))} for r in store.list_all("runs")]


@app.get("/api/runs/{rid}")
def run(rid: str):
    return _light_run(need(store.load("runs", rid), "run"))


@app.delete("/api/runs/{rid}")
def del_run(rid: str):
    return {"ok": store.delete("runs", rid)}


def preflight(expert: str | None):
    """Stop before starting a job when no real terminal can run it, with the reason in words."""
    s = settings.get()
    if s["demo_mode"]:
        return
    terms = [t for t in s["terminals"] if t.get("enabled")]
    if not terms:
        raise HTTPException(400, "No MT5 terminal is switched on. Open Settings and press 'Detect MT5 installs'.")
    problems = [terminals_mod.check(t, s.get("portable", True), expert) for t in terms]
    if all(problems):
        raise HTTPException(400, "No terminal is ready to test: " + " ".join(p for pr in problems for p in pr))


@app.post("/api/runs")
def new_run(body: dict = Body(...)):
    preflight(body.get("expert"))
    s = settings.get()
    body.setdefault("deposit", s["deposit"])
    body.setdefault("currency", s["currency"])
    body.setdefault("leverage", s["leverage"])
    if not any(i.get("optimize") for i in body.get("inputs", [])):
        raise HTTPException(400, "Tick at least one input to optimise.")
    return optimize.start_run(body)


@app.post("/api/runs/import")
async def import_run(name: str = Form(...), expert: str = Form(""), symbol: str = Form(...),
                     timeframe: str = Form("H1"), is_from: str = Form(...), is_to: str = Form(...),
                     criterion: str = Form("recovery_factor"), deposit: float = Form(100000),
                     xml: UploadFile = File(...), setf: UploadFile | None = File(None)):
    passes = report.parse_optimization_xml(await xml.read())
    if not passes:
        raise HTTPException(400, "No passes found in that file. Export the optimisation results as XML in MT5.")
    inputs = setfile.parse(setfile.decode(await setf.read())) if setf else []
    r = optimize.import_run(name, expert, symbol, timeframe, is_from, is_to, inputs, passes, criterion, deposit)
    return _light_run(r)


@app.post("/api/runs/{rid}/repick")
def repick(rid: str, body: dict = Body(...)):
    return _light_run(optimize.repick(rid, body))


@app.get("/api/runs/{rid}/passes")
def passes(rid: str, sort: str = "result", desc: bool = True, min_trades: int = 0, profitable: bool = False,
           offset: int = 0, limit: int = 200):
    r = need(store.load("runs", rid), "run")
    ps = [p for p in r.get("passes", []) if p.get("trades", 0) >= min_trades and (not profitable or p.get("profit", 0) > 0)]
    ps.sort(key=lambda p: (p.get(sort) if not isinstance(p.get(sort), str) else 0) or p.get("params", {}).get(sort, 0) or 0,
            reverse=desc)
    return {"total": len(r.get("passes", [])), "filtered": len(ps), "rows": ps[offset:offset + limit]}


@app.get("/api/runs/{rid}/passes.csv")
def passes_csv(rid: str):
    r = need(store.load("runs", rid), "run")
    ps = r.get("passes", [])
    cols = ["pass", "result", "profit", "profit_factor", "recovery_factor", "expected_payoff", "sharpe",
            "equity_dd_pct", "trades"]
    pnames = list(ps[0]["params"].keys()) if ps else []
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(cols + pnames)
    for p in ps:
        w.writerow([p.get(c, "") for c in cols] + [p["params"].get(n, "") for n in pnames])
    return Response(buf.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="{r["name"]}_passes.csv"'})


@app.put("/api/runs/{rid}/candidates/{cid}/note")
def cand_note(rid: str, cid: str, body: dict = Body(...)):
    r = need(store.load("runs", rid), "run")
    for c in r["candidates"]:
        if c["cid"] == cid:
            c["note"] = body.get("note", "")
    store.save("runs", r)
    return {"ok": True}


@app.delete("/api/runs/{rid}/candidates/{cid}")
def cand_delete(rid: str, cid: str):
    r = need(store.load("runs", rid), "run")
    r["candidates"] = [c for c in r["candidates"] if c["cid"] != cid]
    store.save("runs", r)
    return {"ok": True}


@app.post("/api/runs/{rid}/diagnose")
def diagnose(rid: str):
    """One plain backtest with the inputs' own values over the in-sample window, to see why nothing trades."""
    r = need(store.load("runs", rid), "run")
    preflight(r.get("expert"))
    spec = {"expert": r["expert"], "symbol": r["symbol"], "timeframe": r["timeframe"], "date_from": r["is_from"],
            "date_to": r["is_to"], "model": r["model"], "optimization": "none", "deposit": r["deposit"],
            "currency": r["currency"], "leverage": r["leverage"], "inputs": r["inputs"],
            "values": {i["name"]: i["value"] for i in r["inputs"]}}

    def work(job):
        out = {}
        jobs.run_tasks(job, [{"label": f"{r['name']} · one test backtest", "spec": spec}], lambda t, x: out.update(x), max_workers=1)
        tr = out.get("trades") or []
        return {"trades": len(tr), "net": round(sum(t["profit"] for t in tr), 2), "error": out.get("error", ""),
                "log": out.get("log_tail", ""), "ini": out.get("ini", ""), "summary": out.get("summary", {})}

    j = jobs.start("diagnose", f"Test backtest · {r['name']}", work)
    return {"job_id": j.id}


@app.get("/api/runs/{rid}/ini")
def run_ini(rid: str):
    """The tester .ini this run uses, to check or to run by hand in MT5."""
    r = need(store.load("runs", rid), "run")
    text = ini.build(expert=r["expert"], symbol=r["symbol"], period=r["timeframe"], date_from=r["is_from"],
                     date_to=r["is_to"], model=r["model"], optimization=r.get("optimization", "genetic"),
                     criterion=r["criterion"], deposit=r["deposit"], currency=r["currency"], leverage=r["leverage"],
                     inputs=r["inputs"], report="ealab_reports\\manual")
    return Response(text, media_type="text/plain")


@app.get("/api/runs/{rid}/set")
def run_set(rid: str):
    """The inputs exactly as the app sends them to MT5, as a .set file to load in MT5 by hand."""
    r = need(store.load("runs", rid), "run")
    return Response(setfile.encode(setfile.build(r["inputs"], optimize=True)), media_type="application/octet-stream",
                    headers={"Content-Disposition": f'attachment; filename="{r["name"]}_as_sent.set"'})


@app.get("/api/runs/{rid}/candidates/{cid}/set")
def cand_set(rid: str, cid: str):
    r = need(store.load("runs", rid), "run")
    c = need(next((c for c in r["candidates"] if c["cid"] == cid), None), "candidate")
    text = setfile.build(r["inputs"], c["params"])
    return Response(setfile.encode(text), media_type="application/octet-stream",
                    headers={"Content-Disposition": f'attachment; filename="{r["name"]}_{cid}.set"'})


# --------------------------------------------------------------------------- stage 2: stress
@app.post("/api/stress")
def new_stress(body: dict = Body(...)):
    if not body.get("cids"):
        raise HTTPException(400, "Tick at least one candidate.")
    if not body.get("tests"):
        raise HTTPException(400, "Pick at least one test.")
    preflight((store.load("runs", body["run_id"]) or {}).get("expert"))
    return stress.start_batch(body["run_id"], body["cids"], body["tests"], body.get("overrides", {}))


@app.get("/api/stress")
def list_stress(run_id: str | None = None):
    out = []
    for b in store.list_all("stress"):
        if run_id and b["run_id"] != run_id:
            continue
        counts = {"PASS": 0, "CAUTION": 0, "FAIL": 0}
        for r in b["results"].values():
            if r.get("overall") in counts:
                counts[r["overall"]] += 1
        out.append({k: b.get(k) for k in ("id", "run_id", "run_name", "cids", "tests", "status", "created", "job_id")}
                   | {"counts": counts})
    return out


@app.get("/api/stress/{bid}")
def get_stress(bid: str):
    return need(store.load("stress", bid), "stress batch")


@app.delete("/api/stress/{bid}")
def del_stress(bid: str):
    return {"ok": store.delete("stress", bid)}


@app.get("/api/runs/{rid}/overview")
def run_overview(rid: str):
    return stress.overview(rid)


# --------------------------------------------------------------------------- stage 3: finetune
@app.post("/api/finetune")
def new_finetune(body: dict = Body(...)):
    preflight((store.load("runs", body["run_id"]) or {}).get("expert"))
    return finetune.start(body["run_id"], body["cid"], body["window_from"], body["window_to"], body["inputs"],
                          int(body.get("top_k", 10)), body.get("history_from"), body.get("history_to"),
                          body.get("criterion", "recovery_factor"), body.get("rules"))


@app.get("/api/finetune")
def list_finetune():
    return [{k: f.get(k) for k in ("id", "run_id", "run_name", "cid", "window_from", "window_to", "status",
                                   "created", "summary", "job_id")} for f in store.list_all("finetune")]


@app.get("/api/finetune/{fid}")
def get_finetune(fid: str):
    return need(store.load("finetune", fid), "finetune")


@app.post("/api/finetune/{fid}/accept")
def accept_finetune(fid: str, body: dict = Body(...)):
    return finetune.accept(fid, body["key"])


@app.delete("/api/finetune/{fid}")
def del_finetune(fid: str):
    return {"ok": store.delete("finetune", fid)}


# --------------------------------------------------------------------------- stage 4: portfolio
def _pf_view(pf: dict) -> dict:
    res = portfolio.compute(pf)
    strategies = [{k: v for k, v in st.items() if k != "trades"} | {"n_trades": len(st.get("trades", []))}
                  for st in pf.get("strategies", [])]
    return {**{k: v for k, v in pf.items() if k != "strategies"}, "strategies": strategies, "result": res}


@app.get("/api/portfolios")
def list_pf():
    return [{"id": p["id"], "name": p["name"], "created": p["created"], "strategies": len(p.get("strategies", [])),
             "included": sum(1 for s in p.get("strategies", []) if s.get("include", True))}
            for p in store.list_all("portfolios")]


@app.post("/api/portfolios")
def new_pf(body: dict = Body(...)):
    pf = {"id": store.new_id("pf"), "name": body.get("name") or "New portfolio", "strategies": [],
          "settings": {**portfolio.DEFAULT_SETTINGS, "deposit": settings.get()["deposit"]}}
    return store.save("portfolios", pf)


@app.get("/api/portfolios/{pid}")
def get_pf(pid: str):
    return _pf_view(need(store.load("portfolios", pid), "portfolio"))


@app.put("/api/portfolios/{pid}")
def put_pf(pid: str, body: dict = Body(...)):
    pf = need(store.load("portfolios", pid), "portfolio")
    if "name" in body:
        pf["name"] = body["name"]
    if "settings" in body:
        pf["settings"] = {**pf.get("settings", {}), **body["settings"]}
    if "include" in body:  # {sid: bool}
        for st in pf["strategies"]:
            if st["sid"] in body["include"]:
                st["include"] = bool(body["include"][st["sid"]])
    store.save("portfolios", pf)
    return _pf_view(pf)


@app.delete("/api/portfolios/{pid}")
def del_pf(pid: str):
    return {"ok": store.delete("portfolios", pid)}


@app.put("/api/portfolios/{pid}/strategies/{sid}")
def put_strategy(pid: str, sid: str, body: dict = Body(...)):
    pf = need(store.load("portfolios", pid), "portfolio")
    for st in pf["strategies"]:
        if st["sid"] == sid:
            for k in ("name", "include", "lot_input", "lot_step", "min_lot", "tested_lots", "expert", "timeframe"):
                if k in body:
                    st[k] = body[k]
    store.save("portfolios", pf)
    return _pf_view(pf)


@app.delete("/api/portfolios/{pid}/strategies/{sid}")
def del_strategy(pid: str, sid: str):
    pf = need(store.load("portfolios", pid), "portfolio")
    pf["strategies"] = [s for s in pf["strategies"] if s["sid"] != sid]
    store.save("portfolios", pf)
    return _pf_view(pf)


@app.post("/api/portfolios/{pid}/import")
async def import_reports(pid: str, files: list[UploadFile] = File(...)):
    pf = need(store.load("portfolios", pid), "portfolio")
    added, problems = 0, []
    for f in files:
        try:
            rep = report.parse_backtest_html(await f.read())
            if not rep["trades"]:
                problems.append(f"{f.filename}: no trades found")
                continue
            sett = rep["settings"]
            name = Path(f.filename).stem
            st = portfolio.strategy_from_trades(name, rep["trades"], symbol=sett.get("symbol", ""),
                                                timeframe=sett.get("timeframe", ""), params=rep["params"],
                                                expert=sett.get("expert", ""))
            pf["strategies"].append(st)
            added += 1
        except Exception as e:
            problems.append(f"{f.filename}: {e}")
    store.save("portfolios", pf)
    return {"added": added, "problems": problems}


@app.post("/api/portfolios/{pid}/add_candidates")
def add_candidates(pid: str, body: dict = Body(...)):
    """Backtest the chosen candidates over the full history and add them as strategies."""
    s = settings.get()
    run = need(store.load("runs", body["run_id"]), "run")
    hf = body.get("history_from") or s["history_start"]
    ht = body.get("history_to") or stress.today()
    cands = {c["cid"]: c for c in run["candidates"]}
    base = {"expert": run["expert"], "symbol": run["symbol"], "timeframe": run["timeframe"],
            "deposit": run["deposit"], "currency": run["currency"], "leverage": run["leverage"],
            "inputs": run["inputs"], "optimization": "none", "model": run["model"], "date_from": hf, "date_to": ht}
    fixed = {i["name"]: i["value"] for i in run["inputs"]}
    tasks = [{"label": f"{cid} · full history", "cid": cid,
              "spec": {**base, "values": {**fixed, **cands[cid]["params"]}}} for cid in body["cids"] if cid in cands]

    def work(job):
        got = {}
        jobs.run_tasks(job, tasks, lambda t, r: got.__setitem__(t["cid"], r))
        pf = store.load("portfolios", pid)
        for cid, r in got.items():
            if r.get("error") or not r.get("trades"):
                continue
            name = f"{run['name']}_{cid}"
            st = portfolio.strategy_from_trades(name, r["trades"], symbol=run["symbol"], timeframe=run["timeframe"],
                                                source="candidate", params={**fixed, **cands[cid]["params"]},
                                                inputs=run["inputs"], expert=run["expert"], run_id=run["id"], cid=cid)
            pf["strategies"].append(st)
        store.save("portfolios", pf)
        return {"portfolio_id": pid}

    j = jobs.start("portfolio", f"Add {len(tasks)} candidates to portfolio", work)
    return {"job_id": j.id}


@app.post("/api/portfolios/{pid}/smoothest")
def smoothest(pid: str, body: dict = Body(...)):
    pf = need(store.load("portfolios", pid), "portfolio")
    chosen = set(portfolio.find_smoothest(pf, int(body.get("n", 10))))
    for st in pf["strategies"]:
        st["include"] = st["sid"] in chosen
    store.save("portfolios", pf)
    return _pf_view(pf)


@app.get("/api/portfolios/{pid}/export.zip")
def export_pf(pid: str):
    pf = need(store.load("portfolios", pid), "portfolio")
    data = portfolio.export_zip(pf)
    safe = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in pf["name"])
    return Response(data, media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="{safe}_setfiles.zip"'})


@app.get("/api/portfolios/{pid}/trades.csv")
def pf_trades(pid: str):
    pf = need(store.load("portfolios", pid), "portfolio")
    s = {**portfolio.DEFAULT_SETTINGS, **pf.get("settings", {})}
    strats = [st for st in pf["strategies"] if st.get("include", True) and st.get("trades")]
    lots, _, _ = portfolio.size(strats, s)
    tr = portfolio.combine(strats, lots, s)
    buf = io.StringIO()
    w = csv.writer(buf)
    cols = ["strategy", "symbol", "dir", "lots", "time_in", "price_in", "time_out", "price_out", "profit"]
    w.writerow(cols)
    for t in tr:
        w.writerow([t.get(c, "") for c in cols])
    return Response(buf.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="portfolio_trades.csv"'})


# --------------------------------------------------------------------------- stage 5: live
@app.post("/api/live/parse_report")
async def live_parse(file: UploadFile = File(...)):
    rep = report.parse_account_history_html(await file.read())
    if not rep["trades"]:
        raise HTTPException(400, "No closed positions found. In MT5: History tab > right-click > Report > HTML.")
    return rep


@app.post("/api/live")
def new_live(body: dict = Body(...)):
    return live.start(body)


@app.get("/api/live")
def list_live():
    return [{k: x.get(k) for k in ("id", "portfolio_name", "source", "date_from", "date_to", "status", "created",
                                   "totals", "job_id")} for x in store.list_all("live")]


@app.get("/api/live/{lid}")
def get_live(lid: str):
    return need(store.load("live", lid), "live check")


@app.delete("/api/live/{lid}")
def del_live(lid: str):
    return {"ok": store.delete("live", lid)}


# --------------------------------------------------------------------------- strategy detail (curves)
@app.post("/api/metrics")
def metrics_for(body: dict = Body(...)):
    return M.full(body["trades"], body.get("deposit", 100000))


# --------------------------------------------------------------------------- frontend
app.mount("/static", StaticFiles(directory=FRONTEND), name="static")


@app.get("/")
def index():
    return FileResponse(FRONTEND / "index.html")


@app.exception_handler(Exception)
async def on_error(request, exc):
    return JSONResponse({"detail": f"{type(exc).__name__}: {exc}"}, status_code=500)
