"""Read and write MT5 .set files (EA input presets).

Line format used by the MT5 tester:
    Name=value||start||step||stop||Y      (Y = optimise this input, N = keep fixed)
Plain lines "Name=value" are inputs without a range (strings, for example).
MT5 saves .set files as UTF-16 LE with a BOM; we read any common encoding.
"""
from __future__ import annotations


def decode(raw: bytes) -> str:
    if raw.startswith(b"\xff\xfe") or raw.startswith(b"\xfe\xff"):
        return raw.decode("utf-16")
    if raw.startswith(b"\xef\xbb\xbf"):
        return raw[3:].decode("utf-8")
    # UTF-16 without BOM: every other byte is zero
    if len(raw) > 4 and raw[1:2] == b"\x00" and raw[3:4] == b"\x00":
        return raw.decode("utf-16-le")
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("cp1252", errors="replace")


def _num(s: str):
    s = s.strip()
    try:
        if s.lower() in ("true", "false"):
            return s.lower() == "true"
        f = float(s)
        return int(f) if f.is_integer() and "." not in s else f
    except ValueError:
        return s


def parse(text: str) -> list[dict]:
    inputs = []
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith(";") or "=" not in line:
            continue
        name, rest = line.split("=", 1)
        parts = rest.split("||")
        item = {"name": name.strip(), "value": _num(parts[0]), "optimize": False}
        if len(parts) >= 5:
            item.update(start=_num(parts[1]), step=_num(parts[2]), stop=_num(parts[3]),
                        optimize=parts[4].strip().upper() == "Y")
        item["kind"] = kind_of(item["value"])
        inputs.append(item)
    return inputs


def kind_of(v) -> str:
    if isinstance(v, bool):
        return "bool"
    if isinstance(v, int):
        return "int"
    if isinstance(v, float):
        return "float"
    return "string"


def fmt(v) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, float):
        return f"{v:.8f}".rstrip("0").rstrip(".") if v != int(v) else f"{v:.1f}"
    return str(v)


def line_for(inp: dict, value=None, optimize: bool | None = None) -> str:
    """One .set / [TesterInputs] line. value overrides the stored value."""
    v = inp["value"] if value is None else value
    opt = inp.get("optimize", False) if optimize is None else optimize
    if inp.get("kind") == "string" or "start" not in inp:
        return f"{inp['name']}={fmt(v)}"
    return "||".join([f"{inp['name']}={fmt(v)}", fmt(inp["start"]), fmt(inp["step"]),
                      fmt(inp["stop"]), "Y" if opt else "N"])


def build(inputs: list[dict], values: dict | None = None, optimize: bool = False) -> str:
    """Build .set text. values maps input name -> fixed value."""
    values = values or {}
    lines = ["; saved by Greenline EA Lab"]
    for inp in inputs:
        lines.append(line_for(inp, values.get(inp["name"]), optimize and inp.get("optimize", False)))
    return "\r\n".join(lines) + "\r\n"


def encode(text: str) -> bytes:
    return b"\xff\xfe" + text.encode("utf-16-le")


def grid(inp: dict) -> list:
    """All values an optimised input can take."""
    if not inp.get("optimize") or inp.get("kind") in ("string",):
        return [inp["value"]]
    if inp.get("kind") == "bool":
        return [False, True]
    start, step, stop = float(inp["start"]), float(inp["step"] or 1), float(inp["stop"])
    if step <= 0 or stop < start:
        return [inp["value"]]
    n = int(round((stop - start) / step)) + 1
    vals = [start + i * step for i in range(min(n, 10000))]
    if inp.get("kind") == "int":
        return [int(round(v)) for v in vals]
    return [round(v, 8) for v in vals]
