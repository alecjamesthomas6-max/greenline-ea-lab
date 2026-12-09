import { del, get, post, put, upload } from "../api.js";
import { barChart, heatmap, lineChart } from "../charts.js";
import {
  badge, checkbox, dateToInput, empty, field, go, guard, h, inputToDate, int, jobMonitor, kpi, modal, money, num, pageHead,
  query, select, setQuery, stats, table, toast,
} from "../ui.js";

export async function render() {
  const q = query();
  const pfs = await get("/portfolios");
  const root = h("div");
  const pid = q.pf || pfs[0]?.id;
  const sel = select(pfs.length ? pfs.map((p) => [p.id, `${p.name} (${p.included}/${p.strategies})`]) : [["", "No portfolios yet"]], pid || "",
    { style: { width: "300px" }, onchange: (e) => go("#/portfolio", { pf: e.target.value }) });
  const newBtn = h("button.btn", { onclick: async () => {
    const name = prompt("Name of the new portfolio", "My portfolio");
    if (!name) return;
    const p = await guard(() => post("/portfolios", { name }));
    if (p) go("#/portfolio", { pf: p.id });
  } }, "+ New");
  root.append(pageHead("4 · Portfolio",
    "Strategies from your runs and existing MT5 backtests combined into one portfolio: correlation, lot sizing to a drawdown target and the growth curve of all of them traded together.",
    sel, newBtn));
  if (!pid) {
    root.append(empty("No portfolio yet", "Create one, then add strategies from the stress test page or import MT5 backtest reports.",
      h("button.btn.primary", { onclick: () => newBtn.click() }, "+ New portfolio")));
    return root;
  }
  if (q.job) {
    root.append(jobMonitor(q.job, { title: "Backtesting strategies for the portfolio", onDone: () => setTimeout(() => go("#/portfolio", { pf: pid }), 500) }));
    return root;
  }
  root.append(await view(pid));
  return root;
}

async function view(pid) {
  let pf = await get(`/portfolios/${pid}`);
  const root = h("div");
  const fileIn = h("input", { type: "file", multiple: true, accept: ".htm,.html", style: { display: "none" }, onchange: async (e) => {
    const files = [...e.target.files];
    if (!files.length) return;
    const r = await guard(() => upload(`/portfolios/${pid}/import`, { files }));
    if (r) {
      toast(`${r.added} report${r.added === 1 ? "" : "s"} imported` + (r.problems.length ? `; ${r.problems.join("; ")}` : ""), !!r.problems.length && !r.added);
      redraw(await get(`/portfolios/${pid}`));
    }
  } });
  const actions = h("div.row", { style: { marginBottom: "16px" } },
    h("button.btn.primary", { onclick: () => fileIn.click() }, "Import MT5 backtest reports…"), fileIn,
    h("a.btn", { href: `/api/portfolios/${pid}/export.zip` }, "Save portfolio setup (.set files)"),
    h("a.btn", { href: `/api/portfolios/${pid}/trades.csv` }, "All trades (CSV)"),
    h("div.spacer"),
    h("button.btn.small", { onclick: async () => { const n = prompt("New name", pf.name); if (n) redraw(await put(`/portfolios/${pid}`, { name: n })); } }, "Rename"),
    h("button.btn.small.danger", { onclick: async () => { if (confirm(`Delete portfolio "${pf.name}"?`)) { await del(`/portfolios/${pid}`); go("#/portfolio"); } } }, "Delete"));
  const body = h("div");
  root.append(actions, body);

  function redraw(next) {
    pf = next;
    body.replaceChildren(strategiesCard(), settingsCard(), ...resultCards());
  }

  function strategiesCard() {
    if (!pf.strategies.length) {
      return h("div.card", empty("No strategies in this portfolio",
        h("span", "Import the HTML reports of MT5 backtests (Strategy Tester > Backtest tab > right-click > Report > HTML), or add candidates from ",
          h("a", { href: "#/stress" }, "Stress test › Candidates · all tests"), ".")));
    }
    const inc = pf.strategies.filter((s) => s.include).length;
    const setInclude = async (map) => redraw(await put(`/portfolios/${pid}`, { include: map }));
    return h("div.card",
      h("div.card-head", h("h2", "Strategies"), h("span.sub", `${inc} of ${pf.strategies.length} take part`),
        h("div.right",
          h("button.btn.small", { onclick: () => setInclude(Object.fromEntries(pf.strategies.map((s) => [s.sid, true]))) }, "Select all"),
          h("button.btn.small", { onclick: () => setInclude(Object.fromEntries(pf.strategies.map((s) => [s.sid, false]))) }, "Deselect all"))),
      table([
        { key: "include", label: "", nosort: true, fmt: (s) => h("input", { type: "checkbox", checked: s.include, onchange: (e) => setInclude({ [s.sid]: e.target.checked }) }) },
        { key: "name", label: "Strategy", fmt: (s) => h("b", s.name) },
        { key: "source", label: "From", fmt: (s) => h("span.muted", s.source === "report" ? "imported report" : `candidate ${s.cid}`) },
        { key: "symbol", label: "Symbol", fmt: (s) => `${s.symbol} ${s.timeframe || ""}` },
        { key: "date_from", label: "Backtest period", fmt: (s) => h("span.mono.small", `${s.date_from} → ${s.date_to}`) },
        { key: "tested_lots", label: "Tested lots", n: true },
        { key: "lot_input", label: "Lot input", nosort: true, fmt: (s) => h("input", { value: s.lot_input, style: { width: "130px" }, title: "Name of the EA input that sets the lot size; the exported .set file writes the sized lots there",
          onchange: async (e) => redraw(await put(`/portfolios/${pid}/strategies/${s.sid}`, { lot_input: e.target.value })) }) },
        { key: "min_lot", label: "Min / step", nosort: true, fmt: (s) => h("span.row", { style: { gap: "4px", flexWrap: "nowrap" } },
          h("input.num", { value: s.min_lot, style: { width: "64px" }, onchange: async (e) => redraw(await put(`/portfolios/${pid}/strategies/${s.sid}`, { min_lot: Number(e.target.value) })) }),
          h("input.num", { value: s.lot_step, style: { width: "64px" }, onchange: async (e) => redraw(await put(`/portfolios/${pid}/strategies/${s.sid}`, { lot_step: Number(e.target.value) })) })) },
        { key: "n_trades", label: "Trades", n: true },
        { key: "rm", label: "", nosort: true, fmt: (s) => h("button.btn.small.ghost", { title: "Remove from the portfolio", onclick: async () => { if (confirm(`Remove ${s.name}?`)) redraw(await del(`/portfolios/${pid}/strategies/${s.sid}`)); } }, "✕") },
      ], pf.strategies, { maxHeight: "420px" }));
  }

  function settingsCard() {
    if (!pf.strategies.length) return h("div");
    const st = { ...pf.result?.settings, ...pf.settings };
    let timer;
    const save = (patch) => { Object.assign(st, patch); clearTimeout(timer); timer = setTimeout(async () => redraw(await put(`/portfolios/${pid}`, { settings: st })), 250); };
    const mode = select([["risk", "Max risk per strategy (% of deposit vs its own max DD)"], ["fixed", "Fixed: tested lots × multiplier"], ["equal", "Equalise the profits"]], st.mode,
      { onchange: (e) => save({ mode: e.target.value }) });
    const ddVal = h("b.mono", `${num(st.dd_target_pct, 1)} %`);
    const slider = h("input", { type: "range", min: 1, max: 50, step: 0.5, value: st.dd_target_pct, style: { width: "260px" },
      oninput: (e) => (ddVal.textContent = `${num(e.target.value, 1)} %`), onchange: (e) => save({ dd_target_pct: Number(e.target.value) }) });
    const nIn = h("input.num", { type: "number", value: Math.min(10, pf.strategies.length), style: { width: "70px" } });
    return h("div.card",
      h("div.card-head", h("h2", "Lot sizes"), h("span.sub", "Every change recalculates the portfolio.")),
      h("div.grid.g4",
        field("Lot size mode", mode),
        field("Deposit", h("input.num", { type: "number", value: st.deposit, onchange: (e) => save({ deposit: Number(e.target.value) }) })),
        st.mode === "fixed"
          ? field("Multiplier", h("input.num", { type: "number", step: "0.1", value: st.multiplier, onchange: (e) => save({ multiplier: Number(e.target.value) }) }))
          : field("Risk per strategy %", h("input.num", { type: "number", step: "0.5", value: st.risk_pct, disabled: st.mode === "equal", onchange: (e) => save({ risk_pct: Number(e.target.value) }) }),
            "Lots = tested lots × deposit × risk % ÷ the strategy's own max drawdown"),
        h("div", { style: { display: "flex", flexDirection: "column", gap: "10px", justifyContent: "flex-end" } },
          checkbox("compounding (lots grow with the balance)", st.compounding, (v) => save({ compounding: v })))),
      h("div.row", { style: { marginTop: "16px" } },
        checkbox("portfolio max drawdown target", st.dd_target_on, (v) => save({ dd_target_on: v })), slider, ddVal,
        h("span.muted.small", `of the deposit · all sizes × ${num(pf.result?.scale ?? 1, 3)}`)),
      h("div.row", { style: { marginTop: "12px" } },
        field("Period from", h("input", { type: "date", value: dateToInput(st.period_from), onchange: (e) => save({ period_from: e.target.value }) })),
        field("Period to", h("input", { type: "date", value: dateToInput(st.period_to), onchange: (e) => save({ period_to: e.target.value }) })),
        h("div.spacer"),
        h("span.muted.small", "strategies"), nIn,
        h("button.btn.primary", { onclick: async (e) => {
          e.target.disabled = true; e.target.textContent = "Searching…";
          const r = await guard(() => post(`/portfolios/${pid}/smoothest`, { n: Number(nIn.value) }));
          if (r) { toast(`Picked the ${nIn.value} strategies that give the smoothest combined curve`); redraw(r); }
        } }, "Find the smoothest portfolio")),
      h("p.hint", "Find the smoothest portfolio adds, one at a time, the strategy that makes the combined curve straightest per unit of drawdown, until it has the number you choose."));
  }

  function resultCards() {
    const res = pf.result;
    if (!res || res.empty) return pf.strategies.length ? [h("div.notice", "Tick at least one strategy to see the portfolio.")] : [];
    const m = res.metrics;
    const out = [];
    out.push(h("div.kpis",
      kpi("Net profit", num(m.profit, 0), `${num(m.net_pct, 1)} % of the deposit`, true),
      kpi("Max drawdown", num(m.max_dd, 0), `${num(m.max_dd_pct_of_deposit, 1)} % of the deposit`),
      kpi("Recovery factor", num(m.recovery_factor)),
      kpi("Sharpe ratio", num(m.sharpe)),
      kpi("Profit factor", num(m.profit_factor)),
      kpi("Per year", num(m.per_year, 0), `${num(m.per_year_pct, 1)} % · ÷ max DD ${num(m.yearly_over_dd)}`),
      kpi("Avg. correlation", num(m.avg_corr), m.avg_corr < 0.1 ? "real diversification" : m.avg_corr < 0.3 ? "fair" : "strategies move together"),
      kpi("Strategies · trades", `${m.strategies} · ${int(m.trades)}`)));
    if (res.notes.length) out.push(h("div.notice", h("b", "Lot size notes: "), res.notes.join(" · ")));
    const series = [{ name: "Portfolio total", points: m.curve.map(([d, v]) => [d, v - res.settings.deposit]), color: "#e8fff0", width: 2.6, bold: true },
      ...res.per_strategy.map((p) => ({ name: p.name, points: m.curve.map(([d], i) => [d, p.curve[i]]), width: 1.2 }))];
    out.push(h("div.card",
      h("div.card-head", h("h2", "Growth curve"), h("span.sub", `${m.date_from} → ${m.date_to} · closed P/L from 0 · total in bold. Hover to name a line, click the legend to hide one.`)),
      lineChart({ series, height: 380, baseline: 0 }),
      h("div.split", { style: { marginTop: "16px" } },
        h("div", h("h3.small.muted.mono", "P/L PER YEAR"), barChart({ labels: Object.keys(m.yearly), values: Object.values(m.yearly), height: 170 })),
        stats([["Months positive / negative", `${m.months_positive} / ${m.months_negative}`], ["Average month", num(m.month_avg, 0)],
          ["Best month", m.month_best ? `${m.month_best[0]} · ${num(m.month_best[1], 0)}` : "–"], ["Worst month", m.month_worst ? `${m.month_worst[0]} · ${num(m.month_worst[1], 0)}` : "–"],
          ["Win rate", num(m.win_rate, 1) + " %"], ["Longest flat period", `${m.longest_flat_days} days`], ["Curve R²", num(m.r2, 3)], ["Expected payoff", num(m.expected_payoff)]]))));
    out.push(h("div.card",
      h("div.card-head", h("h2", "Lot sizes per strategy"), h("span.sub", `${res.settings.mode === "risk" ? `max risk ${res.settings.risk_pct} % per strategy` : res.settings.mode === "fixed" ? `tested lots × ${res.settings.multiplier}` : "equal profits"} on ${num(res.settings.deposit, 0)}${res.settings.dd_target_on ? `, all sizes × ${num(res.scale, 3)} for a ${res.settings.dd_target_pct} % max drawdown` : ""}`)),
      table([
        { key: "name", label: "Strategy", fmt: (p) => h("b", p.name) }, { key: "symbol", label: "Symbol" },
        { key: "lots", label: "Lots", n: true, fmt: (p) => h("b.mono", { style: { color: "var(--green)" } }, String(p.lots)) },
        { key: "tested_lots", label: "Tested lots", n: true }, { key: "lot_input", label: "Writes to input", cls: "mono muted" },
        { key: "net", label: "Net", n: true, fmt: (p) => money(p.net) }, { key: "share_pct", label: "Share %", n: true, fmt: (p) => num(p.share_pct, 1) },
        { key: "max_dd", label: "Own max DD", n: true, fmt: (p) => num(p.max_dd, 0) }, { key: "pf", label: "PF", n: true, fmt: (p) => num(p.pf) },
        { key: "trades", label: "Trades", n: true },
      ], res.per_strategy, { sortKey: "net", maxHeight: "none" })));
    if (res.corr.names.length > 1) {
      out.push(h("div.card",
        h("div.card-head", h("h2", "Correlation matrix"), h("span.sub", "Daily P/L of each pair. 1.00 = they win and lose on the same days; 0 = unrelated; negative = they tend to offset each other. Red = moves together, teal = offsets.")),
        h("div", { style: { overflow: "auto" } }, heatmap(res.corr.names, res.corr.matrix, 0.5))));
    }
    return out;
  }

  redraw(pf);
  return root;
}
