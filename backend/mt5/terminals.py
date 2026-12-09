"""Find MT5 installs on this PC and check that a terminal is ready to run tests."""
from __future__ import annotations

import os
from pathlib import Path

from .setfile import decode


def is_portable(term: dict, default: bool = True) -> bool:
    return bool(term.get("portable", default))


def appdata_dir_for(install_dir: Path) -> Path | None:
    """The %APPDATA%\\MetaQuotes\\Terminal\\<id> folder of a normal (non-portable) install."""
    appdata = os.environ.get("APPDATA")
    if not appdata:
        return None
    root = Path(appdata) / "MetaQuotes" / "Terminal"
    if not root.exists():
        return None
    want = str(install_dir).rstrip("\\/").lower()
    for d in root.iterdir():
        origin = d / "origin.txt"
        if origin.exists():
            try:
                inst = decode(origin.read_bytes()).strip().splitlines()[0].strip().rstrip("\\/").lower()
            except Exception:
                continue
            if inst == want:
                return d
    return None


def data_dir(term: dict, portable_default: bool = True) -> Path:
    """Folder holding MQL5\\, logs\\ and the tester reports for this terminal."""
    if term.get("data_dir"):
        return Path(term["data_dir"])
    install = Path(term["path"]).parent
    if not is_portable(term, portable_default):
        found = appdata_dir_for(install)
        if found:
            return found
    return install


def expert_file(term: dict, expert: str, portable_default: bool = True) -> Path | None:
    """The EA file the tester will load, or None if it is not there."""
    rel = resolve_expert(term, expert, portable_default)
    if rel is None:
        return None
    return data_dir(term, portable_default) / "MQL5" / "Experts" / Path(*rel.split("\\"))


def resolve_expert(term: dict, expert: str, portable_default: bool = True) -> str | None:
    """Expert path as the tester wants it (relative to MQL5\\Experts). Accepts just the file name too:
    'XAU_SW_40' or 'XAU_SW_40.ex5' is found in any sub-folder."""
    base = data_dir(term, portable_default) / "MQL5" / "Experts"
    rel = expert.replace("/", "\\").strip().strip('"').strip("\\")
    low = rel.lower()
    if "mql5\\experts\\" in low:  # a full path was pasted
        rel = rel[low.index("mql5\\experts\\") + len("mql5\\experts\\"):]
    for cand in (rel, rel + ".ex5"):
        if (base / Path(*cand.split("\\"))).is_file():
            return cand
    name = Path(rel.split("\\")[-1]).stem.lower()
    if base.exists():
        for p in base.rglob("*.ex5"):
            if p.stem.lower() == name:
                return str(p.relative_to(base)).replace("/", "\\")
    return None


def running_paths() -> set[str]:
    """Full paths of the MT5 terminals that are open right now (Windows)."""
    import subprocess
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-Command",
                              "Get-Process terminal64 -ErrorAction SilentlyContinue | ForEach-Object { $_.Path }"],
                             capture_output=True, text=True, timeout=15).stdout
        return {line.strip().lower() for line in out.splitlines() if line.strip()}
    except Exception:
        return set()


def log_tail(term: dict, since: float, portable_default: bool = True, lines: int = 12) -> str:
    """Last lines of the terminal and tester logs written since a test started."""
    dd = data_dir(term, portable_default)
    out = []
    folders = [dd / "Tester" / "logs", dd / "logs"]
    tester = dd / "Tester"
    if tester.exists():  # the test agents write the EA's own messages here
        folders = sorted(tester.glob("Agent-*/logs"), key=lambda p: p.stat().st_mtime, reverse=True)[:1] + folders
    for folder in folders:
        if not folder.exists():
            continue
        logs = sorted(folder.glob("*.log"), key=lambda p: p.stat().st_mtime, reverse=True)[:1]
        for lf in logs:
            if lf.stat().st_mtime < since - 5:
                continue
            try:
                text = decode(lf.read_bytes())
            except Exception:
                continue
            tail = [ln.strip() for ln in text.splitlines() if ln.strip()][-lines:]
            out.append(f"--- {lf} ---\n" + "\n".join(tail))
    return "\n".join(out)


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
