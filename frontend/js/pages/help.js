import { h, pageHead } from "../ui.js";

export async function render() {
  const root = h("div");
  root.append(pageHead("Help", "How to set up MT5 for the app, and what each stage does."));
  root.append(h("div.card.help-body", { html: `
<h2>1. Set up on Windows</h2>
<p>The MT5 strategy tester only runs on Windows, so use the app on a Windows PC or a Windows VPS. On a Mac it runs in demo mode so you can explore it.</p>
<ol>
<li>Install Python 3.11 or newer from python.org (tick <i>Add Python to PATH</i>).</li>
<li>Copy this app's folder to the PC and double-click <code>start.bat</code>. The first start installs what it needs; then the app opens at <code>http://127.0.0.1:8765</code>.</li>
<li>Create the test terminals: run your broker's MT5 installer once per terminal and install each into its own folder, for example <code>C:\\MT5\\Terminal1</code>, <code>C:\\MT5\\Terminal2</code>. Two to four is a good start; each uses one CPU-heavy test at a time.</li>
<li>Start each terminal once with <code>terminal64.exe /portable</code>, log in to your broker (a demo account is fine), and let it download the history of the symbols you test.</li>
<li>Copy your EA's <code>.ex5</code> into every terminal's <code>MQL5\\Experts</code> folder (for example <code>MQL5\\Experts\\Advisors\\MyEA.ex5</code>; you then enter <code>Advisors\\MyEA.ex5</code> as the Expert).</li>
<li>In <a href="#/settings">Settings</a>: press <i>Detect MT5 installs</i> (or type the full path of each <code>terminal64.exe</code>), switch demo mode off and save. Each row shows <b>ready</b> or what is missing.</li>
<li>Already have a normal MT5 install? It works too: it is not portable, and its data folder (with <code>MQL5\\Experts</code>) is the one MT5 opens with <i>File &gt; Open Data Folder</i>. Detect fills that in for you. Close its window before you run tests.</li>
</ol>
<h3>How the app drives MT5</h3>
<p>For every test it writes an <code>.ini</code> file with a <code>[Tester]</code> section (Expert, Symbol, Period, dates, modelling, deposit, <code>ShutdownTerminal=1</code>) and a <code>[TesterInputs]</code> section with the EA inputs, then starts <code>terminal64.exe /config:&lt;file&gt;.ini /portable</code>. MT5 runs the test, writes the report (<code>.xml</code> for an optimisation, <code>.htm</code> for a backtest) into <code>ealab_reports</code> in the terminal folder and closes. The app reads the report. Close a terminal's normal window before a batch: a portable terminal folder can only be open once.</p>
<h2>2. The five stages</h2>
<h3>1 · Optimize</h3>
<p>Choose the EA, symbol, timeframe and an <b>in-sample</b> window, upload the EA's <code>.set</code> file and tick the inputs to optimise. After the optimisation the app drops losing passes and passes below your trade, PF and drawdown floors, groups the rest into <b>families</b> of passes whose inputs are close together, and picks the best pass of each strong family plus a few passes that are most different from everything else. Already optimised in MT5? Use <i>Import MT5 results</i> with the exported XML.</p>
<h3>2 · Stress test</h3>
<ul>
<li><b>A · Out-of-sample / full history:</b> the whole history, with the years outside the in-sample window as the real test. Includes a <b>shape grade</b> (A-E) built from straightness (R²), share of positive years, drawdown vs net, the longest flat period and how much of the profit came from one year.</li>
<li><b>B · Real ticks vs 1-minute OHLC:</b> the last months on both. A strategy that only works on rough data shows a low PF ratio.</li>
<li><b>C · Parameter perturbation:</b> every optimised input moved a little, several times.</li>
<li><b>D · Other symbols</b> (optional) and <b>E · Higher costs:</b> extra points of spread/slippage taken off every trade of test A.</li>
</ul>
<p>The overall verdict is the worst of the tests. Candidates whose daily P/L correlates strongly are flagged as duplicates. All thresholds are in Settings and per batch.</p>
<h3>3 · Finetune</h3>
<p>Re-optimises one candidate around its current inputs on a window you choose (usually recent), backtests the best variants on the full history and checks them on the <b>untouched</b> period outside the window. A variant that is only better in the tuned window is rejected. Accept turns a variant into a new candidate.</p>
<h3>4 · Portfolio</h3>
<p>Add candidates (they are backtested over the full history) or import MT5 backtest reports (Strategy Tester > Backtest > right-click > Report > HTML). Lots per strategy follow from <i>risk % × deposit ÷ the strategy's own max drawdown</i>, then all sizes are scaled to hit the portfolio drawdown target. <i>Find the smoothest portfolio</i> picks the mix with the straightest combined curve per unit of drawdown. <i>Save portfolio setup</i> downloads one <code>.set</code> file per strategy with its lot size written into the lot input you named.</p>
<h3>5 · Live check</h3>
<p>Reads the closed positions of your account <b>read-only</b> with the MetaTrader5 Python package (Windows), or from a History report, groups them by magic number, and matches them one to one with the backtest trades of the same period: entry and exit differences in points and seconds, what they cost, trades that only happened on one side, and both balance curves.</p>
<h2>3. Tips</h2>
<ul>
<li>Use a realistic in-sample window (3-5 years) and leave several years outside it.</li>
<li>Prefer families with many similar passes: a lonely spike is usually luck.</li>
<li>Your data stays in the <code>data</code> folder next to the app. Back it up by copying that folder.</li>
</ul>` }));
  return root;
}
