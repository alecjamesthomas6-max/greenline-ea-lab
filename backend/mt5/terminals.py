"""Find MT5 installs on this PC and check that a terminal is ready to run tests."""
from __future__ import annotations

import os
from pathlib import Path

from .setfile import decode


def is_portable(term: dict, default: bool = True) -> bool:
    return bool(term.get("portable", default))


def data_dir(term: dict, portable_default: bool = True) -> Path:
    """Folder holding MQL5\\, logs\\ and the tester reports for this terminal."""
    if term.get("data_dir"):
        return Path(term["data_dir"])
    return Path(term["path"]).parent


def expert_file(term: dict, expert: str, portable_default: bool = True) -> Path | None:
    """The EA file the tester will load, or None if it is not there."""
    base = data_dir(term, portable_default) / "MQL5" / "Experts"
    rel = expert.replace("/", "\\").strip("\\")
    for cand in (rel, rel + ".ex5"):
        p = base / Path(*cand.split("\\"))
        if p.exists():
            return p
    return None


def check(term: dict, portable_default: bool = True, expert: str | None = None) -> list[str]:
    """Problems that stop this terminal from running a test, in plain words. Empty = ready."""
    problems = []
    exe = Path(term.get("path", ""))
    name = term.get("name", "terminal")
    if not term.get("path"):
        problems.append(f"{name}: no terminal64.exe path is set. Open Settings and press 'Detect MT5 installs'.")
        return problems
    if not exe.exists():
        problems.append(f"{name}: terminal64.exe was not found at '{exe}'. Open Settings, press 'Detect MT5 "
                        "installs' or type the full path to terminal64.exe of an installed MT5.")
        return problems
    if exe.is_dir():
        problems.append(f"{name}: '{exe}' is a folder; the path must end in terminal64.exe.")
        return problems
    dd = data_dir(term, portable_default)
    if not (dd / "MQL5").exists():
        if is_portable(term, portable_default):
            problems.append(f"{name}: no MQL5 folder in '{dd}'. Start this terminal once as "
                            f"\"{exe}\" /portable and log in, or untick 'portable' for it in Settings "
                            "(then set its data folder; 'Detect MT5 installs' finds it).")
        else:
            problems.append(f"{name}: the data folder '{dd}' has no MQL5 folder. In MT5: File > Open Data "
                            "Folder shows the right one; paste that path as the data folder in Settings.")
    if expert and (dd / "MQL5").exists() and expert_file(term, expert, portable_default) is None:
        problems.append(f"{name}: the Expert '{expert}' was not found in '{dd / 'MQL5' / 'Experts'}'. "
                        "Copy the .ex5 there (or fix the Expert path: it is relative to MQL5\\Experts).")
    return problems


def detect() -> list[dict]:
    """MT5 installs on this PC, with their data folders when MT5 has recorded them."""
    found: dict[str, dict] = {}
    appdata = os.environ.get("APPDATA")
    # every non-portable install keeps its data in %APPDATA%\MetaQuotes\Terminal\<id>, with origin.txt
    # naming the install folder
    if appdata:
        root = Path(appdata) / "MetaQuotes" / "Terminal"
        if root.exists():
            for d in root.iterdir():
                origin = d / "origin.txt"
                if not origin.exists():
                    continue
                try:
                    inst = Path(decode(origin.read_bytes()).strip().splitlines()[0].strip())
                except Exception:
                    continue
                exe = inst / "terminal64.exe"
                if exe.exists():
                    found[str(exe).lower()] = {"name": inst.name, "path": str(exe), "data_dir": str(d),
                                               "portable": False, "source": "installed (data in AppData)"}
    # common install folders
    roots = [os.environ.get("ProgramFiles", r"C:\Program Files"), os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
             r"C:\MT5", r"C:\MetaTrader", r"D:\MT5", str(Path.home() / "Desktop")]
    for r in roots:
        rp = Path(r)
        if not rp.exists():
            continue
        try:
            subs = [rp] + [p for p in rp.iterdir() if p.is_dir()]
        except OSError:
            continue
        for sub in subs:
            exe = sub / "terminal64.exe"
            if not exe.exists() or str(exe).lower() in found:
                continue
            portable = (sub / "MQL5").exists() and (sub / "config").exists()
            found[str(exe).lower()] = {"name": sub.name, "path": str(exe), "data_dir": "" if portable else "",
                                       "portable": portable,
                                       "source": "portable install" if portable else
                                       "installed, data folder not found yet (start it once and log in)"}
    out = list(found.values())
    for t in out:
        t["problems"] = check(t, t["portable"])
    return out
