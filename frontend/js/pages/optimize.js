import { del, get, post, upload } from "../api.js";
import {
  badge, checkbox, dateToInput, empty, field, go, guard, h, inputToDate, int, jobMonitor, modal, money, num,
  pageHead, query, select, setQuery, table, toast,
} from "../ui.js";

let META = null;

export async function render() {
  META = META || (await get("/meta"));
  const q = query();
  const runs = await get("/runs");
  const root = h("div");
  const runSel = select([["", runs.length ? "Choose a run…" : "No runs yet"], ...runs.map((r) => [r.id, `${r.name} · ${r.symbol} ${r.timeframe}`])], q.run || "",
    { style: { width: "320px" }, onchange: (e) => go("#/optimize", { run: e.target.value }) });
  root.append(pageHead("1 · Optimize",
    "Pick an in-sample period and the inputs to optimise. The optimiser only sees that window; every year outside it stays untouched for the stress tests.",
    runSel,
    h("a.btn", { href: "#/optimize?new=1" }, "+ New optimisation"),
    h("button.btn", { onclick: importDialog }, "Import MT5 results")));
  if (q.new || (!q.run && !runs.length)) root.append(await newForm());
  else if (q.run) root.append(await runView(q.run, q.tab || "candidates"));
  else root.append(empty("Choose a run", "Pick a run above, or start a new optimisation.", h("a.btn.primary", { href: "#/optimize?new=1" }, "+ New optimisation")));
  return root;
}

// ------------------------------------------------------------------ new run form
async function newForm() {
  const s = await get("/settings");
  const demo = s.demo_mode;
  let inputs = demo ? structuredClone(META.demo_inputs) : [];
  const today = new Date();
  const isTo = new Date(today.getFullYear() - 2, 11, 31).toISOString().slice(0, 10);
  const isFrom = new Date(today.getFullYear() - 6, 0, 1).toISOString().slice(0, 10);
  const f = {
    name: h("input", { placeholder: "e.g. Breakout EURUSD H1 v1", value: demo ? "Demo breakout EURUSD" : "" }),
    expert: h("input", { value: demo ? META.demo_expert : "", placeholder: "e.g. Advisors\\MyEA.ex5 (relative to MQL5\\Experts)" }),
    symbol: h("input", { value: demo ? "EURUSD" : "", placeholder: "e.g. EURUSD" }),
    timeframe: select(META.timeframes, "H1"),
    is_from: h("input", { type: "date", value: isFrom }),
    is_to: h("input", { type: "date", value: isTo }),
    model: select(Object.entries(META.models), "ohlc_m1"),
    optimization: select([["genetic", "Fast genetic algorithm"], ["complete", "Slow complete algorithm"]], "genetic"),
    criterion: select(Object.entries(META.criteria), "recovery_factor"),
    agents: select([["local", "Local agents only (this PC)"], ["local+cloud", "Local + MQL5 Cloud Network"], ["cloud", "MQL5 Cloud Network only"]], "local"),
    deposit: h("input.num", { type: "number", value: s.deposit }),
    currency: h("input", { value: s.currency }),
    leverage: h("input.num", { type: "number", value: s.leverage }),
  };
  const filt = {
    min_trades_per_year: h("input.num", { type: "number", value: 20 }),
    min_pf: h("input.num", { type: "number", step: "0.05", value: 1.1 }),
    max_equity_dd_pct: h("input.num", { type: "number", value: 50 }),
    families: h("input.num", { type: "number", value: 20 }),
    different: h("input.num", { type: "number", value: 5 }),
    family_radius: h("input.num", { type: "number", step: "0.01", value: 0.2 }),
  };
  const inputsBox = h("div");
  const combos = h("span.badge.info");
  function drawInputs() {
    if (!inputs.length) {
      inputsBox.replaceChildren(empty("No inputs yet", "Upload the EA's .set file (save it from the tester's Inputs tab) to list its inputs here."));
      combos.textContent = "0 combinations";
      return;
    }
    const count = () => {
      let n = 1;
      for (const i of inputs) if (i.optimize && i.kind !== "string") {
        if (i.kind === "bool") n *= 2; else n *= Math.max(1, Math.floor((Number(i.stop) - Number(i.start)) / (Number(i.step) || 1) + 1e-9) + 1);
      }
      combos.textContent = `${n.toLocaleString()} combinations`;
    };
    const cell = (i, k) => i.kind === "string" || (i.kind === "bool" && k !== "value") || (k !== "value" && i.start === undefined)
      ? h("span.dim", "–")
      : h("input.num", { value: i[k] ?? "", style: { width: "110px" }, oninput: (e) => { i[k] = e.target.value === "" ? "" : Number(e.target.value); count(); } });
    inputsBox.replaceChildren(table([
      { key: "optimize", label: "Optimise", nosort: true, fmt: (i) => i.kind === "string" ? h("span.dim", "–") : h("input", { type: "checkbox", checked: i.optimize, onchange: (e) => { i.optimize = e.target.checked; count(); } }) },
      { key: "name", label: "Input", fmt: (i) => h("span.mono", i.name) },
      { key: "value", label: "Value", nosort: true, fmt: (i) => i.kind === "string" ? h("input", { value: i.value, style: { width: "140px" }, oninput: (e) => (i.value = e.target.value) }) : cell(i, "value") },
      { key: "start", label: "Start", nosort: true, fmt: (i) => cell(i, "start") },
      { key: "step", label: "Step", nosort: true, fmt: (i) => cell(i, "step") },
      { key: "stop", label: "Stop", nosort: true, fmt: (i) => cell(i, "stop") },
      { key: "kind", label: "Type", cls: "muted" },
    ], inputs, { maxHeight: "420px" }));
    count();
  }
  drawInputs();
  const setFile = h("input", { type: "file", accept: ".set,.txt", onchange: async (e) => {
    const file = e.target.files[0];
    if (!file) return;
    const r = await guard(() => upload("/setfile/parse", { file }));
    if (r) { inputs = r.inputs; drawInputs(); toast(`${inputs.length} inputs loaded from ${file.name}`); }
  } });
  const start = h("button.btn.primary.big", { onclick: async () => {
    const body = {
      name: f.name.value || `${f.symbol.value} ${f.timeframe.value}`, expert: f.expert.value, symbol: f.symbol.value.trim(),
      timeframe: f.timeframe.value, is_from: inputToDate(f.is_from.value), is_to: inputToDate(f.is_to.value),
      model: f.model.value, optimization: f.optimization.value, criterion: f.criterion.value, agents: f.agents.value,
      deposit: Number(f.deposit.value), currency: f.currency.value, leverage: Number(f.leverage.value), inputs,
      filters: Object.fromEntries(Object.entries(filt).map(([k, el]) => [k, Number(el.value)])),
    };
    if (!body.expert || !body.symbol) return toast("Fill in the Expert and the symbol.", true);
    start.disabled = true;
    const r = await guard(() => post("/runs", body));
    start.disabled = false;
    if (r) go("#/optimize", { run: r.run_id });
  } }, "▶  Start optimisation");
  return h("div",
    h("div.card",
      h("div.card-head", h("h2", h("span.n", "1"), "Test settings")),
      h("div.grid.g4",
        field("Run name", f.name), field("Expert", f.expert, "Path under MQL5\\Experts, as in the tester"),
        field("Symbol", f.symbol), field("Timeframe", f.timeframe),
        field("In-sample from", f.is_from), field("In-sample to", f.is_to),
        field("Modelling", f.model), field("Optimisation", f.optimization),
        field("Criterion", f.criterion), field("Testing agents", f.agents),
        field("Deposit", f.deposit), field("Currency", f.currency), field("Leverage", f.leverage)),
      h("p.hint", "The optimiser only sees the in-sample window. Everything outside it stays available as out-of-sample data for the tests that follow.")),
    h("div.card",
      h("div.card-head", h("h2", h("span.n", "2"), "Inputs to optimise"), h("span.sub", "Tick the inputs to optimise and set their ranges."),
        h("div.right", combos, field("Upload a .set file", setFile),
          demo ? h("button.btn.small", { onclick: () => { inputs = structuredClone(META.demo_inputs); drawInputs(); } }, "Use the demo EA") : null)),
      inputsBox),
    h("div.card",
      h("div.card-head", h("h2", h("span.n", "3"), "Picking candidates"), h("span.sub", "How the best passes are chosen once the optimisation is done. You can change these later and re-pick.")),
      h("div.grid.g3",
        field("Min trades per year", filt.min_trades_per_year, "Passes trading less than this are dropped"),
        field("Min profit factor", filt.min_pf),
        field("Max equity drawdown %", filt.max_equity_dd_pct),
        field("Families to pick from", filt.families, "The best pass of each of the strongest families"),
        field("Extra 'different' picks", filt.different, "Passes far away from everything picked, for variety"),
        field("Family radius", filt.family_radius, "How close inputs must be (0-1 of each range) to count as the same family"))),
    h("div.row", { style: { justifyContent: "flex-end" } }, start));
}

// ------------------------------------------------------------------ run view
async function runView(id, tab) {
  const run = await get(`/runs/${id}`);
  const box = h("div");
  if (run.status === "running" && run.job_id) {
    box.append(h("div.notice.info", `Optimising ${run.symbol} ${run.timeframe} from ${run.is_from} to ${run.is_to}. Candidates appear here when it is done.`));
    box.append(jobMonitor(run.job_id, { title: "Optimisation running", onDone: () => setTimeout(() => location.reload(), 600) }));
    return box;
  }
  if (run.status !== "done") {
    box.append(h("div.notice.err", "This run did not finish. Check the Expert path and symbol, then start it again."),
      h("button.btn.danger", { onclick: async () => { await del(`/runs/${id}`); go("#/optimize"); } }, "Delete run"));
    return box;
  }
  const sm = run.summary || {};
  box.append(h("div.kpis",
    h("div.kpi", h("div.k", "Passes"), h("div.v", int(sm.passes))),
    h("div.kpi", h("div.k", "No trades"), h("div.v", int(sm.no_trades || 0))),
    h("div.kpi", h("div.k", "Losing"), h("div.v", int(sm.losing))),
    h("div.kpi", h("div.k", "Failed filters"), h("div.v", int((sm.failed || 0) + (sm.below_floor || 0)))),
    h("div.kpi", h("div.k", "Eligible"), h("div.v", int(sm.eligible)), h("div.s", `${int(sm.families)} families`)),
    h("div.kpi.hl", h("div.k", "Candidates"), h("div.v", int(run.candidates.length)), h("div.s", "picked automatically"))));
  if (sm.hint) {
    const diagBox = h("div");
    box.append(h("div.notice", h("b", "Check this: "), sm.hint,
      h("div.row", { style: { marginTop: "10px" } },
        h("button.btn.small", { onclick: async (e) => {
          e.target.disabled = true;
          const r = await guard(() => post(`/runs/${id}/diagnose`));
          if (!r) { e.target.disabled = false; return; }
          diagBox.replaceChildren(jobMonitor(r.job_id, { title: "One test backtest", onDone: (j) => {
            const x = j.result || {};
            diagBox.replaceChildren(h("div.card",
              h("div.card-head", h("h2", "Test backtest result"), badge(x.trades ? "PASS" : "FAIL", `${x.trades || 0} trades`), h("span.sub", x.trades ? `net ${num(x.net)}: the EA trades with the .set values, so check the ranges you optimised` : "the EA opened no trades with the .set values either")),
              j.error ? h("div.notice.err", j.error) : null,
              x.log ? h("div", h("h3.small.muted.mono", "LAST LINES OF MT5'S LOGS (the EA's own messages are here)"), h("pre.log", { style: { maxHeight: "320px", color: "var(--text)" } }, x.log)) : null,
              h("details", h("summary", "The tester settings used (.ini)"), h("pre.log", { style: { maxHeight: "300px" } }, x.ini || ""))));
          } }));
        } }, "Run one test backtest and show MT5's log"),
        h("a.btn.small", { href: `/api/runs/${id}/ini`, target: "_blank" }, "View the tester settings (.ini)"),
        h("a.btn.small", { href: `/api/runs/${id}/set` }, "Download the inputs as sent (.set)"))), diagBox);
  }
  box.append(h("p.hint", { style: { margin: "-6px 0 16px" } }, sm.text || "",
    ` In-sample ${run.is_from} → ${run.is_to} · ${META.models[run.model] || run.model} · ${META.criteria[run.criterion] || run.criterion}.`));
  const tabs = [["candidates", `Candidates`, run.candidates.length], ["passes", "All passes", sm.passes], ["setup", "Setup", null]];
  box.append(h("div.tabs", tabs.map(([k, t, c]) => h("a", { href: `#/optimize?run=${id}&tab=${k}`, class: tab === k ? "active" : "" }, t, c != null ? h("span.count", int(c)) : null))));
  if (tab === "passes") box.append(await passesView(run));
  else if (tab === "setup") box.append(setupView(run));
  else box.append(candidatesView(run));
  return box;
}

function candidatesView(run) {
  const ticked = new Set(run.candidates.slice(0, 10).map((c) => c.cid));
  const stressBtn = h("button.btn.primary");
  const upd = () => { stressBtn.textContent = `Stress test the ticked (${ticked.size}) →`; stressBtn.disabled = !ticked.size; };
  stressBtn.onclick = () => go("#/stress", { run: run.id, cids: [...ticked].join(","), new: 1 });
  upd();
  const optNames = run.inputs.filter((i) => i.optimize).map((i) => i.name);
  const cols = [
    { key: "tick", label: "", nosort: true, fmt: (c) => h("input", { type: "checkbox", checked: ticked.has(c.cid), onchange: (e) => { e.target.checked ? ticked.add(c.cid) : ticked.delete(c.cid); upd(); } }) },
    { key: "cid", label: "Candidate", fmt: (c) => h("span", h("b.mono", c.cid), c.different ? h("span.badge.info", { style: { marginLeft: "6px" } }, "different") : null, c.source === "finetune" ? h("span.badge.info", { style: { marginLeft: "6px" } }, "tuned") : null) },
    { key: "pass", label: "Pass", n: true },
    { key: "rf", label: "Recovery", n: true, sort: (c) => c.metrics.recovery_factor, fmt: (c) => num(c.metrics.recovery_factor) },
    { key: "pf", label: "PF", n: true, sort: (c) => c.metrics.profit_factor, fmt: (c) => num(c.metrics.profit_factor) },
    { key: "profit", label: "Profit", n: true, sort: (c) => c.metrics.profit, fmt: (c) => money(c.metrics.profit) },
    { key: "dd", label: "Eq DD %", n: true, sort: (c) => c.metrics.equity_dd_pct, fmt: (c) => num(c.metrics.equity_dd_pct) },
    { key: "trades", label: "Trades", n: true, sort: (c) => c.metrics.trades, fmt: (c) => int(c.metrics.trades) },
    { key: "sharpe", label: "Sharpe", n: true, sort: (c) => c.metrics.sharpe, fmt: (c) => num(c.metrics.sharpe) },
    { key: "family", label: "Family", fmt: (c) => h("span.mono", `${c.family} ×${c.members}`) },
    { key: "picked_as", label: "Picked as", cls: "muted" },
    ...optNames.map((n) => ({ key: "p_" + n, label: n.replace(/^Inp/, ""), n: true, sort: (c) => c.params[n], fmt: (c) => String(c.params[n] ?? "–") })),
    { key: "set", label: "", nosort: true, fmt: (c) => h("a.btn.small", { href: `/api/runs/${run.id}/candidates/${c.cid}/set`, title: "Download this candidate's .set file" }, ".set") },
  ];
  const repick = h("details", h("summary", "Change how candidates are picked"), repickForm(run));
  return h("div.card",
    h("div.card-head", h("h2", "Candidates"), h("span.sub", "The strongest pass of each family of similar passes, plus a few that are most different from the rest."),
      h("div.right", h("button.btn.small", { onclick: (e) => { ticked.clear(); upd(); e.target.closest(".card").querySelectorAll("tbody input[type=checkbox]").forEach((c) => (c.checked = false)); } }, "Untick all"), stressBtn)),
    table(cols, run.candidates, { maxHeight: "560px" }),
    h("div", { style: { marginTop: "12px" } }, repick));
}

function repickForm(run) {
  const f = run.filters || {};
  const els = {
    min_trades_per_year: h("input.num", { type: "number", value: f.min_trades_per_year ?? 20 }),
    min_pf: h("input.num", { type: "number", step: "0.05", value: f.min_pf ?? 1.1 }),
    max_equity_dd_pct: h("input.num", { type: "number", value: f.max_equity_dd_pct ?? 50 }),
    families: h("input.num", { type: "number", value: f.families ?? 20 }),
    different: h("input.num", { type: "number", value: f.different ?? 5 }),
    family_radius: h("input.num", { type: "number", step: "0.01", value: f.family_radius ?? 0.2 }),
  };
  return h("div", { style: { marginTop: "10px" } },
    h("div.grid.g3",
      field("Min trades per year", els.min_trades_per_year), field("Min profit factor", els.min_pf),
      field("Max equity drawdown %", els.max_equity_dd_pct), field("Families", els.families),
      field("Different picks", els.different), field("Family radius", els.family_radius)),
    h("div.row", { style: { marginTop: "12px" } }, h("button.btn", { onclick: async () => {
      const body = Object.fromEntries(Object.entries(els).map(([k, el]) => [k, Number(el.value)]));
      if (await guard(() => post(`/runs/${run.id}/repick`, body), "Candidates picked again")) location.reload();
    } }, "Pick again"), h("span.hint", "Finetuned candidates you accepted are kept.")));
}

async function passesView(run) {
  const state = { sort: "result", desc: true, min_trades: 0, profitable: false };
  const box = h("div");
  const optNames = run.inputs.filter((i) => i.optimize).map((i) => i.name);
  async function load() {
    const r = await get(`/runs/${run.id}/passes?sort=${state.sort}&desc=${state.desc}&min_trades=${state.min_trades}&profitable=${state.profitable}&limit=500`);
    const cols = [
      { key: "pass", label: "Pass", n: true },
      { key: "result", label: "Result", n: true, fmt: (p) => num(p.result) },
      { key: "profit", label: "Profit", n: true, fmt: (p) => money(p.profit) },
      { key: "expected_payoff", label: "Exp. payoff", n: true, fmt: (p) => num(p.expected_payoff) },
      { key: "profit_factor", label: "PF", n: true, fmt: (p) => num(p.profit_factor) },
      { key: "recovery_factor", label: "Recovery", n: true, fmt: (p) => num(p.recovery_factor) },
      { key: "sharpe", label: "Sharpe", n: true, fmt: (p) => num(p.sharpe) },
      { key: "equity_dd_pct", label: "Eq DD %", n: true, fmt: (p) => num(p.equity_dd_pct) },
      { key: "trades", label: "Trades", n: true },
      { key: "family", label: "Family", cls: "mono muted" },
      ...optNames.map((n) => ({ key: "p_" + n, label: n.replace(/^Inp/, ""), n: true, sort: (p) => p.params[n], fmt: (p) => String(p.params[n] ?? "–") })),
    ];
    box.replaceChildren(h("p.hint", `${int(r.filtered)} of ${int(r.total)} passes match; showing the top ${Math.min(500, r.filtered)}.`),
      table(cols, r.rows, { maxHeight: "600px" }));
  }
  const sortSel = select([["result", "Result (criterion)"], ["profit", "Profit"], ["profit_factor", "Profit factor"], ["recovery_factor", "Recovery factor"], ["sharpe", "Sharpe"], ["trades", "Trades"], ["equity_dd_pct", "Equity DD %"]], "result",
    { style: { width: "200px" }, onchange: (e) => { state.sort = e.target.value; load(); } });
  const minT = h("input.num", { type: "number", value: 0, style: { width: "100px" }, onchange: (e) => { state.min_trades = Number(e.target.value); load(); } });
  const card = h("div.card",
    h("div.card-head", h("h2", "All passes"),
      h("div.right", h("span.muted.small", "Sort by"), sortSel,
        h("span.muted.small", "min trades"), minT,
        checkbox("profitable only", false, (v) => { state.profitable = v; load(); }),
        h("a.btn.small", { href: `/api/runs/${run.id}/passes.csv` }, "Export CSV"))),
    box);
  await load();
  return card;
}

function setupView(run) {
  return h("div.grid.g2",
    h("div.card", h("div.card-head", h("h2", "Test settings")),
      h("dl.stats", [["Expert", run.expert], ["Symbol", `${run.symbol} ${run.timeframe}`], ["In-sample", `${run.is_from} → ${run.is_to}`],
        ["Modelling", META.models[run.model] || run.model], ["Criterion", META.criteria[run.criterion] || run.criterion],
        ["Deposit", `${num(run.deposit, 0)} ${run.currency}`], ["Leverage", `1:${run.leverage}`], ["Created", run.created]]
        .flatMap(([k, v]) => [h("dt", k), h("dd", v)])),
      h("div.row", { style: { marginTop: "16px" } }, h("button.btn.danger.small", { onclick: async () => {
        if (!confirm("Delete this run and its candidates?")) return;
        await del(`/runs/${run.id}`); go("#/optimize");
      } }, "Delete run"))),
    h("div.card", h("div.card-head", h("h2", "Inputs")),
      table([{ key: "name", label: "Input", cls: "mono" }, { key: "value", label: "Value" },
        { key: "range", label: "Range", fmt: (i) => i.optimize ? `${i.start} → ${i.stop} step ${i.step}` : h("span.dim", "fixed") }], run.inputs, { maxHeight: "420px" })));
}

// ------------------------------------------------------------------ import
function importDialog() {
  const f = {
    name: h("input", { placeholder: "e.g. GBPJPY breakout (imported)" }), expert: h("input", { placeholder: "Advisors\\MyEA.ex5" }),
    symbol: h("input", { placeholder: "GBPJPY" }), timeframe: select(META.timeframes, "H1"),
    is_from: h("input", { type: "date" }), is_to: h("input", { type: "date" }),
    criterion: select(Object.entries(META.criteria), "recovery_factor"), deposit: h("input.num", { type: "number", value: 100000 }),
    xml: h("input", { type: "file", accept: ".xml" }), setf: h("input", { type: "file", accept: ".set" }),
  };
  const close = modal("Import an optimisation you ran in MT5", h("div",
    h("p.hint", "In the MT5 tester's Optimization Results tab: right-click > Export to XML. Add the .set file you optimised with so the ranges are known."),
    h("div.grid.g2", { style: { marginTop: "14px" } },
      field("Run name", f.name), field("Expert", f.expert), field("Symbol", f.symbol), field("Timeframe", f.timeframe),
      field("In-sample from", f.is_from), field("In-sample to", f.is_to), field("Criterion", f.criterion), field("Deposit", f.deposit),
      field("Optimisation results (.xml)", f.xml), field("The .set file (optional)", f.setf)),
    h("div.row", { style: { marginTop: "16px", justifyContent: "flex-end" } }, h("button.btn.primary", { onclick: async () => {
      if (!f.xml.files[0]) return toast("Choose the XML file.", true);
      const r = await guard(() => upload("/runs/import", {
        name: f.name.value || "Imported run", expert: f.expert.value, symbol: f.symbol.value, timeframe: f.timeframe.value,
        is_from: inputToDate(f.is_from.value), is_to: inputToDate(f.is_to.value), criterion: f.criterion.value,
        deposit: f.deposit.value, xml: f.xml.files[0], setf: f.setf.files[0] || null,
      }));
      if (r) { close(); go("#/optimize", { run: r.id }); }
    } }, "Import"))), { wide: false });
}
