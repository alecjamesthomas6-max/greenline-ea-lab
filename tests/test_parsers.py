"""Checks the MT5 file readers/writers against small samples in MT5's own formats.

Run:  python -m pytest tests   (or: python tests/test_parsers.py)
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend.mt5 import ini, report, setfile  # noqa: E402

SET = ("; saved on 2026.01.01\r\nInpLots=0.1||0.01||0.01||1.0||N\r\nInpPeriod=14||5||1||40||Y\r\n"
       "InpRatio=1.5||0.5||0.25||3.0||Y\r\nInpUseFilter=true||false||0||true||N\r\nInpComment=hello\r\n")

OPT_XML = """<?xml version="1.0"?>
<Workbook xmlns="urn:schemas-microsoft-com:office:spreadsheet" xmlns:ss="urn:schemas-microsoft-com:office:spreadsheet">
<Worksheet ss:Name="Tester Optimizator Results"><Table>
<Row><Cell><Data ss:Type="String">Pass</Data></Cell><Cell><Data ss:Type="String">Result</Data></Cell><Cell><Data ss:Type="String">Profit</Data></Cell><Cell><Data ss:Type="String">Expected Payoff</Data></Cell><Cell><Data ss:Type="String">Profit Factor</Data></Cell><Cell><Data ss:Type="String">Recovery Factor</Data></Cell><Cell><Data ss:Type="String">Sharpe Ratio</Data></Cell><Cell><Data ss:Type="String">Custom</Data></Cell><Cell><Data ss:Type="String">Equity DD %</Data></Cell><Cell><Data ss:Type="String">Trades</Data></Cell><Cell><Data ss:Type="String">InpPeriod</Data></Cell><Cell><Data ss:Type="String">InpRatio</Data></Cell></Row>
<Row><Cell><Data ss:Type="Number">12</Data></Cell><Cell><Data ss:Type="Number">4.5</Data></Cell><Cell><Data ss:Type="Number">1234.5</Data></Cell><Cell><Data ss:Type="Number">12.3</Data></Cell><Cell><Data ss:Type="Number">1.42</Data></Cell><Cell><Data ss:Type="Number">4.5</Data></Cell><Cell><Data ss:Type="Number">1.1</Data></Cell><Cell><Data ss:Type="Number">0</Data></Cell><Cell><Data ss:Type="Number">5.5</Data></Cell><Cell><Data ss:Type="Number">100</Data></Cell><Cell><Data ss:Type="Number">20</Data></Cell><Cell><Data ss:Type="Number">1.75</Data></Cell></Row>
</Table></Worksheet></Workbook>"""

BT_HTML = """<html><body><table>
<tr><td colspan="2">Settings</td></tr>
<tr><td>Expert:</td><td><b>MyEA</b></td></tr>
<tr><td>Symbol:</td><td><b>EURUSD</b></td></tr>
<tr><td>Period:</td><td><b>H1 (2020.01.01 - 2023.12.31)</b></td></tr>
<tr><td>Inputs:</td><td><b>InpPeriod=20</b></td></tr>
<tr><td></td><td><b>InpRatio=1.75</b></td></tr>
<tr><td>Company:</td><td><b>Some Broker</b></td></tr>
<tr><td>Initial Deposit:</td><td><b>10 000.00</b></td></tr>
<tr><td>Total Net Profit:</td><td><b>1 234.56</b></td><td>Balance Drawdown Maximal:</td><td><b>456.78 (4.12%)</b></td></tr>
<tr><td>Profit Factor:</td><td><b>1.42</b></td><td>Total Trades:</td><td><b>2</b></td></tr>
<tr><th>Time</th><th>Deal</th><th>Symbol</th><th>Type</th><th>Direction</th><th>Volume</th><th>Price</th><th>Order</th><th>Commission</th><th>Swap</th><th>Profit</th><th>Balance</th><th>Comment</th></tr>
<tr><td>2020.01.01 00:00:00</td><td>1</td><td></td><td>balance</td><td></td><td></td><td></td><td></td><td>0.00</td><td>0.00</td><td>10 000.00</td><td>10 000.00</td><td></td></tr>
<tr><td>2020.01.02 10:00:00</td><td>2</td><td>EURUSD</td><td>buy</td><td>in</td><td>0.10</td><td>1.12000</td><td>2</td><td>-0.70</td><td>0.00</td><td>0.00</td><td>9 999.30</td><td></td></tr>
<tr><td>2020.01.02 14:00:00</td><td>3</td><td>EURUSD</td><td>sell</td><td>out</td><td>0.10</td><td>1.12300</td><td>3</td><td>-0.70</td><td>0.00</td><td>30.00</td><td>10 028.60</td><td>tp</td></tr>
<tr><td>2020.01.03 10:00:00</td><td>4</td><td>EURUSD</td><td>sell</td><td>in</td><td>0.10</td><td>1.12500</td><td>4</td><td>0.00</td><td>0.00</td><td>0.00</td><td>10 028.60</td><td></td></tr>
<tr><td>2020.01.03 12:00:00</td><td>5</td><td>EURUSD</td><td>buy</td><td>out</td><td>0.10</td><td>1.12600</td><td>5</td><td>0.00</td><td>-1.00</td><td>-10.00</td><td>10 017.60</td><td>sl</td></tr>
</table></body></html>"""


def test_setfile_roundtrip():
    inputs = setfile.parse(setfile.decode(setfile.encode(SET)))
    names = [i["name"] for i in inputs]
    assert names == ["InpLots", "InpPeriod", "InpRatio", "InpUseFilter", "InpComment"]
    p = inputs[1]
    assert p["optimize"] and p["start"] == 5 and p["stop"] == 40 and p["kind"] == "int"
    assert setfile.grid(p)[:3] == [5, 6, 7] and len(setfile.grid(p)) == 36
    out = setfile.build(inputs, {"InpPeriod": 22})
    assert "InpPeriod=22||5||1||40||N" in out and "InpComment=hello" in out


def test_ini():
    inputs = setfile.parse(SET)
    text = ini.build(expert="Advisors\\MyEA.ex5", symbol="EURUSD", period="H1", date_from="2020.01.01",
                     date_to="2023.12.31", model="real_ticks", optimization="genetic", inputs=inputs)
    assert "Leverage=1:500" in text and "Model=4" in text and "Optimization=2" in text and "ShutdownTerminal=1" in text
    assert "InpPeriod=14||5||1||40||Y" in text
    assert ini.encode(text)[:2] == b"\xff\xfe"


def test_optimization_xml():
    passes = report.parse_optimization_xml(OPT_XML.encode("utf-16"))
    assert len(passes) == 1
    p = passes[0]
    assert p["pass"] == 12 and p["profit_factor"] == 1.42 and p["trades"] == 100
    assert p["params"] == {"InpPeriod": 20, "InpRatio": 1.75}


def test_optimization_xml_other_language():
    xml = OPT_XML.replace(">Pass<", ">Проход<").replace(">Profit<", ">Прибыль<").replace(">Result<", ">Результат<") \
        .replace(">Expected Payoff<", ">Матожидание<").replace(">Profit Factor<", ">Фактор<").replace(">Trades<", ">Сделки<") \
        .replace(">Recovery Factor<", ">ФВ<").replace(">Sharpe Ratio<", ">Шарп<").replace(">Equity DD %<", ">Просадка %<")
    p = report.parse_optimization_xml(xml.encode("utf-16"))[0]
    assert p["profit"] == 1234.5 and p["trades"] == 100 and p["params"]["InpRatio"] == 1.75


def test_backtest_html():
    r = report.parse_backtest_html(b"\xff\xfe" + BT_HTML.encode("utf-16-le"))
    assert r["summary"]["net_profit"] == 1234.56
    assert r["summary"]["balance_dd"] == 456.78 and r["summary"]["balance_dd_pct"] == 4.12
    assert r["settings"]["symbol"] == "EURUSD" and r["settings"]["timeframe"] == "H1"
    assert r["params"] == {"InpPeriod": 20, "InpRatio": 1.75}
    t = r["trades"]
    assert len(t) == 2
    assert t[0]["dir"] == "buy" and t[0]["profit"] == 28.6
    assert t[1]["dir"] == "sell" and t[1]["profit"] == -11.0


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
