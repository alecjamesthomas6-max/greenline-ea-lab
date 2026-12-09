// UI helpers shared by every page.
import { get, post } from "./api.js";
import { sparkline } from "./charts.js";

// h("div.card#id", {attrs}, ...children)
export function h(tag, attrs, ...kids) {
  const [base, ...rest] = tag.split(/(?=[.#])/);
  const el = document.createElement(base || "div");
  for (const r of rest) {
    if (r[0] === ".") el.classList.add(r.slice(1));
    else el.id = r.slice(1);
  }
  if (attrs && (typeof attrs !== "object" || attrs instanceof Node || Array.isArray(attrs))) {
    kids.unshift(attrs);
    attrs = null;
  }
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v == null || v === false) continue;
    if (k.startsWith("on")) el.addEventListener(k.slice(2).toLowerCase(), v);
    else if (k === "html") el.innerHTML = v;
    else if (k === "style" && typeof v === "object") Object.assign(el.style, v);
    else if (k === "value") el.value = v;
    else if (k === "checked") el.checked = !!v;
    else el.setAttribute(k, v === true ? "" : v);
  }
  append(el, kids);
  return el;
}
function append(el, kids) {
  for (const k of kids.flat(Infinity)) {
    if (k == null || k === false) continue;
    el.append(k instanceof Node ? k : document.createTextNode(String(k)));
  }
}
export const $ = (sel, root = document) => root.querySelector(sel);

// ------------------------------------------------------------------ numbers
export function num(v, d = 2) {
  if (v == null || v === "" || isNaN(v)) return "–";
  return Number(v).toLocaleString("en-US", { minimumFractionDigits: d, maximumFractionDigits: d });
}
export const int = (v) => num(v, 0);
export function money(v, d = 0) {
  const s = num(v, d);
  return h("span", { class: v > 0 ? "pos" : v < 0 ? "neg" : "" }, s);
}
export function signed(v, d = 1) {
  if (v == null) return "–";
  return h("span", { class: v > 0 ? "neg" : v < 0 ? "pos" : "" }, (v > 0 ? "+" : "") + num(v, d));
}
export const badge = (v, text) => h("span", { class: `badge ${v || "grey"}` }, text || v || "–");

// ------------------------------------------------------------------ toast / modal
export function toast(msg, err = false) {
  const t = h("div", { class: "toast" + (err ? " err" : "") }, msg);
  document.getElementById("toasts").append(t);
  setTimeout(() => t.remove(), err ? 8000 : 4000);
}
export function modal(title, body, { wide = true } = {}) {
  const bg = h("div.modal-bg");
  const close = () => bg.remove();
  const box = h("div.modal", { style: wide ? {} : { width: "min(560px,100%)" } },
    h("div.row", h("h2", title), h("div.spacer"), h("button.btn.small.ghost", { onclick: close }, "Close ✕")), body);
  bg.append(box);
  bg.addEventListener("click", (e) => { if (e.target === bg) close(); });
  document.body.append(bg);
  return close;
}
export async function guard(fn, okMsg) {
  try {
    const r = await fn();
    if (okMsg) toast(okMsg);
    return r;
  } catch (e) {
    toast(e.message, true);
    return null;
  }
}

// ------------------------------------------------------------------ forms
export function field(label, input, help) {
  return h("label.f", label, input, help ? h("span.help", help) : null);
}
export function select(options, value, attrs = {}) {
  const s = h("select", attrs);
  for (const o of options) {
    const [v, t] = Array.isArray(o) ? o : [o, o];
    s.append(h("option", { value: v, selected: String(v) === String(value) ? "selected" : null }, t));
  }
  return s;
}
export function checkbox(label, checked, onchange) {
  const c = h("input", { type: "checkbox", checked });
  if (onchange) c.addEventListener("change", () => onchange(c.checked));
  return h("label.check", c, label);
}
export function dateToInput(d) { return (d || "").replaceAll(".", "-"); }
export function inputToDate(v) { return (v || "").replaceAll("-", "."); }

// ------------------------------------------------------------------ sortable table
// cols: [{key, label, n (numeric), fmt(row)->node, sort(row)->value, cls}]
export function table(cols, rows, opts = {}) {
  let sortKey = opts.sortKey || null, desc = opts.desc ?? true;
  const wrap = h("div.table-wrap", { style: opts.maxHeight ? { maxHeight: opts.maxHeight } : {} });
  const draw = () => {
    const sorted = [...rows];
    if (sortKey) {
      const c = cols.find((c) => c.key === sortKey);
      const val = (r) => (c && c.sort ? c.sort(r) : r[sortKey]);
      sorted.sort((a, b) => {
        const x = val(a), y = val(b);
        if (x == null) return 1;
        if (y == null) return -1;
        return (x > y ? 1 : x < y ? -1 : 0) * (desc ? -1 : 1);
      });
    }
    const thead = h("thead", h("tr", cols.map((c) => h("th", {
      class: [c.n ? "n" : "", c.nosort ? "" : "sortable", sortKey === c.key ? "sorted" : ""].join(" "),
      title: c.title || null,
      onclick: c.nosort ? null : () => { if (sortKey === c.key) desc = !desc; else { sortKey = c.key; desc = true; } draw(); },
    }, c.label, sortKey === c.key ? (desc ? " ▾" : " ▴") : ""))));
    const tbody = h("tbody", sorted.map((r) => {
      const tr = h("tr", { class: (opts.rowClass ? opts.rowClass(r) : "") + (opts.onRow ? " clickable" : "") },
        cols.map((c) => h("td", { class: (c.n ? "n " : "") + (c.cls || "") }, c.fmt ? c.fmt(r) : r[c.key] ?? "–")));
      if (opts.onRow) tr.addEventListener("click", (e) => { if (!e.target.closest("input,button,a,textarea,select")) opts.onRow(r, tr); });
      return tr;
    }));
    wrap.replaceChildren(h("table.t", thead, tbody));
  };
  draw();
  wrap.redraw = (newRows) => { if (newRows) rows = newRows; draw(); };
  return wrap;
}

// ------------------------------------------------------------------ job monitor ("terminals at work")
export function jobMonitor(jobId, { onDone, title } = {}) {
  const root = h("div.card");
  let stopped = false;
  const stopBtn = h("button.btn.danger.small", { onclick: async () => { await post(`/jobs/${jobId}/stop`); toast("Stopping after the running tests…"); } }, "Stop");
  const head = h("div.card-head", h("h2", title || "Working"), h("span.sub"), h("div.right", stopBtn));
  const queue = h("ul");
  const grid = h("div.term-grid");
  const big = h("div.bigbar", h("div.row", h("span"), h("span", { style: { color: "var(--muted)" } })), h("div.bar", h("div", { style: { width: "0%" } })));
  const log = h("div.log");
  root.append(head, h("div.workbench", h("div.queue", h("h3", "Queue"), queue), h("div.terms", h("h3", "MT5 terminals at work"), grid)), big, log);
  async function tick() {
    if (stopped || !root.isConnected && root.dataset.started) return;
    root.dataset.started = 1;
    let j;
    try { j = await get(`/jobs/${jobId}`); } catch { setTimeout(tick, 2000); return; }
    head.querySelector(".sub").textContent = (j.message || "").split("\n")[0].slice(0, 220);
    queue.replaceChildren(...[...(j.queue || []).map((q) => h("li", q)),
      j.queue_len > (j.queue || []).length ? h("li", `+ ${j.queue_len - j.queue.length} more`) : null,
      !j.queue_len ? h("li.dim", "queue empty") : null].filter(Boolean));
    grid.replaceChildren(...(j.workers || []).map((w, i) => {
      const busy = w.state === "busy";
      const p = w.progress < 0 ? null : Math.round((w.progress || 0) * 100);
      return h("div", { class: "term" + (busy ? " busy" : "") },
        h("div.tn", h("i"), `${i + 1} · ${w.name}`),
        h("div.tt", busy ? w.task : "idle"),
        w.spark && w.spark.length ? sparkline(w.spark) : h("svg"),
        h("div", { class: "bar" + (busy && p == null ? " indet" : "") }, h("div", { style: { width: (busy ? p ?? 30 : 0) + "%" } })));
    }));
    const pct = j.total ? Math.round((j.done / j.total) * 100) : 0;
    const busyN = (j.workers || []).filter((w) => w.state === "busy").length;
    big.querySelector(".row span").textContent = j.total ? `${j.done} of ${j.total} tests` : "starting…";
    big.querySelector(".row span:last-child").textContent = `${busyN} running at the same time · ${Math.round(j.elapsed)} s`;
    big.querySelector(".bar > div").style.width = pct + "%";
    log.textContent = (j.log || []).slice(-6).join("\n");
    if (j.status === "running") setTimeout(tick, 700);
    else {
      stopBtn.remove();
      if (j.status === "error") root.prepend(h("div.notice.err", "Stopped with an error: " + j.error));
      if (onDone) onDone(j);
    }
  }
  tick();
  root.stop = () => { stopped = true; };
  return root;
}

// ------------------------------------------------------------------ routing helpers
export function query() {
  const q = location.hash.split("?")[1] || "";
  return Object.fromEntries(new URLSearchParams(q));
}
export function go(path, params = {}) {
  const qs = new URLSearchParams(Object.entries(params).filter(([, v]) => v != null && v !== "")).toString();
  location.hash = path + (qs ? "?" + qs : "");
}
export function setQuery(params) {
  const path = location.hash.split("?")[0] || "#/";
  const cur = query();
  const qs = new URLSearchParams(Object.entries({ ...cur, ...params }).filter(([, v]) => v != null && v !== "")).toString();
  history.replaceState(null, "", path + (qs ? "?" + qs : ""));
}
export function pageHead(title, text, ...actions) {
  return h("div.page-head", h("div", h("h1", title), text ? h("p", text) : null), actions.length ? h("div.actions", actions) : null);
}
export function empty(title, text, action) {
  return h("div.empty", h("h3", title), h("div", text), action || null);
}
export function kpi(k, v, s, hl) {
  return h("div", { class: "kpi" + (hl ? " hl" : "") }, h("div.k", k), h("div.v", v), s ? h("div.s", s) : null);
}
export function stats(pairs) {
  return h("dl.stats", pairs.flatMap(([k, v]) => [h("dt", k), h("dd", v)]));
}
