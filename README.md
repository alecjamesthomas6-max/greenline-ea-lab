# Greenline EA Lab

A local app for optimising and stress testing MetaTrader 5 Expert Advisors, then building and checking a live portfolio. It drives the MT5 strategy tester from the command line, several terminals at once, and shows everything in a green-on-black web UI.

| Stage | What it does |
|---|---|
| **1 · Optimize** | Runs MT5's optimiser on an in-sample window (or imports an optimisation you exported as XML), groups similar passes into families and picks the best of each as candidates. |
| **2 · Stress test** | A: out-of-sample / full history with a curve shape grade · B: real ticks vs 1-minute OHLC · C: parameter perturbation · D: other symbols · E: higher costs. PASS / CAUTION / FAIL with the reasons written out, duplicate detection, and a combined view across batches. |
| **3 · Finetune** | Re-optimises a candidate on a window you choose and rejects variants that are only better in that window and not on the untouched years. |
| **4 · Portfolio** | Adds candidates or imported MT5 backtest reports, shows the correlation matrix, sizes lots to a max drawdown target (with optional compounding), finds the smoothest mix and exports one `.set` file per strategy. |
| **5 · Live check** | Reads the account's closed trades read-only (MetaTrader5 Python package or a History report), matches them one to one with the backtest and reports entry/exit slippage, missed trades and both balance curves. |

## Requirements

* **Windows** (PC or VPS) with MetaTrader 5, for real tests: the MT5 tester only runs on Windows.
* Python 3.11 or newer. Python 3.14 is best on Windows: the optional `MetaTrader5` package (Live check's direct connection) has no 3.15 build yet. `start.bat` picks 3.14-3.11 if installed and falls back to your default Python.
* On macOS/Linux the app runs in **demo mode**: the tester is simulated so you can try every page.

## Start

Windows: double-click `start.bat`. macOS/Linux: `./start.sh`. Or by hand:

```bash
python -m venv .venv
.venv\Scripts\activate         # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
python run.py                  # opens http://127.0.0.1:8765
```

## Setting up MT5 (Windows)

1. Install MT5 into one folder per test terminal, e.g. `C:\MT5\Terminal1`, `C:\MT5\Terminal2`.
2. Start each once with `terminal64.exe /portable`, log in to your broker and let it download history.
3. Copy the EA's `.ex5` into each terminal's `MQL5\Experts` folder.
4. In the app's **Settings**, enter each `terminal64.exe` path, switch demo mode off and save.

For every test the app writes an `.ini` file (`[Tester]` + `[TesterInputs]`) and starts `terminal64.exe /config:<ini> /portable`. MT5 runs the test, writes its report to `ealab_reports\` in the terminal folder and closes (`ShutdownTerminal=1`); the app reads the report. A portable terminal folder can only be open once, so close its normal window while a batch runs.

## Project layout

```
backend/
  app.py            FastAPI routes
  jobs.py           background jobs and the pool of MT5 terminals
  mt5/              ini builder, .set reader/writer, report parsers, demo simulator
  engine/           metrics, optimize, stress, finetune, portfolio, live
frontend/           single-page UI (no build step): index.html, css/, js/
data/               everything the app saves (JSON); back it up by copying it
tests/              parser tests: python tests/test_parsers.py
```

All data stays on your machine. The live check never places, changes or closes orders.
