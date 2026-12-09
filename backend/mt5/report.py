"""Parse the reports MT5 writes.

* Optimisation results: SpreadsheetML XML (<Report>.xml), one row per pass.
* Single backtest: HTML (<Report>.htm), with a summary, the inputs and the deals.
* Account history: HTML saved from the terminal's History tab (Report > HTML),
  with a Positions table.

All MT5 reports are UTF-16 LE; numbers use spaces as thousands separators.
"""
from __future__ import annotations

import re
from datetime import datetime

from lxml import etree, html

from .setfile import decode, _num


def _f(s) -> float:
    if s is None:
        return 0.0
    s = str(s).replace("\xa0", " ").strip()
    m = re.search(r"-?[\d ]+(?:[.,]\d+)?", s)
    if not m:
        return 0.0
    try:
        return float(m.group(0).replace(" ", "").replace(",", "."))
    except ValueError:
        return 0.0


def _pct_in_brackets(s) -> float:
    m = re.search(r"\(([-\d.,\s]+)%\)", str(s))
    return _f(m.group(1)) if m else 0.0


def _time(s: str) -> str:
    s = s.strip()
    for fmt in ("%Y.%m.%d %H:%M:%S", "%Y.%m.%d %H:%M", "%Y.%m.%d"):
        try:
            return datetime.strptime(s, fmt).isoformat()
        except ValueError:
            continue
    return s


# --------------------------------------------------------------------------- optimisation XML
OPT_FIELDS = {
    "pass": "pass", "result": "result", "profit": "profit", "expected payoff": "expected_payoff",
    "profit factor": "profit_factor", "recovery factor": "recovery_factor", "sharpe ratio": "sharpe",
    "custom": "custom", "equity dd %": "equity_dd_pct", "trades": "trades",
    # other spellings seen in exports
    "expected_payoff": "expected_payoff", "profit_factor": "profit_factor", "recovery_factor": "recovery_factor",
    "sharpe": "sharpe", "equity dd": "equity_dd_pct", "drawdown %": "equity_dd_pct", "total trades": "trades",
}
# MT5 always writes these ten columns first, in this order, whatever the terminal's language
OPT_ORDER = ["pass", "result", "profit", "expected_payoff", "profit_factor", "recovery_factor", "sharpe",
             "custom", "equity_dd_pct", "trades"]


def _optnum(v):
    if v is None or v == "":
        return 0
    if isinstance(v, (int, float)):
        return v
    t = str(v).replace("\xa0", "").replace(" ", "")
    if t.count(",") == 1 and "." not in t:
        t = t.replace(",", ".")
    try:
        f = float(t)
        return int(f) if f.is_integer() and "." not in t and "e" not in t.lower() else f
    except ValueError:
        return v


def parse_optimization_xml(raw: bytes) -> list[dict]:
    text = decode(raw)
    text = re.sub(r"^\s*<\?xml[^>]*\?>", "", text.strip())
    root = etree.fromstring(text.encode("utf-8"), etree.XMLParser(recover=True, huge_tree=True))
    rows = []
    for row in root.iter():
        if not isinstance(row.tag, str) or not row.tag.endswith("Row"):
            continue
        cells = []
        for cell in row:
            if not isinstance(cell.tag, str) or not cell.tag.endswith("Cell"):
                continue
            idx = next((v for k, v in cell.attrib.items() if k.endswith("Index")), None)
            if idx and idx.isdigit():
                while len(cells) < int(idx) - 1:
                    cells.append("")
            data = next((d for d in cell if isinstance(d.tag, str) and d.tag.endswith("Data")), None)
            cells.append("".join(data.itertext()).strip() if data is not None else "")
        if any(c != "" for c in cells):
            rows.append(cells)
    if not rows:
        return []
    header = rows[0]
    known = [OPT_FIELDS.get(h.strip().lower()) for h in header]
    if sum(1 for k in known[:10] if k) < 5 and len(header) >= 10:
        known = OPT_ORDER + [None] * (len(header) - 10)  # unknown language: use MT5's fixed order
    passes = []
    for cells in rows[1:]:
        if len(cells) < min(len(header), 10):
            continue
        p, params = {}, {}
        for h, k, v in zip(header, known, cells):
            if k:
                p[k] = _optnum(v)
            else:
                params[h] = _num(v) if v != "" else v
        p["params"] = params
        passes.append(p)
    return passes


# --------------------------------------------------------------------------- backtest HTML
SUMMARY_LABELS = {
    "Total Net Profit": "net_profit",
    "Gross Profit": "gross_profit",
    "Gross Loss": "gross_loss",
    "Profit Factor": "profit_factor",
    "Expected Payoff": "expected_payoff",
    "Recovery Factor": "recovery_factor",
    "Sharpe Ratio": "sharpe",
    "Total Trades": "trades",
    "Balance Drawdown Maximal": "balance_dd",
    "Equity Drawdown Maximal": "equity_dd",
    "Initial Deposit": "deposit",
    "History Quality": "history_quality",
    "Bars": "bars",
    "Ticks": "ticks",
}
SETTING_LABELS = {"Expert": "expert", "Symbol": "symbol", "Period": "period", "Company": "company",
                  "Currency": "currency", "Leverage": "leverage", "Broker": "company"}


def _rows(doc) -> list[list[str]]:
    out = []
    for tr in doc.iter("tr"):
        cells = [re.sub(r"\s+", " ", (td.text_content() or "")).strip() for td in tr if td.tag in ("td", "th")]
        if any(cells):
            out.append(cells)
    return out


def parse_backtest_html(raw: bytes) -> dict:
    doc = html.fromstring(decode(raw))
    rows = _rows(doc)
    summary, settings, inputs = {}, {}, []
    deals, header, in_inputs = [], None, False
    for cells in rows:
        # summary / settings: label cells end with ':' and the value follows
        for i, c in enumerate(cells[:-1]):
            if c.endswith(":"):
                label = c[:-1].strip()
                val = cells[i + 1]
                if label in SUMMARY_LABELS:
                    key = SUMMARY_LABELS[label]
                    if key in ("balance_dd", "equity_dd"):
                        summary[key] = _f(val)
                        summary[key + "_pct"] = _pct_in_brackets(val)
                    elif key == "history_quality":
                        summary[key] = _f(val)
                    else:
                        summary[key] = _f(val)
                elif label in SETTING_LABELS:
                    settings[SETTING_LABELS[label]] = val
                elif label == "Inputs":
                    in_inputs = True
                    if "=" in val:
                        inputs.append(val)
                    break
                elif label == "Period" or label.startswith("Period"):
                    settings["period"] = val
        else:
            pass
        if in_inputs and len([c for c in cells if c]) == 1 and "=" in cells[-1] and not cells[-1].endswith(":"):
            if cells[-1] not in inputs:
                inputs.append(cells[-1])
            continue
        if in_inputs and any(c.endswith(":") and c != "Inputs:" for c in cells):
            in_inputs = False
        low = [c.lower() for c in cells]
        if "deal" in low and "direction" in low and "profit" in low:
            header = low
            continue
        if header and len(cells) >= len(header) - 1:
            d = dict(zip(header, cells))
            if d.get("type", "").lower() in ("buy", "sell"):
                deals.append({
                    "time": _time(d.get("time", "")),
                    "symbol": d.get("symbol", ""),
                    "type": d.get("type", "").lower(),
                    "direction": d.get("direction", "").lower(),
                    "volume": _f(d.get("volume")),
                    "price": _f(d.get("price")),
                    "commission": _f(d.get("commission")),
                    "swap": _f(d.get("swap")),
                    "profit": _f(d.get("profit")),
                    "comment": d.get("comment", ""),
                })
    params = {}
    for s in inputs:
        k, _, v = s.partition("=")
        params[k.strip()] = _num(v)
    period = settings.get("period", "")
    m = re.search(r"(\w+)\s*\((\d{4}\.\d{2}\.\d{2})\s*-\s*(\d{4}\.\d{2}\.\d{2})\)", period)
    if m:
        settings["timeframe"], settings["date_from"], settings["date_to"] = m.groups()
    expert = settings.get("expert", "")
    return {
        "summary": summary,
        "settings": settings,
        "params": params,
        "name": expert,
        "trades": deals_to_trades(deals),
    }


def deals_to_trades(deals: list[dict]) -> list[dict]:
    """Pair in/out deals into round-trip trades (FIFO per symbol)."""
    open_pos: dict[str, list[dict]] = {}
    trades = []
    for d in deals:
        sym = d["symbol"]
        book = open_pos.setdefault(sym, [])
        side = "buy" if d["type"] == "buy" else "sell"
        vol = d["volume"]
        closing = d["direction"] in ("out", "in/out") or (book and book[0]["dir"] != side and d["direction"] != "in")
        if closing and book:
            remaining = vol if d["direction"] != "in/out" else min(vol, sum(p["lots"] for p in book))
            total_close = remaining or 1
            while remaining > 1e-9 and book:
                pos = book[0]
                take = min(pos["lots"], remaining)
                frac = take / total_close
                ratio = take / pos["orig_lots"] if pos["orig_lots"] else 1
                trades.append({
                    "time_in": pos["time"], "time_out": d["time"], "symbol": sym, "dir": pos["dir"],
                    "lots": round(take, 4), "price_in": pos["price"], "price_out": d["price"],
                    "profit": round(d["profit"] * frac + d["swap"] * frac + d["commission"] * frac
                                    + pos["commission"] * ratio, 2),
                })
                pos["lots"] -= take
                remaining -= take
                if pos["lots"] <= 1e-9:
                    book.pop(0)
            if d["direction"] == "in/out":
                left = vol - total_close
                if left > 1e-9:
                    book.append({"time": d["time"], "dir": side, "lots": left, "orig_lots": left,
                                 "price": d["price"], "commission": 0.0})
        else:
            book.append({"time": d["time"], "dir": side, "lots": vol, "orig_lots": vol,
                         "price": d["price"], "commission": d["commission"]})
    trades.sort(key=lambda t: t["time_out"])
    return trades


# --------------------------------------------------------------------------- account history HTML
def parse_account_history_html(raw: bytes) -> dict:
    doc = html.fromstring(decode(raw))
    rows = _rows(doc)
    trades, header, account = [], None, {}
    for cells in rows:
        for i, c in enumerate(cells[:-1]):
            if c.rstrip(":") in ("Account", "Name", "Broker", "Company") and c.endswith(":"):
                account[c.rstrip(":").lower()] = cells[i + 1]
        low = [c.lower() for c in cells]
        if len(cells) == 1 and header and cells[0] in ("Orders", "Deals", "Working Orders"):
            header = None
            continue
        if "position" in low and "symbol" in low and low.count("time") == 2:
            header = low
            continue
        if header and len(cells) >= 13:
            t = cells
            try:
                trades.append({
                    "time_in": _time(t[0]), "position": t[1], "symbol": t[2], "dir": t[3].lower(),
                    "lots": _f(t[4]), "price_in": _f(t[5]), "sl": _f(t[6]), "tp": _f(t[7]),
                    "time_out": _time(t[8]), "price_out": _f(t[9]),
                    "profit": round(_f(t[10]) + _f(t[11]) + _f(t[12]), 2), "magic": 0,
                    "comment": t[13] if len(t) > 13 else "",
                })
            except Exception:
                continue
    trades = [t for t in trades if t["dir"] in ("buy", "sell")]
    trades.sort(key=lambda t: t["time_out"])
    return {"account": account, "trades": trades}
