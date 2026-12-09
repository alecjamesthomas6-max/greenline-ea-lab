"""Stage 5: does live trade like the backtest?

Reads the account's closed positions read-only (MetaTrader5 Python package on
Windows, or an account history report saved from MT5), takes the backtest
trades of the same strategies over the same period, matches trades one to one
and measures the differences in price, time and money.
"""
from __future__ import annotations

import statistics
from datetime import datetime, timedelta

from .. import jobs, settings, store
from ..mt5 import demo
from . import metrics
from .stress import money_per_point_per_lot


def fetch_mt5(terminal_path: str, date_from: str, date_to: str) -> dict:
    """Closed positions from a running terminal, read-only."""
    try:
        import MetaTrader5 as mt5  # Windows only
    except ImportError as e:
        raise RuntimeError("The MetaTrader5 Python package is not installed (it runs on Windows only). "
                           "Run: pip install MetaTrader5, or upload an account history report instead.") from e
    kw = {"path": terminal_path} if terminal_path else {}
    if not mt5.initialize(**kw):
        raise RuntimeError(f"Could not connect to MT5: {mt5.last_error()}")
    try:
        info = mt5.account_info()
        f = datetime.strptime(date_from.replace("-", "."), "%Y.%m.%d")
        t = datetime.strptime(date_to.replace("-", "."), "%Y.%m.%d") + timedelta(days=1)
        deals = mt5.history_deals_get(f, t) or []
        pos: dict[int, dict] = {}
        for d in deals:
            if d.type not in (0, 1):  # buy / sell only
                continue
            p = pos.setdefault(d.position_id, {"position": d.position_id, "magic": d.magic, "symbol": d.symbol,
                                               "profit": 0.0, "lots": 0.0, "comment": d.comment})
            p["profit"] += d.profit + d.commission + d.swap + getattr(d, "fee", 0.0)
            when = datetime.fromtimestamp(d.time).isoformat(timespec="seconds")
            if d.entry == 0:  # in
                p.update(time_in=when, price_in=d.price, dir="buy" if d.type == 0 else "sell", lots=d.volume,
                         magic=d.magic or p["magic"])
            elif d.entry in (1, 3):  # out / out by
                p.update(time_out=when, price_out=d.price)
        trades = [{**p, "profit": round(p["profit"], 2)} for p in pos.values() if "time_in" in p and "time_out" in p]
        trades.sort(key=lambda x: x["time_out"])
        account = {"login": info.login, "server": info.server, "company": info.company,
                   "currency": info.currency, "balance": info.balance} if info else {}
        return {"account": account, "trades": trades}
    finally:
        mt5.shutdown()


def match(live: list[dict], bt: list[dict], tol_min: float = 10) -> dict:
    point, _ = money_per_point_per_lot(bt or live)
    bt_sorted = sorted(bt, key=lambda t: t["time_in"])
    used = set()
    pairs, only_live = [], []
    bt_times = [datetime.fromisoformat(t["time_in"]) for t in bt_sorted]
    for lv in sorted(live, key=lambda t: t["time_in"]):
        lt = datetime.fromisoformat(lv["time_in"])
        best, best_d = None, None
        for i, b in enumerate(bt_sorted):
            if i in used or b["symbol"].split(".")[0] != lv["symbol"].split(".")[0] or b["dir"] != lv["dir"]:
                continue
            d = abs((bt_times[i] - lt).total_seconds())
            if d <= tol_min * 60 and (best_d is None or d < best_d):
                best, best_d = i, d
        if best is None:
            only_live.append(lv)
        else:
            used.add(best)
            pairs.append((lv, bt_sorted[best]))
    only_bt = [b for i, b in enumerate(bt_sorted) if i not in used]
    rows = []
    for lv, b in pairs:
        sign = 1 if lv["dir"] == "buy" else -1
        e_pts = round(sign * (lv["price_in"] - b["price_in"]) / point, 1)
        x_pts = round(sign * (b["price_out"] - lv["price_out"]) / point, 1)
        scale = lv["lots"] / b["lots"] if b["lots"] else 1
        bt_at_live = round(b["profit"] * scale, 2)
        rows.append({
            "time_in": lv["time_in"], "symbol": lv["symbol"], "dir": lv["dir"],
            "lots_live": lv["lots"], "lots_bt": b["lots"],
            "in_live": lv["price_in"], "in_bt": b["price_in"], "entry_pts": e_pts,
            "entry_sec": int((datetime.fromisoformat(lv["time_in"]) - datetime.fromisoformat(b["time_in"])).total_seconds()),
            "out_live": lv["price_out"], "out_bt": b["price_out"], "exit_pts": x_pts,
            "exit_sec": int((datetime.fromisoformat(lv["time_out"]) - datetime.fromisoformat(b["time_out"])).total_seconds()),
            "profit_live": lv["profit"], "profit_bt": bt_at_live, "cost": round(bt_at_live - lv["profit"], 2),
            "same_exit": abs(x_pts) < 1 and abs((datetime.fromisoformat(lv["time_out"]) - datetime.fromisoformat(b["time_out"])).total_seconds()) < 60,
        })

    def st(vals):
        if not vals:
            return {"avg": 0, "median": 0, "worst": 0}
        return {"avg": round(statistics.mean(vals), 1), "median": round(statistics.median(vals), 1), "worst": round(max(vals), 1)}

    return {
        "matched": len(rows), "live": len(live), "backtest": len(bt), "only_live": len(only_live), "only_bt": len(only_bt),
        "same_exit": sum(1 for r in rows if r["same_exit"]),
        "entry": st([r["entry_pts"] for r in rows]), "exit": st([r["exit_pts"] for r in rows]),
        "cost": round(sum(r["cost"] for r in rows), 2),
        "net_live": round(sum(t["profit"] for t in live), 2),
        "rows": rows, "only_live_rows": only_live[:200], "only_bt_rows": only_bt[:200], "point": point,
    }


def start(cfg: dict) -> dict:
    """cfg: source (mt5|report|demo), portfolio_id, mapping {sid: magic or ''}, date_from, date_to,
    start_balance, tolerance_min, live_trades (for report)."""
    s = settings.get()
    pf = store.load("portfolios", cfg["portfolio_id"])
    rec = {"id": store.new_id("live"), "status": "running", **{k: v for k, v in cfg.items() if k != "live_trades"},
           "portfolio_name": pf["name"]}
    store.save("live", rec)

    def work(job: jobs.Job):
        df, dt_ = cfg["date_from"], cfg["date_to"]
        job.total = 2
        if cfg["source"] == "mt5":
            job.say("Reading the account history from MT5 (read-only)")
            acct = fetch_mt5(cfg.get("terminal_path") or s.get("live_terminal_path", ""), df, dt_)
        elif cfg["source"] == "report":
            acct = {"account": cfg.get("account", {}), "trades": metrics.in_window(cfg.get("live_trades", []), df, dt_)}
        else:
            job.say("Demo: making a live history from the backtests, with slippage")
            fake = []
            for st in pf["strategies"]:
                if st.get("include", True):
                    magic = cfg.get("mapping", {}).get(st["sid"]) or st["sid"]
                    for t in demo.live_history(metrics.in_window(st["trades"], df, dt_), seed=st["sid"]):
                        fake.append({**t, "magic": magic})
            acct = {"account": {"login": "demo", "server": "Demo-Server", "company": "Demo broker"}, "trades": fake}
        job.done = 1
        job.say(f"{len(acct['trades'])} closed live positions. Matching against the backtests")
        live_all = acct["trades"]
        mapping = cfg.get("mapping", {})
        per, all_live, all_bt = [], [], []
        for st in pf["strategies"]:
            if not st.get("include", True):
                continue
            key = str(mapping.get(st["sid"], "")).strip()
            if cfg["source"] == "demo":
                key = key or st["sid"]
            if key:
                lv = [t for t in live_all if str(t.get("magic", "")) == key or t.get("comment", "") == key]
            else:
                lv = [t for t in live_all if t["symbol"].split(".")[0] == st["symbol"].split(".")[0]]
            bt = metrics.in_window(st["trades"], df, dt_)
            res = match(lv, bt, float(cfg.get("tolerance_min", 10)))
            ratio = (statistics.median([t["lots"] for t in lv]) / (st["tested_lots"] or 0.01)) if lv else 0
            res["net_bt_at_live_lots"] = round(sum(t["profit"] for t in bt) * ratio, 2)
            per.append({"sid": st["sid"], "name": st["name"], "symbol": st["symbol"], "key": key, **res})
            all_live += lv
            all_bt += [{**t, "profit": round(t["profit"] * ratio, 2)} for t in bt]
        bal = float(cfg.get("start_balance", 10000))
        ml = metrics.full(all_live, bal, df.replace(".", "-"), dt_.replace(".", "-"))
        mb = metrics.full(all_bt, bal, df.replace(".", "-"), dt_.replace(".", "-"))
        tot = {k: sum(p[k] for p in per) for k in ("matched", "live", "backtest", "only_live", "only_bt", "same_exit", "cost")}
        rows = [r for p in per for r in p["rows"]]
        ent = [r["entry_pts"] for r in rows]
        ext = [r["exit_pts"] for r in rows]
        tot["entry"] = {"avg": round(statistics.mean(ent), 1) if ent else 0, "median": round(statistics.median(ent), 1) if ent else 0,
                        "worst": round(max(ent), 1) if ent else 0}
        tot["exit"] = {"avg": round(statistics.mean(ext), 1) if ext else 0, "median": round(statistics.median(ext), 1) if ext else 0,
                       "worst": round(max(ext), 1) if ext else 0}
        out = store.load("live", rec["id"])
        out.update(status="done", account=acct.get("account", {}), totals=tot,
                   live_metrics={k: ml.get(k) for k in ("profit", "max_dd", "profit_factor", "win_rate", "trades", "curve")},
                   bt_metrics={k: mb.get(k) for k in ("profit", "max_dd", "profit_factor", "win_rate", "trades", "curve")},
                   per_strategy=[{**p, "rows": p["rows"][:500]} for p in per])
        store.save("live", out)
        job.done = 2
        job.say(f"{tot['matched']} of {tot['live']} live trades matched")
        return {"live_id": rec["id"]}

    job = jobs.start("live", f"Live check · {pf['name']}", work)
    store.update("live", rec["id"], job_id=job.id)
    return {"live_id": rec["id"], "job_id": job.id}
