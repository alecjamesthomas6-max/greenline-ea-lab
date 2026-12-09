"""Background jobs and the pool of MT5 test terminals that works through them."""
from __future__ import annotations

import queue
import subprocess
import threading
import time
import traceback
import uuid
from pathlib import Path
from typing import Any, Callable

from . import settings as settings_mod
from .mt5 import demo, ini, report
from .mt5 import terminals as term_mod

JOBS: dict[str, "Job"] = {}


class Stopped(Exception):
    pass


class Job:
    def __init__(self, kind: str, title: str):
        self.id = f"job_{uuid.uuid4().hex[:8]}"
        self.kind, self.title = kind, title
        self.status = "running"
        self.total, self.done = 0, 0
        self.message = ""
        self.workers: list[dict] = []
        self.queue_labels: list[str] = []
        self.log: list[str] = []
        self.result: Any = None
        self.error = ""
        self.started = time.time()
        self.finished = None
        self.stop_flag = threading.Event()
        self.lock = threading.Lock()
        JOBS[self.id] = self

    def say(self, msg: str):
        self.message = msg
        self.log.append(time.strftime("%H:%M:%S ") + msg)
        self.log = self.log[-200:]

    def to_dict(self) -> dict:
        return {
            "id": self.id, "kind": self.kind, "title": self.title, "status": self.status,
            "total": self.total, "done": self.done, "message": self.message,
            "workers": self.workers, "queue": self.queue_labels[:12], "queue_len": len(self.queue_labels),
            "log": self.log[-30:], "error": self.error, "result": self.result,
            "elapsed": round((self.finished or time.time()) - self.started, 1),
        }


def start(kind: str, title: str, fn: Callable[[Job], Any]) -> Job:
    job = Job(kind, title)

    def wrap():
        try:
            job.result = fn(job)
            job.status = "stopped" if job.stop_flag.is_set() else "done"
            job.say("Stopped." if job.stop_flag.is_set() else "Finished.")
        except Stopped:
            job.status = "stopped"
            job.say("Stopped.")
        except Exception as e:  # report to the UI
            job.status = "error"
            job.error = f"{type(e).__name__}: {e}"
            job.say("Error: " + job.error)
            traceback.print_exc()
        finally:
            job.finished = time.time()
            for w in job.workers:
                if w["state"] == "busy":
                    w["state"] = "idle"

    threading.Thread(target=wrap, daemon=True).start()
    return job


# --------------------------------------------------------------------------- terminals
def terminals() -> list[dict]:
    s = settings_mod.get()
    if s["demo_mode"]:
        n = max(1, min(8, len([t for t in s["terminals"] if t.get("enabled")]) or 4))
        return [{"name": f"Terminal {i + 1}", "path": "demo"} for i in range(max(n, 4))]
    return [t for t in s["terminals"] if t.get("enabled")]


def _data_dir(term: dict) -> Path:
    return term_mod.data_dir(term)


def run_real(spec: dict, term: dict, tick: Callable[[float], None], stop: threading.Event) -> dict:
    """Run one tester job on a real MT5 terminal and parse the report."""
    s = settings_mod.get()
    tid = uuid.uuid4().hex[:10]
    data_dir = _data_dir(term)
    (data_dir / "ealab").mkdir(parents=True, exist_ok=True)
    (data_dir / "ealab_reports").mkdir(parents=True, exist_ok=True)
    rep_rel = f"ealab_reports\\{tid}"
    optimization = spec.get("optimization", "none")
    text = ini.build(
        expert=spec["expert"], symbol=spec["symbol"], period=spec.get("timeframe", "H1"),
        date_from=spec["date_from"], date_to=spec["date_to"], model=spec.get("model", "ohlc_m1"),
        optimization=optimization, criterion=spec.get("criterion", "recovery_factor"),
        deposit=spec.get("deposit", s["deposit"]), currency=spec.get("currency", s["currency"]),
        leverage=spec.get("leverage", s["leverage"]), inputs=spec.get("inputs"), values=spec.get("values"),
        report=rep_rel, execution_delay_ms=spec.get("execution_delay_ms", 0),
        agents=spec.get("agents", "local"),
    )
    ini_path = data_dir / "ealab" / f"{tid}.ini"
    ini_path.write_bytes(ini.encode(text, s.get("ini_encoding", "utf-16")))
    cmd = [term["path"], f"/config:{ini_path}"]
    if term_mod.is_portable(term, s.get("portable", True)):
        cmd.append("/portable")
    try:
        proc = subprocess.Popen(cmd)
    except OSError as e:
        raise RuntimeError(f"{term['name']}: could not start '{term['path']}' ({e.strerror or e}). "
                           "Check the terminal64.exe path in Settings.") from e
    t0 = time.time()
    timeout = s.get("test_timeout_min", 120) * 60
    while proc.poll() is None:
        if stop.is_set():
            proc.kill()
            raise Stopped()
        if time.time() - t0 > timeout:
            proc.kill()
            raise TimeoutError(f"{term['name']}: test took longer than {timeout // 60} min")
        tick(-1)  # unknown progress
        time.sleep(1)
    base = data_dir / "ealab_reports" / tid
    for ext in ([".xml"] if optimization != "none" else [".htm", ".html"]):
        p = base.with_suffix(ext)
        if p.exists():
            raw = p.read_bytes()
            if optimization != "none":
                return {"passes": report.parse_optimization_xml(raw)}
            return report.parse_backtest_html(raw)
    raise RuntimeError(f"{term['name']}: MT5 closed without writing a report ({base}.*). Usual causes: the terminal "
                       "was already open (close its window first), the symbol name differs at this broker (e.g. "
                       "XAUUSD vs XAUUSD.r), no history for those dates, or the EA failed to load. "
                       f"Details are in the tester journal: {data_dir / 'Tester' / 'logs'}")


def run_demo(spec: dict, term: dict, tick: Callable[[float], None], stop: threading.Event) -> dict:
    s = settings_mod.get()
    speed = max(0.05, float(s.get("demo_speed", 1.0)))
    if spec.get("optimization", "none") != "none":
        passes = demo.optimize(spec, progress=lambda d, n: tick(d / max(n, 1)))
        return {"passes": passes}
    res = demo.backtest(spec)
    dur = (0.5 + min(len(res["trades"]), 3000) / 2500) / speed
    steps = 12
    for i in range(steps):
        if stop.is_set():
            raise Stopped()
        tick((i + 1) / steps)
        time.sleep(dur / steps)
    return res


def run_one(spec: dict, term: dict, tick, stop) -> dict:
    if term.get("path") == "demo":
        return run_demo(spec, term, tick, stop)
    return run_real(spec, term, tick, stop)


def run_tasks(job: Job, tasks: list[dict], on_result: Callable[[dict, dict], None],
              max_workers: int | None = None) -> None:
    """Spread tasks over the terminals. Each task: {label, spec, ...}. on_result(task, result)."""
    terms = terminals()
    if not terms:
        raise RuntimeError("No MT5 terminals are set up. Open Settings and press 'Detect MT5 installs'.")
    if terms[0].get("path") != "demo":
        s = settings_mod.get()
        expert = next((t["spec"].get("expert") for t in tasks if t["spec"].get("expert")), None)
        ready, problems = [], []
        for t in terms:
            pr = term_mod.check(t, s.get("portable", True), expert)
            (problems.extend(pr) if pr else ready.append(t))
        if not ready:
            raise RuntimeError("No terminal is ready to test. " + " ".join(problems))
        for pr in problems:
            job.say("Skipped: " + pr)
        terms = ready
    if max_workers:
        terms = terms[:max_workers]
    q: queue.Queue = queue.Queue()
    for t in tasks:
        q.put(t)
    with job.lock:
        job.total += len(tasks)
        job.queue_labels = [t["label"] for t in tasks]
        job.workers = [{"name": t["name"], "task": "", "progress": 0, "state": "idle", "spark": []} for t in terms]
    errors: list[str] = []

    def worker(i: int, term: dict):
        w = job.workers[i]
        while not job.stop_flag.is_set():
            try:
                task = q.get_nowait()
            except queue.Empty:
                break
            with job.lock:
                if task["label"] in job.queue_labels:
                    job.queue_labels.remove(task["label"])
            w.update(task=task["label"], progress=0, state="busy", spark=[])

            def tick(p, w=w):
                w["progress"] = p

            try:
                res = run_one(task["spec"], term, tick, job.stop_flag)
                if res.get("trades"):
                    from .engine.metrics import full
                    curve = full(res["trades"], task["spec"].get("deposit", 100000), curve_points=40)["curve"]
                    w["spark"] = [c[1] for c in curve]
                with job.lock:
                    on_result(task, res)
            except Stopped:
                break
            except Exception as e:
                errors.append(f"{task['label']}: {e}")
                job.say(f"{task['label']} failed: {e}")
                with job.lock:
                    on_result(task, {"error": str(e), "trades": []})
            finally:
                with job.lock:
                    job.done += 1
                w.update(progress=1, state="idle")
        w["state"] = "idle"
        w["task"] = ""

    threads = [threading.Thread(target=worker, args=(i, t), daemon=True) for i, t in enumerate(terms)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    if job.stop_flag.is_set():
        raise Stopped()
    if errors and len(errors) == len(tasks):
        raise RuntimeError(errors[0])
