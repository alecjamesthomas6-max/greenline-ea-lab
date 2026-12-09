import { get, post, upload } from "../api.js";
import { lineChart } from "../charts.js";
import {
  badge, empty, field, go, guard, h, inputToDate, int, jobMonitor, kpi, modal, money, num, pageHead, query, select, signed, table, toast,
} from "../ui.js";

export async function render() {
  const q = query();
  const [checks, pfs, s] = await Promise.all([get("/live"), get("/portfolios"), get("/settings")]);
  const root = h("div");
  const sel = select([["", checks.length ? "Past live checks…" : "No live checks yet"], ...checks.map((c) => [c.id, `${c.portfolio_name} · ${c.date_from}→${c.date_to} · ${c.source}`])], q.id || "",
    { style: { width: "360px" }, onchange: (e) => go("#/live", { id: e.target.value }) });
  root.append(pageHead("5 · Live check",
    "Does live trade like the backtest? Connect your account read-only; the app takes the same period from the backtests and matches the trades one to one.",
    sel, h("a.btn", { href: "#/live" }, "+ New live check")));
  if (q.id) root.append(await result(q.id));
  else if (!pfs.length) root.append(empty("Build a portfolio first", "The live check compares your account with the backtests of a portfolio's strategies.", h("a.btn.primary", { href: "#/portfolio" }, "Go to Portfolio")));
  else root.append(await form(pfs, s));
  return root;
}

async function form(pfs, s) {
  const source = select([...(s.demo_mode ? [["demo", "Demo account (simulated slippage)"]] : []), ["mt5", "MT5 terminal on this PC (read-only)"], ["report", "Account history report (HTML)"]], s.demo_mode ? "demo" : "mt5");
  const pfSel = select(pfs.map((p) => [p.id, p.name]), pfs[0].id);
  const now = new Date();
  const from = h("input", { type: "date", value: new Date(now.getFullYear() - 1, now.getMonth(), 1).toISOString().slice(0, 10) });
  const to = h("input", { type: "date", value: now.toISOString().slice(0, 10) });
  const bal = h("input.num", { type: "number", value: 10000 });
  const tol = h("input.num", { type: "number", value: 10 });
  const term = h("input", { value: s.live_terminal_path, placeholder: "C:\\Program Files\\MetaTrader 5\\terminal64.exe (empty = the running terminal)" });
  const repFile = h("input", { type: "file", accept: ".htm,.html" });
  let reportData = null;
  repFile.onchange = async () => {
    reportData = await guard(() => upload("/live/parse_report", { file: repFile.files[0] }));
    if (reportData) toast(`${reportData.trades.length} closed positions read from the report`);
  };
  const srcBox = h("div");
  const drawSrc = () => srcBox.replaceChildren(
    source.value === "mt5" ? field("MT5 terminal", term, "The MetaTrader5 Python package logs in to this terminal and only reads the history. Keep the terminal running and logged in to the live account.") :
    source.value === "report" ? field("Account history report", repFile, "In MT5: History tab > right-click > Report > HTML. Magic numbers are not in that report, so strategies are matched by symbol.") :
    h("p.hint", "Demo: makes a 'live' history from the backtests with a few points of slippage, small time shifts and the odd missed trade."));
  source.onchange = drawSrc;
  drawSrc();
  const mapBox = h("div");
  const mapping = {};
  async function drawMap() {
    const pf = await get(`/portfolios/${pfSel.value}`);
    const strats = pf.strategies.filter((x) => x.include);
    mapBox.replaceChildren(strats.length ? table([
      { key: "name", label: "Strategy", fmt: (x) => h("b", x.name) }, { key: "symbol", label: "Symbol" },
      { key: "magic", label: "Magic number or comment on the account", nosort: true,
        fmt: (x) => h("input.num", { value: mapping[x.sid] || x.params?.InpMagic || x.params?.MagicNumber || "", placeholder: "empty = match by symbol", style: { width: "220px" }, oninput: (e) => (mapping[x.sid] = e.target.value) }) },
      { key: "n_trades", label: "Backtest trades", n: true },
    ], strats) : h("div.notice", "This portfolio has no ticked strategies."));
  }
  pfSel.onchange = drawMap;
  await drawMap();
  const start = h("button.btn.primary.big", { onclick: async () => {
    if (source.value === "report" && !reportData) return toast("Choose the account history report first.", true);
    start.disabled = true;
    const r = await guard(() => post("/live", {
      source: source.value, portfolio_id: pfSel.value, date_from: inputToDate(from.value), date_to: inputToDate(to.value),
      start_balance: Number(bal.value), tolerance_min: Number(tol.value), terminal_path: term.value, mapping,
      live_trades: reportData?.trades, account: reportData?.account,
    }));
    start.disabled = false;
    if (r) go("#/live", { id: r.live_id });
  } }, "▶  Compare live with the backtest");
  return h("div",
    h("div.card", h("div.card-head", h("h2", h("span.n", "1"), "Account"), h("span.sub", "Read-only: the app never places, changes or closes an order.")),
      h("div.grid.g2", field("Source", source), srcBox)),
    h("div.card", h("div.card-head", h("h2", h("span.n", "2"), "What to compare")),
      h("div.grid.g4", field("Portfolio", pfSel), field("From", from), field("To", to), field("Start balance for both curves", bal),
        field("Match trades opened within (minutes)", tol))),
    h("div.card", h("div.card-head", h("h2", h("span.n", "3"), "Which account trades belong to which strategy")), mapBox),
    h("div.row", { style: { justifyContent: "flex-end" } }, start));
}

async function result(id) {
  const c = await get(`/live/${id}`);
  const box = h("div");
  if (c.status === "running" && c.job_id) {
    box.append(jobMonitor(c.job_id, { title: "Live check running", onDone: () => setTimeout(() => location.reload(), 400) }));
    return box;
  }
  if (!c.totals) return box.append(h("div.notice.err", "This live check did not finish.")), box;
  const t = c.totals, L = c.live_metrics, B = c.bt_metrics;
  const acct = c.account || {};
  box.append(h("p.hint", { style: { marginTop: 0 } }, `Account ${acct.login || "–"} @ ${acct.server || acct.company || "–"} · ${c.portfolio_name} · ${c.date_from} → ${c.date_to}`));
  box.append(h("div.kpis",
    kpi("Matched trades", `${int(t.matched)} of ${int(t.live)}`, `live / ${int(t.backtest)} backtest`, true),
    kpi("Entry price, live vs backtest", h("span", signed(t.entry.avg), " pts"), `avg · median ${num(t.entry.median, 1)} · worst ${num(t.entry.worst, 0)}`),
    kpi("Exit price, live vs backtest", h("span", signed(t.exit.avg), " pts"), `avg · median ${num(t.exit.median, 1)} · worst ${num(t.exit.worst, 0)}`),
    kpi("What the price differences cost", money(-t.cost, 0), "on the matched trades"),
    kpi("Only live / only backtest", `${int(t.only_live)} / ${int(t.only_bt)}`),
    kpi("Same exit", `${int(t.same_exit)} of ${int(t.matched)}`),
    kpi("Net live / backtest", h("span", money(L.profit, 0), " / ", num(B.profit, 0)), `difference ${num((L.profit || 0) - (B.profit || 0), 0)}`),
    kpi("Max DD live / backtest", `${num(L.max_dd, 0)} / ${num(B.max_dd, 0)}`),
    kpi("PF · win rate", `${num(L.profit_factor)} / ${num(B.profit_factor)}`, `${num(L.win_rate, 1)} % / ${num(B.win_rate, 1)} %`)));
  box.append(h("p.hint", "Points: positive = worse on the account than in the backtest."));
  box.append(h("div.card",
    h("div.card-head", h("h2", "Balance: live vs backtest"), h("span.sub", `both start at ${num(c.start_balance, 0)} and add the closed trades of the compared strategies; the backtest is scaled to the lots used live`)),
    lineChart({ series: [{ name: `Live ${num(L.profit, 0)}`, points: L.curve, color: "#ffc53d", width: 2 }, { name: `Backtest ${num(B.profit, 0)}`, points: B.curve, color: "#00ff41", width: 2 }], height: 340 })));
  box.append(h("div.card",
    h("div.card-head", h("h2", "Per strategy"), h("span.sub", "Price differences in points. Click a row to see its matched trades.")),
    table([
      { key: "name", label: "Strategy", fmt: (p) => h("b", p.name) }, { key: "key", label: "Magic", cls: "mono muted" },
      { key: "live", label: "Live", n: true }, { key: "backtest", label: "Backtest", n: true }, { key: "matched", label: "Matched", n: true },
      { key: "only_live", label: "Only live", n: true }, { key: "only_bt", label: "Only BT", n: true },
      { key: "ea", label: "Entry avg", n: true, sort: (p) => p.entry.avg, fmt: (p) => signed(p.entry.avg) },
      { key: "em", label: "Median", n: true, sort: (p) => p.entry.median, fmt: (p) => signed(p.entry.median) },
      { key: "ew", label: "Worst", n: true, sort: (p) => p.entry.worst, fmt: (p) => signed(p.entry.worst, 0) },
      { key: "xa", label: "Exit avg", n: true, sort: (p) => p.exit.avg, fmt: (p) => signed(p.exit.avg) },
      { key: "xw", label: "Worst", n: true, sort: (p) => p.exit.worst, fmt: (p) => signed(p.exit.worst, 0) },
      { key: "cost", label: "Cost", n: true, fmt: (p) => money(-p.cost, 0) },
      { key: "net_live", label: "Net live", n: true, fmt: (p) => money(p.net_live, 0) },
      { key: "net_bt_at_live_lots", label: "Net BT", n: true, fmt: (p) => num(p.net_bt_at_live_lots, 0) },
    ], c.per_strategy, { maxHeight: "none", onRow: (p) => trades(p) })));
  return box;
}

function trades(p) {
  modal(`${p.name} · matched trades`, h("div",
    h("p.hint", `${p.matched} matched · ${p.only_live} only live · ${p.only_bt} only in the backtest · lots and prices: live / backtest`),
    table([
      { key: "time_in", label: "Opened", cls: "mono small" }, { key: "symbol", label: "Symbol" }, { key: "dir", label: "Side" },
      { key: "lots", label: "Lots", n: true, fmt: (r) => `${r.lots_live} / ${r.lots_bt}` },
      { key: "in_live", label: "Entry live", n: true }, { key: "in_bt", label: "Entry BT", n: true },
      { key: "entry_pts", label: "Δ pts", n: true, fmt: (r) => signed(r.entry_pts) }, { key: "entry_sec", label: "Δ s", n: true },
      { key: "out_live", label: "Exit live", n: true }, { key: "out_bt", label: "Exit BT", n: true },
      { key: "exit_pts", label: "Δ pts", n: true, fmt: (r) => signed(r.exit_pts) }, { key: "exit_sec", label: "Δ s", n: true },
      { key: "profit_live", label: "P/L live", n: true, fmt: (r) => money(r.profit_live, 2) }, { key: "profit_bt", label: "P/L BT", n: true, fmt: (r) => num(r.profit_bt, 2) },
    ], p.rows, { maxHeight: "560px" })));
}
