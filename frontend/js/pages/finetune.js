import { get, post } from "../api.js";
import { lineChart } from "../charts.js";
import {
  badge, dateToInput, empty, field, go, guard, h, inputToDate, int, jobMonitor, modal, money, num, pageHead, query, select, table,
} from "../ui.js";

export async function render() {
  const q = query();
  const [runs, tunes, meta] = await Promise.all([get("/runs"), get("/finetune"), get("/meta")]);
  const root = h("div");
  const sel = select([["", tunes.length ? "Past finetunings…" : "No finetunings yet"], ...tunes.map((t) => [t.id, `${t.cid} · ${t.run_name} · ${t.window_from}→${t.window_to}`])], q.ft || "",
    { style: { width: "360px" }, onchange: (e) => go("#/finetune", { ft: e.target.value }) });
  root.append(pageHead("3 · Finetune",
    "Re-optimise one strategy on a window you choose, then check every variant on the years the tuning never saw. Better only in the tuned window? Rejected.",
    sel, h("a.btn", { href: "#/finetune?new=1" }, "+ New finetune")));
  const done = runs.filter((r) => r.status === "done");
  if (!done.length) return root.append(empty("Nothing to finetune yet", "Optimise and stress test first.", h("a.btn.primary", { href: "#/optimize?new=1" }, "Go to Optimize"))), root;
  if (q.ft) root.append(await resultView(q.ft));
  else root.append(await form(done, q, meta));
  return root;
}

async function form(runs, q, meta) {
  const s = await get("/settings");
  const runSel = select(runs.map((r) => [r.id, `${r.name} · ${r.symbol} ${r.timeframe}`]), q.run || runs[0].id,
    { onchange: (e) => go("#/finetune", { new: 1, run: e.target.value }) });
  const run = await get(`/runs/${runSel.value}`);
  const cidSel = select(run.candidates.map((c) => [c.cid, `${c.cid} · RF ${num(c.metrics.recovery_factor)} · ${c.picked_as}`]), q.cid || run.candidates[0]?.cid,
    { onchange: () => drawInputs() });
  const now = new Date();
  const wFrom = h("input", { type: "date", value: new Date(now.getFullYear() - 2, now.getMonth(), 1).toISOString().slice(0, 10) });
  const wTo = h("input", { type: "date", value: now.toISOString().slice(0, 10) });
  const hFrom = h("input", { type: "date", value: dateToInput(s.history_start) });
  const hTo = h("input", { type: "date", value: now.toISOString().slice(0, 10) });
  const crit = select(Object.entries(meta.criteria), run.criterion);
  const topk = h("input.num", { type: "number", value: 10 });
  const drop = h("input.num", { type: "number", value: 20 });
  const extra = h("input.num", { type: "number", value: 1 });
  const span = h("input.num", { type: "number", value: 25, style: { width: "80px" }, onchange: () => drawInputs() });
  let inputs = [];
  const box = h("div");
  function drawInputs() {
    const cand = run.candidates.find((c) => c.cid === cidSel.value);
    const pct = Number(span.value) / 100;
    inputs = run.inputs.map((i) => {
      const x = structuredClone(i);
      const v = cand.params[i.name] ?? i.value;
      x.value = v;
      if (i.optimize && (i.kind === "int" || i.kind === "float")) {
        const step = Number(i.step) || 1;
        const w = Math.max(step * 2, Math.abs(v) * pct);
        let a = Math.round((v - w) / step) * step, b = Math.round((v + w) / step) * step;
        if (i.kind === "int") { a = Math.round(a); b = Math.round(b); }
        x.start = +a.toFixed(6); x.stop = +b.toFixed(6);
      }
      return x;
    });
    const cell = (i, k) => (i.kind === "int" || i.kind === "float") ? h("input.num", { value: i[k], style: { width: "100px" }, oninput: (e) => (i[k] = Number(e.target.value)) }) : h("span.dim", "–");
    box.replaceChildren(table([
      { key: "o", label: "Tune", nosort: true, fmt: (i) => i.kind === "string" ? "" : h("input", { type: "checkbox", checked: i.optimize, onchange: (e) => (i.optimize = e.target.checked) }) },
      { key: "name", label: "Input", cls: "mono" }, { key: "value", label: "Current", n: true, fmt: (i) => String(i.value) },
      { key: "start", label: "From", nosort: true, fmt: (i) => cell(i, "start") }, { key: "step", label: "Step", nosort: true, fmt: (i) => cell(i, "step") },
      { key: "stop", label: "To", nosort: true, fmt: (i) => cell(i, "stop") },
    ], inputs, { maxHeight: "380px" }));
  }
  drawInputs();
  const go_ = h("button.btn.primary.big", { onclick: async () => {
    go_.disabled = true;
    const r = await guard(() => post("/finetune", {
      run_id: run.id, cid: cidSel.value, window_from: inputToDate(wFrom.value), window_to: inputToDate(wTo.value),
      history_from: inputToDate(hFrom.value), history_to: inputToDate(hTo.value), criterion: crit.value, top_k: Number(topk.value),
      inputs, rules: { max_untouched_drop_pct: Number(drop.value), max_extra_losing_years: Number(extra.value) },
    }));
    go_.disabled = false;
    if (r) go("#/finetune", { ft: r.finetune_id });
  } }, "▶  Start finetuning");
  return h("div",
    h("div.card", h("div.card-head", h("h2", h("span.n", "1"), "Strategy and window")),
      h("div.grid.g3", field("Run", runSel), field("Candidate", cidSel), field("Criterion", crit),
        field("Tuned window from", wFrom), field("Tuned window to", wTo), field("Variants to backtest", topk),
        field("Full history from", hFrom), field("Full history to", hTo)),
      h("p.hint", "Everything in the full history outside the tuned window is 'untouched': the variants are judged there.")),
    h("div.card", h("div.card-head", h("h2", h("span.n", "2"), "Inputs to tune"), h("div.right", h("span.muted.small", "range around the current value ±%"), span)), box),
    h("div.card", h("div.card-head", h("h2", h("span.n", "3"), "Acceptance checks")),
      h("div.grid.g3", field("Max fall of untouched profit/drawdown %", drop, "0 to this = caution, more = reject"),
        field("Extra losing untouched years allowed", extra)),
      h("p.hint", "A variant must improve profit/drawdown in the tuned window and must not fall much in the untouched period. The full-history recovery factor and the number of losing untouched years are checked too.")),
    h("div.row", { style: { justifyContent: "flex-end" } }, go_));
}

async function resultView(id) {
  const ft = await get(`/finetune/${id}`);
  const box = h("div");
  if (ft.status === "running" && ft.job_id) {
    box.append(jobMonitor(ft.job_id, { title: `Finetuning ${ft.cid}`, onDone: () => setTimeout(() => location.reload(), 500) }));
    return box;
  }
  if (!ft.original) return box.append(h("div.notice.err", "This finetuning did not finish.")), box;
  const o = ft.original;
  const diff = (v, base, d = 2) => h("div.small", { class: v - base >= 0 ? "pos" : "neg" }, (v - base >= 0 ? "+" : "") + num(v - base, d));
  box.append(h("div.card",
    h("div.card-head", h("h2", `${ft.cid} · ${ft.run_name}`), h("span.sub", `tuned window ${ft.window_from} → ${ft.window_to} · full history ${ft.history_from} → ${ft.history_to} · ${int(ft.passes)} passes`)),
    h("p", { style: { margin: 0 } }, h("b", ft.summary), " What counts is profit against drawdown: it must improve in the tuned window and over the full history, and must not fall more than ",
      `${ft.rules.max_untouched_drop_pct}% in the untouched period. Click a variant for its curve against the original; Accept makes it a new candidate of the run.`)));
  const rows = [{ key: "orig", why: "as it is", verdict: "", checks: [], ...o, isOrig: true }, ...ft.variants];
  const cols = [
    { key: "key", label: "Variant", fmt: (v) => v.isOrig ? h("b", `${ft.cid} as it is`) : h("span", h("b.mono", v.key), h("span.muted", ` · pass ${v.pass} · ${v.why}`)) },
    { key: "verdict", label: "Verdict", sort: (v) => ({ accept: 0, caution: 1, reject: 2 })[v.verdict] ?? -1,
      fmt: (v) => v.isOrig ? "" : h("span", { title: v.checks.map((c) => c.text).join("\n") }, badge(v.verdict), h("span.small.muted", ` ${v.checks.length} check${v.checks.length === 1 ? "" : "s"}`)) },
    { key: "tuned_pdd", label: "Tuned P/DD", n: true, fmt: (v) => h("div", num(v.tuned_pdd), v.isOrig ? null : diff(v.tuned_pdd, o.tuned_pdd)) },
    { key: "tuned_net", label: "Net", n: true, fmt: (v) => h("div", num(v.tuned_net, 0), v.isOrig ? null : diff(v.tuned_net, o.tuned_net, 0)) },
    { key: "untouched_pdd", label: "Untouched P/DD", n: true, fmt: (v) => h("div", num(v.untouched_pdd), v.isOrig ? null : diff(v.untouched_pdd, o.untouched_pdd)) },
    { key: "untouched_net", label: "Net", n: true, fmt: (v) => h("div", num(v.untouched_net, 0), v.isOrig ? null : diff(v.untouched_net, o.untouched_net, 0)) },
    { key: "full_rf", label: "Full RF", n: true, fmt: (v) => h("div", num(v.full_rf), v.isOrig ? null : diff(v.full_rf, o.full_rf)) },
    { key: "full_net", label: "Net", n: true, fmt: (v) => num(v.full_net, 0) },
    { key: "pf", label: "PF", n: true, fmt: (v) => num(v.pf) },
    { key: "max_dd", label: "Max DD", n: true, fmt: (v) => num(v.max_dd, 0) },
    { key: "trades", label: "Trades", n: true },
    { key: "acc", label: "", nosort: true, fmt: (v) => v.isOrig || v.verdict === "reject" || v.verdict === "error" ? "" : v.accepted_as ? h("span.badge.PASS", `accepted as ${v.accepted_as}`) :
      h("button.btn.small", { onclick: async () => { const r = await guard(() => post(`/finetune/${id}/accept`, { key: v.key })); if (r) location.reload(); } }, "Accept") },
  ];
  box.append(h("div.card", table(cols, rows, { maxHeight: "none", rowClass: (v) => v.isOrig ? "sel" : "", onRow: (v) => !v.isOrig && detail(ft, v) })));
  return box;
}

function detail(ft, v) {
  const o = ft.original;
  modal(`${v.key} · pass ${v.pass} vs ${ft.cid}`, h("div",
    h("div.row", badge(v.verdict), h("span.muted", v.why)),
    h("ul.reasons", v.checks.length ? v.checks.map((c) => h("li", { class: c.level === "reject" ? "neg" : "" }, `${c.level}: ${c.text}`)) : h("li", "passes every check")),
    h("div", { style: { marginTop: "14px" } }, lineChart({
      series: [{ name: `${ft.cid} original`, points: o.curve, color: "#3ee6d0" }, { name: v.key, points: v.curve, color: "#00ff41", width: 2 }],
      bands: [{ from: ft.window_from.replaceAll(".", "-"), to: ft.window_to.replaceAll(".", "-"), label: "tuned window", color: "rgba(255,197,61,0.07)" }], height: 300 })),
    h("p.hint", "Changed inputs: ", Object.entries(v.params || {}).filter(([k, val]) => ft.inputs.find((i) => i.name === k && i.optimize)).map(([k, val]) => `${k} ${val}`).join(" · "))));
}
