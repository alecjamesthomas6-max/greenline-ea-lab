import { get, post, put } from "../api.js";
import { barChart, lineChart } from "../charts.js";
import {
  badge, checkbox, dateToInput, empty, field, go, guard, h, inputToDate, int, jobMonitor, modal, money, num,
  pageHead, query, select, stats, table, toast,
} from "../ui.js";

const SHORT = { A: "A · Out-of-sample", B: "B · Ticks vs OHLC", C: "C · Perturbation", D: "D · Symbols", E: "E · Costs" };
const TESTS = {
  A: ["Out-of-sample / full history", "Backtests the whole history. The years outside the in-sample window are the real test."],
  B: ["Real ticks vs 1-minute OHLC", "Same strategy on the last months with real ticks and with 1-minute OHLC. Works only on rough data? You see it here."],
  C: ["Parameter perturbation", "Moves every optimised input a little, several times. A robust strategy stays profitable."],
  D: ["Other symbols", "Runs the same settings on other symbols. Optional: many EAs are built for one market."],
  E: ["Higher costs", "Adds extra spread/slippage to every trade of test A. Thin edges disappear."],
};

export async function render() {
  const q = query();
  const runs = (await get("/runs")).filter((r) => r.status === "done");
  const root = h("div");
  const runSel = select([["", "Choose a run…"], ...runs.map((r) => [r.id, `${r.name} · ${r.symbol} ${r.timeframe}`])], q.run || "",
    { style: { width: "320px" }, onchange: (e) => go("#/stress", { run: e.target.value }) });
  root.append(pageHead("2 · Stress test", "Every candidate gets a clear verdict, PASS, CAUTION or FAIL, with the reason written out in plain words.", runSel));
  if (!runs.length) {
    root.append(empty("Nothing to test yet", "Run an optimisation first; its candidates come here.", h("a.btn.primary", { href: "#/optimize?new=1" }, "Go to Optimize")));
    return root;
  }
  if (!q.run) {
    root.append(empty("Choose a run", "Pick the optimisation run whose candidates you want to stress test."));
    return root;
  }
  const run = await get(`/runs/${q.run}`);
  const batches = await get(`/stress?run_id=${run.id}`);
  const tab = q.new ? "new" : q.batch ? "batch" : q.tab || (batches.length ? "overview" : "new");
  root.append(h("div.tabs",
    h("a", { href: `#/stress?run=${run.id}&tab=overview`, class: tab === "overview" ? "active" : "" }, "Candidates · all tests"),
    h("a", { href: `#/stress?run=${run.id}&new=1`, class: tab === "new" ? "active" : "" }, "+ New batch"),
    ...batches.slice(0, 6).map((b, i) => h("a", { href: `#/stress?run=${run.id}&batch=${b.id}`, class: q.batch === b.id ? "active" : "" },
      `Batch ${batches.length - i}`, b.status === "running" ? h("span.count", "running") :
        h("span.count", { title: "pass · caution · fail" }, h("span.pos", b.counts.PASS), " · ", h("span", { style: { color: "var(--amber)" } }, b.counts.CAUTION), " · ", h("span.neg", b.counts.FAIL))))));
  if (tab === "new") root.append(await newBatch(run, q.cids ? q.cids.split(",") : null));
  else if (tab === "batch") root.append(await batchView(run, q.batch));
  else root.append(await overview(run));
  return root;
}

// ------------------------------------------------------------------ new batch
async function newBatch(run, preset) {
  const s = await get("/settings");
  const R = structuredClone(s.rules);
  const ticked = new Set(preset || run.candidates.slice(0, 10).map((c) => c.cid));
  const tests = new Set(Object.keys(TESTS).filter((k) => R[`${k}_enabled`]));
  const histFrom = h("input", { type: "date", value: dateToInput(s.history_start) });
  const histTo = h("input", { type: "date", value: new Date().toISOString().slice(0, 10) });
  const candTable = table([
    { key: "t", label: "", nosort: true, fmt: (c) => h("input", { type: "checkbox", checked: ticked.has(c.cid), onchange: (e) => (e.target.checked ? ticked.add(c.cid) : ticked.delete(c.cid)) }) },
    { key: "cid", label: "Candidate", fmt: (c) => h("b.mono", c.cid) },
    { key: "rf", label: "Recovery", n: true, sort: (c) => c.metrics.recovery_factor, fmt: (c) => num(c.metrics.recovery_factor) },
    { key: "pf", label: "PF", n: true, sort: (c) => c.metrics.profit_factor, fmt: (c) => num(c.metrics.profit_factor) },
    { key: "profit", label: "In-sample profit", n: true, sort: (c) => c.metrics.profit, fmt: (c) => money(c.metrics.profit) },
    { key: "picked_as", label: "Picked as", cls: "muted" },
  ], run.candidates, { maxHeight: "360px" });
  const ruleInput = (k, step = "any") => h("input.num", { type: "number", step, value: R[k], style: { width: "90px" }, onchange: (e) => (R[k] = Number(e.target.value)) });
  const ruleRows = {
    A: [["PF below this = FAIL", "A_fail_min_pf"], ["PF below this = CAUTION", "A_caution_min_pf"], ["Curve R² below = CAUTION", "A_caution_min_r2"],
      ["OOS year losing more than % of net = CAUTION", "A_caution_year_loss_pct"], ["OOS trades/year under % of in-sample = CAUTION", "A_caution_trade_drop_pct"]],
    B: [["Window (months)", "B_window_months"], ["PF ratio ticks/OHLC to PASS", "B_pass_ratio"], ["PF ratio for CAUTION", "B_caution_ratio"]],
    C: [["Variants", "C_variants"], ["Move each input by up to ±%", "C_jitter_pct"], ["% profitable to PASS", "C_pass_profitable_pct"], ["% profitable for CAUTION", "C_caution_profitable_pct"]],
    D: [["% profitable symbols to PASS", "D_pass_profitable_pct"]],
    E: [["Extra points per trade", "E_extra_points"], ["PF after costs to PASS", "E_pass_min_pf"], ["PF after costs for CAUTION", "E_caution_min_pf"]],
  };
  const symbols = h("input", { value: R.D_symbols, onchange: (e) => (R.D_symbols = e.target.value) });
  const testCards = Object.entries(TESTS).map(([k, [name, text]]) => h("div.card", { style: { marginBottom: 0 } },
    h("div.card-head", h("h2", checkbox(`${k} · ${name}`, tests.has(k), (v) => (v ? tests.add(k) : tests.delete(k)))), h("span.sub", text)),
    h("div.grid.g3", ruleRows[k].map(([lab, key]) => field(lab, ruleInput(key))), k === "D" ? field("Symbols (comma separated)", symbols) : null)));
  const start = h("button.btn.primary.big", { onclick: async () => {
    start.disabled = true;
    const r = await guard(() => post("/stress", { run_id: run.id, cids: [...ticked], tests: [...tests].sort(),
      overrides: { rules: R, history_from: inputToDate(histFrom.value), history_to: inputToDate(histTo.value) } }));
    start.disabled = false;
    if (r) go("#/stress", { run: run.id, batch: r.batch_id });
  } }, "▶  Start the stress tests");
  return h("div",
    h("div.card", h("div.card-head", h("h2", h("span.n", "1"), "Candidates to test"), h("span.sub", `${run.candidates.length} candidates in ${run.name}`)), candTable),
    h("div.card", h("div.card-head", h("h2", h("span.n", "2"), "History window"), h("span.sub", `In-sample was ${run.is_from} → ${run.is_to}. Everything else in this window is out-of-sample.`)),
      h("div.grid.g4", field("History from", histFrom), field("History to", histTo))),
    h("div.card-head", h("h2", h("span.n", "3"), "Tests and verdict rules"), h("span.sub", "Defaults come from Settings; changes here apply to this batch only.")),
    h("div.grid.g2", { style: { marginBottom: "18px" } }, testCards),
    h("div.row", { style: { justifyContent: "flex-end" } }, start));
}

// ------------------------------------------------------------------ batch view (scorecard)
async function batchView(run, bid) {
  const b = await get(`/stress/${bid}`);
  const box = h("div");
  if (b.status === "running" && b.job_id) {
    box.append(jobMonitor(b.job_id, { title: "Stress tests running", onDone: () => setTimeout(() => location.reload(), 500) }));
  }
  box.append(scorecard(run, b));
  return box;
}

function testCell(t) {
  if (!t) return h("span.dim", "–");
  const fail = t.verdict === "FAIL" || t.verdict === "ERROR";
  return h("div.cell-test", h("div", badge(t.verdict), t.shape ? h("span.badge.grade", { style: { marginLeft: "6px" } }, "shape " + t.shape.grade) : null),
    h("div.sum", t.summary || ""), ...(t.reasons || []).map((r) => h("div", { class: "why" + (fail ? " f" : "") }, "· " + r)));
}

function scorecard(run, b) {
  const rows = b.cids.map((cid) => ({ cid, ...(b.results[cid] || {}), cand: run.candidates.find((c) => c.cid === cid) }));
  const R = b.rules;
  const verdictRules = h("details", h("summary", "Verdict rules of this batch"), h("p.hint",
    `A: PF ≥ ${R.A_fail_min_pf} (FAIL below), ≥ ${R.A_caution_min_pf} for PASS, R² ≥ ${R.A_caution_min_r2}, no OOS year losing > ${R.A_caution_year_loss_pct}% of net, OOS net > 0. `,
    `B: PF ticks/OHLC ≥ ${R.B_pass_ratio} PASS, ≥ ${R.B_caution_ratio} CAUTION, over the last ${R.B_window_months} months. `,
    `C: ≥ ${R.C_pass_profitable_pct}% of ${R.C_variants} variants (±${R.C_jitter_pct}%) profitable PASS, ≥ ${R.C_caution_profitable_pct}% CAUTION. `,
    `D: ≥ ${R.D_pass_profitable_pct}% of ${R.D_symbols} profitable. `,
    `E: +${R.E_extra_points} pts/trade, PF ≥ ${R.E_pass_min_pf} PASS, ≥ ${R.E_caution_min_pf} CAUTION. `,
    `History ${b.history_from} → ${b.history_to}. Duplicates: daily correlation ≥ ${R.dup_corr}.`));
  const cols = [
    { key: "cid", label: "Candidate", fmt: (r) => h("div", h("b.mono", r.cid), h("div.small.muted", `${run.symbol} ${run.timeframe}`)) },
    { key: "overall", label: "Overall", sort: (r) => ({ PASS: 0, CAUTION: 1, FAIL: 2, ERROR: 3 })[r.overall] ?? 4, fmt: (r) => r.overall ? badge(r.overall) : h("span.dim", "waiting") },
    ...b.tests.map((k) => ({ key: k, label: `${k} · ${TESTS[k][0]}`, nosort: true, fmt: (r) => testCell(r.tests?.[k]) })),
    { key: "dup", label: "Duplicate of", fmt: (r) => r.duplicate_of ? h("span.badge.CAUTION", `${r.duplicate_of.cid} · ${num(r.duplicate_of.corr)}`) : h("span.dim", "independent") },
  ];
  const counts = { PASS: 0, CAUTION: 0, FAIL: 0 };
  rows.forEach((r) => { if (counts[r.overall] != null) counts[r.overall]++; });
  return h("div.card",
    h("div.card-head", h("h2", "Scorecard"), badge(b.status === "done" ? "PASS" : "info", b.status === "done" ? "finished" : "running"),
      h("span.sub", `${b.cids.length} candidates · ${counts.PASS} pass · ${counts.CAUTION} caution · ${counts.FAIL} fail. Click a row for the full dossier.`),
      h("div.right", h("a.btn.small", { href: `#/stress?run=${run.id}&tab=overview` }, "All candidates →"))),
    verdictRules,
    h("div", { style: { marginTop: "12px" } }, table(cols, rows, { maxHeight: "none", onRow: (r) => dossier(run, b, r) })));
}

function dossier(run, b, r) {
  const t = r.tests || {};
  const body = h("div");
  const cand = r.cand || {};
  const params = Object.entries(cand.params || {}).filter(([k]) => run.inputs.find((i) => i.name === k && i.optimize));
  body.append(h("p.hint", h("b", "Optimised inputs: "), params.map(([k, v]) => `${k} ${v}`).join(" · ")));
  const note = h("textarea", { placeholder: "Why you kept or dropped this strategy. Saved with the candidate.", value: cand.note || "" });
  body.append(field("Note", note), h("div.row", { style: { margin: "8px 0 16px" } },
    h("button.btn.small", { onclick: () => guard(() => put(`/runs/${run.id}/candidates/${r.cid}/note`, { note: note.value }), "Note saved") }, "Save note"),
    h("a.btn.small", { href: `/api/runs/${run.id}/candidates/${r.cid}/set` }, "Download .set"),
    h("a.btn.small", { href: `#/finetune?run=${run.id}&cid=${r.cid}&new=1` }, "Finetune this →")));
  if (t.A && t.A.metrics) {
    const m = t.A.metrics;
    body.append(h("div.card",
      h("div.card-head", h("h2", "A · Out-of-sample / full history"), badge(t.A.verdict), h("span.badge.grade", "shape " + t.A.shape.grade)),
      lineChart({ series: [{ name: "Balance", points: m.curve, fill: true, width: 1.8 }], height: 260, bands: [{ from: run.is_from.replaceAll(".", "-"), to: run.is_to.replaceAll(".", "-"), label: "in-sample" }] }),
      h("p.hint", h("b", `Shape grade ${t.A.shape.grade} (score ${t.A.shape.score}/100): `), t.A.shape.text, ". ",
        Object.entries(t.A.shape.parts).map(([k, v]) => `${k.replace("_", " ")} ${v}`).join(" · ")),
      h("div.split", { style: { marginTop: "14px" } },
        stats([["Net profit", money(m.profit, 2)], ["Profit factor", num(m.profit_factor)], ["Recovery factor", num(m.recovery_factor)],
          ["Expected payoff", num(m.expected_payoff)], ["Sharpe ratio", num(m.sharpe)], ["Max drawdown", `${num(m.max_dd)} (${num(m.equity_dd_pct)}%)`],
          ["Trades", int(m.trades)], ["Win rate", num(m.win_rate, 1) + "%"], ["Curve R²", num(m.r2, 3)], ["Longest losing streak", int(m.longest_losing_streak)],
          ["Out-of-sample net", money(t.A.oos_net, 2)], ["Trades/year IS → OOS", `${t.A.is_tpy} → ${t.A.oos_tpy}`], ["Window", `${m.date_from} → ${m.date_to}`]]),
        h("div", barChart({ labels: Object.keys(m.yearly), values: Object.values(m.yearly), tags: m.yearly_tags || {}, height: 200 }),
          table([{ key: "y", label: "Year" }, { key: "p", label: "P/L", n: true, fmt: (x) => money(x.p, 2) }, { key: "tag", label: "", cls: "muted" }],
            Object.entries(m.yearly).map(([y, p]) => ({ y, p, tag: (m.yearly_tags || {})[y] })), { maxHeight: "220px" })))));
  }
  if (t.B && t.B.ohlc) {
    body.append(h("div.card", h("div.card-head", h("h2", "B · Real ticks vs 1-minute OHLC"), badge(t.B.verdict), h("span.sub", t.B.summary)),
      lineChart({ series: [{ name: "1-minute OHLC", points: t.B.ohlc.curve, color: "#3ee6d0" }, { name: "Real ticks", points: t.B.ticks.curve, color: "#00ff41" }], height: 240 }),
      table([{ key: "k", label: "" }, { key: "o", label: "OHLC", n: true }, { key: "t", label: "Real ticks", n: true }], [
        { k: "Net", o: num(t.B.ohlc.profit), t: num(t.B.ticks.profit) }, { k: "Profit factor", o: num(t.B.ohlc.profit_factor), t: num(t.B.ticks.profit_factor) },
        { k: "Trades", o: int(t.B.ohlc.trades), t: int(t.B.ticks.trades) }, { k: "Win rate %", o: num(t.B.ohlc.win_rate, 1), t: num(t.B.ticks.win_rate, 1) },
        { k: "Max DD", o: num(t.B.ohlc.max_dd), t: num(t.B.ticks.max_dd) }])));
  }
  if (t.C && t.C.variants) {
    body.append(h("div.card", h("div.card-head", h("h2", "C · Parameter perturbation"), badge(t.C.verdict), h("span.sub", t.C.summary)),
      lineChart({ series: t.C.variants.filter((v) => v.curve?.length).map((v) => ({ name: `variant ${v.k + 1}`, points: v.curve, width: 1.2, color: v.net > 0 ? "#00ff41" : "#ff5c5c", opacity: 0.7 })), height: 220, legend: false }),
      table([{ key: "k", label: "#", fmt: (v) => v.k + 1 }, { key: "net", label: "Net", n: true, fmt: (v) => money(v.net) }, { key: "pf", label: "PF", n: true, fmt: (v) => num(v.pf) },
        { key: "trades", label: "Trades", n: true },
        { key: "vals", label: "Inputs", cls: "muted small", fmt: (v) => params.map(([k]) => `${k.replace(/^Inp/, "")} ${v.values[k]}`).join(" · ") }], t.C.variants, { maxHeight: "260px" })));
  }
  if (t.D && t.D.symbols) {
    body.append(h("div.card", h("div.card-head", h("h2", "D · Other symbols"), badge(t.D.verdict), h("span.sub", `${t.D.profitable_pct}% profitable`)),
      table([{ key: "symbol", label: "Symbol" }, { key: "net", label: "Net", n: true, fmt: (x) => x.error ? h("span.neg", "error") : money(x.net) },
        { key: "pf", label: "PF", n: true, fmt: (x) => num(x.pf) }, { key: "trades", label: "Trades", n: true }], t.D.symbols)));
  }
  if (t.E) {
    body.append(h("div.card", h("div.card-head", h("h2", "E · Higher costs"), badge(t.E.verdict), h("span.sub", t.E.summary)),
      t.A?.metrics ? lineChart({ series: [{ name: "As tested", points: t.A.metrics.curve, color: "#3ee6d0" }, { name: `+${b.rules.E_extra_points} pts per trade`, points: t.E.curve, color: "#ffc53d" }], height: 220 }) : null));
  }
  modal(`${r.cid} · ${run.name}  ${r.overall ? "· " + r.overall : ""}`, body);
}

// ------------------------------------------------------------------ overview across batches
async function overview(run) {
  const rows = await get(`/runs/${run.id}/overview`);
  const tested = rows.filter((r) => Object.keys(r.tests).length);
  if (!tested.length) return empty("No results yet", "Start a batch to test the candidates.", h("a.btn.primary", { href: `#/stress?run=${run.id}&new=1` }, "+ New batch"));
  const marked = new Set(tested.filter((r) => r.overall === "PASS").map((r) => r.cid));
  const addBtn = h("button.btn.primary");
  const tuneBtn = h("button.btn");
  const upd = () => { addBtn.textContent = `Add the marked to a portfolio (${marked.size})`; addBtn.disabled = !marked.size; tuneBtn.textContent = `Extra tests on the marked (${marked.size})`; tuneBtn.disabled = !marked.size; };
  upd();
  tuneBtn.onclick = () => go("#/stress", { run: run.id, new: 1, cids: [...marked].join(",") });
  addBtn.onclick = () => addToPortfolio(run, [...marked]);
  const keys = ["A", "B", "C", "D", "E"].filter((k) => tested.some((r) => r.tests[k]));
  const cols = [
    { key: "m", label: "", nosort: true, fmt: (r) => h("input", { type: "checkbox", checked: marked.has(r.cid), onchange: (e) => { e.target.checked ? marked.add(r.cid) : marked.delete(r.cid); upd(); } }) },
    { key: "cid", label: "Strategy", fmt: (r) => h("div", h("b.mono", r.cid), h("span.small.muted", ` ${r.symbol} ${r.timeframe}`)) },
    { key: "pass", label: "Pass", n: true },
    { key: "overall", label: "Overall", sort: (r) => ({ PASS: 0, CAUTION: 1, FAIL: 2, ERROR: 3 })[r.overall] ?? 4, fmt: (r) => badge(r.overall) },
    ...keys.map((k) => ({ key: k, label: SHORT[k], title: TESTS[k][0], sort: (r) => ({ PASS: 0, CAUTION: 1, FAIL: 2, ERROR: 3 })[r.tests[k]?.verdict] ?? 4,
      fmt: (r) => r.tests[k] ? h("span", { title: r.tests[k].summary }, badge(r.tests[k].verdict)) : h("span.dim", "–") })),
    { key: "dup", label: "Duplicate", fmt: (r) => r.duplicate_of ? h("span.small.muted", `of ${r.duplicate_of.cid}`) : "" },
    { key: "note", label: "Note", cls: "muted small" },
    { key: "go", label: "", nosort: true, fmt: (r) => h("span.row", { style: { gap: "6px", flexWrap: "nowrap" } },
      h("a.btn.small", { href: `#/stress?run=${run.id}&batch=${r.tests[keys[0]]?.batch}` }, "Scorecard"),
      h("a.btn.small", { href: `#/finetune?run=${run.id}&cid=${r.cid}&new=1` }, "Finetune")) },
  ];
  return h("div.card",
    h("div.card-head", h("h2", "Candidates · all tests"), h("span.sub", "One row per strategy with the latest result of every test across all batches. Strategies that passed are marked."),
      h("div.right", h("button.btn.small", { onclick: (e) => { tested.forEach((r) => marked.add(r.cid)); upd(); e.target.closest(".card").querySelectorAll("tbody input").forEach((c) => (c.checked = true)); } }, "Mark all"),
        h("button.btn.small", { onclick: (e) => { marked.clear(); upd(); e.target.closest(".card").querySelectorAll("tbody input").forEach((c) => (c.checked = false)); } }, "Unmark all"),
        tuneBtn, addBtn)),
    table(cols, tested, { sortKey: "overall", desc: false, maxHeight: "none" }));
}

async function addToPortfolio(run, cids) {
  const pfs = await get("/portfolios");
  const sel = select([["__new", "+ New portfolio"], ...pfs.map((p) => [p.id, `${p.name} (${p.strategies})`])], pfs[0]?.id || "__new");
  const name = h("input", { value: `${run.name} portfolio` });
  const close = modal("Add to a portfolio", h("div",
    h("p.hint", `${cids.length} strategies are backtested over the full history and added with those trades.`),
    h("div.grid.g2", { style: { margin: "14px 0" } }, field("Portfolio", sel), field("Name for a new portfolio", name)),
    h("div.row", { style: { justifyContent: "flex-end" } }, h("button.btn.primary", { onclick: async () => {
      let pid = sel.value;
      if (pid === "__new") { const p = await guard(() => post("/portfolios", { name: name.value })); if (!p) return; pid = p.id; }
      const r = await guard(() => post(`/portfolios/${pid}/add_candidates`, { run_id: run.id, cids }));
      if (r) { close(); toast("Backtesting the strategies for the portfolio…"); go("#/portfolio", { pf: pid, job: r.job_id }); }
    } }, "Add"))), { wide: false });
}
