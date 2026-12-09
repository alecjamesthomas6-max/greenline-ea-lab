"""App settings, saved to data/settings.json."""
from __future__ import annotations

import copy
import json
import platform

from . import store

DEFAULT_RULES = {
    # A - out-of-sample / full history
    "A_enabled": True,
    "A_fail_min_pf": 1.0,          # full-history PF below this = FAIL
    "A_caution_min_pf": 1.15,      # below this = CAUTION
    "A_caution_min_r2": 0.90,      # curve R^2 below this = CAUTION
    "A_caution_year_loss_pct": 5,  # an out-of-sample year losing more than X % of net = CAUTION
    "A_caution_trade_drop_pct": 50,  # OOS trades/year below X % of in-sample = CAUTION
    "A_fail_shape": "E",           # shape grade at or below this = FAIL
    "A_caution_shape": "D",
    # B - real ticks vs 1-minute OHLC
    "B_enabled": True,
    "B_window_months": 12,
    "B_pass_ratio": 0.90,          # PF ticks / PF OHLC
    "B_caution_ratio": 0.75,
    # C - parameter perturbation
    "C_enabled": True,
    "C_variants": 8,
    "C_jitter_pct": 10,
    "C_pass_profitable_pct": 70,
    "C_caution_profitable_pct": 50,
    "C_min_median_pf_ratio": 0.8,
    # D - other symbols
    "D_enabled": False,
    "D_symbols": "EURUSD,GBPUSD,USDJPY",
    "D_pass_profitable_pct": 50,
    "D_caution_profitable_pct": 25,
    "D_can_fail": False,
    # E - higher costs
    "E_enabled": True,
    "E_extra_points": 10,          # extra spread/slippage in points per round trip
    "E_pass_min_pf": 1.10,
    "E_caution_min_pf": 1.00,
    # duplicates
    "dup_corr": 0.70,
}

DEFAULTS = {
    "demo_mode": platform.system() != "Windows",
    "terminals": [],
    "portable": True,
    "ini_encoding": "utf-16",
    "test_timeout_min": 120,
    "history_start": "2015.01.01",
    "deposit": 100000,
    "currency": "USD",
    "leverage": 500,
    "live_terminal_path": "",
    "rain": True,
    "demo_speed": 1.0,
    "rules": DEFAULT_RULES,
}


def get() -> dict:
    path = store.DATA_DIR / "settings.json"
    s = copy.deepcopy(DEFAULTS)
    if not path.exists() and platform.system() == "Windows":
        # first start on Windows: use the MT5 installs found on this PC instead of placeholder paths
        try:
            from .mt5.terminals import detect
            found = [{k: t[k] for k in ("name", "path", "data_dir", "portable")} | {"enabled": not t["problems"]}
                     for t in detect()]
            if found:
                s["terminals"] = found
        except Exception:
            pass
    if path.exists():
        try:
            saved = json.loads(path.read_text(encoding="utf-8"))
            rules = {**DEFAULT_RULES, **saved.get("rules", {})}
            s.update(saved)
            s["rules"] = rules
        except Exception:
            pass
    return s


def put(new: dict) -> dict:
    s = get()
    s.update({k: v for k, v in new.items() if k in DEFAULTS})
    if "rules" in new:
        s["rules"] = {**DEFAULT_RULES, **new["rules"]}
    store.DATA_DIR.mkdir(parents=True, exist_ok=True)
    (store.DATA_DIR / "settings.json").write_text(json.dumps(s, indent=2), encoding="utf-8")
    return s
