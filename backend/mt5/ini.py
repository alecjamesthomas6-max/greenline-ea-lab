"""Build MT5 strategy tester configuration (.ini) files.

The terminal is started as:  terminal64.exe /config:"<file>.ini" [/portable]
and with ShutdownTerminal=1 it closes itself when the test is done, leaving the
report at the path given by Report= (relative to the terminal's data folder).
An optimisation writes <Report>.xml, a single test writes <Report>.htm.
"""
from __future__ import annotations

from . import setfile

MODELS = {
    "every_tick": 0,
    "ohlc_m1": 1,
    "open_prices": 2,
    "math": 3,
    "real_ticks": 4,
}
MODEL_LABELS = {
    "every_tick": "Every tick",
    "ohlc_m1": "1-minute OHLC",
    "open_prices": "Open prices only",
    "math": "Math calculations",
    "real_ticks": "Every tick based on real ticks",
}
OPTIMIZATION = {"none": 0, "complete": 1, "genetic": 2}
CRITERIA = {
    "balance": 0,
    "profit_factor": 1,
    "expected_payoff": 2,
    "drawdown_min": 3,
    "recovery_factor": 4,
    "sharpe": 5,
    "custom": 6,
    "complex": 7,
}
CRITERIA_LABELS = {
    "balance": "Balance max",
    "profit_factor": "Profit factor max",
    "expected_payoff": "Expected payoff max",
    "drawdown_min": "Drawdown min",
    "recovery_factor": "Recovery factor max",
    "sharpe": "Sharpe ratio max",
    "custom": "Custom max (OnTester)",
    "complex": "Complex criterion max",
}
TIMEFRAMES = ["M1", "M2", "M3", "M5", "M10", "M15", "M20", "M30", "H1", "H2", "H3", "H4", "H6", "H8", "H12", "D1", "W1", "MN1"]


def build(*, expert: str, symbol: str, period: str, date_from: str, date_to: str,
          model: str = "ohlc_m1", optimization: str = "none", criterion: str = "recovery_factor",
          deposit: float = 100000, currency: str = "USD", leverage: int = 500,
          inputs: list[dict] | None = None, values: dict | None = None,
          report: str = "ealab_reports\\report", execution_delay_ms: int = 0,
          login: str = "", server: str = "", agents: str = "local") -> str:
    """Return the ini text. Dates are YYYY.MM.DD."""
    lines = []
    if login:
        lines += ["[Common]", f"Login={login}"]
        if server:
            lines.append(f"Server={server}")
        lines.append("")
    lines += [
        "[Tester]",
        f"Expert={expert}",
        f"Symbol={symbol}",
        f"Period={period}",
        f"Optimization={OPTIMIZATION[optimization]}",
        f"Model={MODELS[model]}",
        f"FromDate={date_from}",
        f"ToDate={date_to}",
        "ForwardMode=0",
        f"Deposit={int(deposit)}",
        f"Currency={currency}",
        "ProfitInPips=0",
        f"Leverage=1:{int(leverage)}",
        f"ExecutionMode={int(execution_delay_ms)}",
        f"OptimizationCriterion={CRITERIA[criterion]}",
        "Visual=0",
        f"Report={report}",
        "ReplaceReport=1",
        "ShutdownTerminal=1",
        f"UseLocal={1 if agents in ('local', 'local+cloud') else 0}",
        "UseRemote=0",
        f"UseCloud={1 if agents in ('cloud', 'local+cloud') else 0}",
        "",
    ]
    if inputs:
        lines.append("[TesterInputs]")
        values = values or {}
        for inp in inputs:
            lines.append(setfile.line_for(inp, values.get(inp["name"]),
                                          optimize=(optimization != "none") and inp.get("optimize", False)))
        lines.append("")
    return "\r\n".join(lines)


def encode(text: str, encoding: str = "utf-16") -> bytes:
    if encoding == "utf-16":
        return b"\xff\xfe" + text.encode("utf-16-le")
    return text.encode("utf-8")
