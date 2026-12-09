// Lightweight SVG charts in the app's theme (no external libraries, works offline).
const NS = "http://www.w3.org/2000/svg";
export const PALETTE = ["#00ff41", "#3ee6d0", "#ffc53d", "#7cc4ff", "#ff7ab6", "#b48cff", "#a3e635",
  "#ff9f43", "#e2e8f0", "#2dd4bf", "#f472b6", "#facc15", "#60a5fa", "#fb7185", "#c084fc"];

function s(tag, attrs = {}, parent) {
  const el = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, v);
  if (parent) parent.append(el);
  return el;
}
const t = (d) => new Date(d.length <= 10 ? d + "T00:00:00" : d).getTime();
function niceTicks(min, max, n = 5) {
  if (min === max) { min -= 1; max += 1; }
  const span = max - min, step0 = span / n, mag = 10 ** Math.floor(Math.log10(step0));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((x) => x >= step0);
  const out = [];
  for (let v = Math.ceil(min / step) * step; v <= max + 1e-9; v += step) out.push(+v.toFixed(10));
  return out;
}
export const compact = (v) => {
  const a = Math.abs(v);
  if (a >= 1e9) return (v / 1e9).toFixed(1) + "B";
  if (a >= 1e6) return (v / 1e6).toFixed(1) + "M";
  if (a >= 1e4) return (v / 1e3).toFixed(0) + "k";
  if (a >= 1e3) return (v / 1e3).toFixed(1) + "k";
  return (+v.toFixed(2)).toString();
};

/**
 * lineChart({series:[{name, points:[[date,val]], color, width, dash, fill}], height, bands:[{from,to,label}],
 *            yFmt, legend, baseline})
 */
export function lineChart(opts) {
  const { series = [], height = 280, bands = [], yFmt = compact, legend = true, baseline = null } = opts;
  const wrap = document.createElement("div");
  wrap.className = "chart";
  const tip = document.createElement("div");
  tip.className = "tip";
  const hidden = new Set();
  const live = series.filter((x) => x.points && x.points.length);
  if (!live.length) { wrap.innerHTML = '<div class="muted small" style="padding:30px;text-align:center">no data</div>'; return wrap; }
  const svg = s("svg", { height });
  wrap.append(svg, tip);
  let legendEl = null;
  if (legend && live.length > 1) {
    legendEl = document.createElement("div");
    legendEl.className = "legend";
    wrap.append(legendEl);
  }

  function draw() {
    const W = wrap.clientWidth || 800, H = height;
    const m = { l: 62, r: 16, t: 12, b: 26 };
    svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
    svg.replaceChildren();
    const vis = live.filter((x) => !hidden.has(x.name));
    const all = vis.flatMap((x) => x.points);
    if (!all.length) return;
    const xs = all.map((p) => t(p[0])), ys = all.map((p) => p[1]);
    let x0 = Math.min(...xs), x1 = Math.max(...xs);
    if (x0 === x1) x1 = x0 + 86400000;
    let y0 = Math.min(...ys), y1 = Math.max(...ys);
    if (baseline != null) { y0 = Math.min(y0, baseline); y1 = Math.max(y1, baseline); }
    const pad = (y1 - y0) * 0.06 || 1;
    y0 -= pad; y1 += pad;
    const X = (v) => m.l + ((v - x0) / (x1 - x0)) * (W - m.l - m.r);
    const Y = (v) => m.t + (1 - (v - y0) / (y1 - y0)) * (H - m.t - m.b);
    // bands
    for (const b of bands) {
      const a = Math.max(X(t(b.from)), m.l), z = Math.min(X(t(b.to)), W - m.r);
      if (z <= a) continue;
      s("rect", { x: a, y: m.t, width: z - a, height: H - m.t - m.b, fill: b.color || "rgba(0,255,65,0.06)" }, svg);
      const lab = s("text", { x: a + 6, y: m.t + 14, fill: "#4b7556", "font-size": 11, "font-family": "var(--mono)" }, svg);
      lab.textContent = b.label || "";
    }
    // grid
    for (const v of niceTicks(y0, y1, 5)) {
      s("line", { x1: m.l, x2: W - m.r, y1: Y(v), y2: Y(v), stroke: "rgba(0,255,65,0.08)" }, svg);
      const tx = s("text", { x: m.l - 8, y: Y(v) + 4, fill: "#5f8f6b", "font-size": 11, "text-anchor": "end", "font-family": "monospace" }, svg);
      tx.textContent = yFmt(v);
    }
    if (baseline != null) s("line", { x1: m.l, x2: W - m.r, y1: Y(baseline), y2: Y(baseline), stroke: "rgba(205,245,214,0.25)", "stroke-dasharray": "3 4" }, svg);
    const years = (x1 - x0) / 3.15e10;
    const d0 = new Date(x0), d1 = new Date(x1);
    const ticks = [];
    if (years > 1.5) {
      const stepY = Math.ceil(years / 10);
      for (let y = d0.getFullYear() + 1; y <= d1.getFullYear(); y += stepY) ticks.push([new Date(y, 0, 1).getTime(), String(y)]);
    } else {
      const c = new Date(d0.getFullYear(), d0.getMonth() + 1, 1);
      const stepM = years > 0.7 ? 2 : 1;
      while (c.getTime() <= x1) { ticks.push([c.getTime(), `${c.getFullYear()}-${String(c.getMonth() + 1).padStart(2, "0")}`]); c.setMonth(c.getMonth() + stepM); }
    }
    for (const [v, lab] of ticks) {
      s("line", { x1: X(v), x2: X(v), y1: H - m.b, y2: H - m.b + 4, stroke: "#2a4a33" }, svg);
      const tx = s("text", { x: X(v), y: H - 6, fill: "#5f8f6b", "font-size": 11, "text-anchor": "middle", "font-family": "monospace" }, svg);
      tx.textContent = lab;
    }
    s("line", { x1: m.l, x2: W - m.r, y1: H - m.b, y2: H - m.b, stroke: "#1d3b26" }, svg);
    // series
    vis.forEach((x) => {
      const col = x.color || PALETTE[live.indexOf(x) % PALETTE.length];
      const d = x.points.map((p, i) => `${i ? "L" : "M"}${X(t(p[0])).toFixed(1)},${Y(p[1]).toFixed(1)}`).join("");
      if (x.fill) {
        const id = "g" + Math.random().toString(36).slice(2);
        const g = s("linearGradient", { id, x1: 0, x2: 0, y1: 0, y2: 1 }, s("defs", {}, svg));
        s("stop", { offset: "0%", "stop-color": col, "stop-opacity": 0.22 }, g);
        s("stop", { offset: "100%", "stop-color": col, "stop-opacity": 0 }, g);
        const last = x.points[x.points.length - 1], first = x.points[0];
        s("path", { d: d + `L${X(t(last[0]))},${H - m.b}L${X(t(first[0]))},${H - m.b}Z`, fill: `url(#${id})` }, svg);
      }
      s("path", { d, fill: "none", stroke: col, "stroke-width": x.width || 1.6, "stroke-dasharray": x.dash || "", "stroke-linejoin": "round", opacity: x.opacity ?? 1, "data-name": x.name }, svg);
    });
    // hover
    const cross = s("line", { y1: m.t, y2: H - m.b, stroke: "rgba(0,255,65,0.35)", visibility: "hidden" }, svg);
    const hit = s("rect", { x: m.l, y: m.t, width: W - m.l - m.r, height: H - m.t - m.b, fill: "transparent" }, svg);
    hit.addEventListener("mousemove", (e) => {
      const r = svg.getBoundingClientRect();
      const px = ((e.clientX - r.left) / r.width) * W;
      const py = ((e.clientY - r.top) / r.height) * H;
      const xv = x0 + ((px - m.l) / (W - m.l - m.r)) * (x1 - x0);
      cross.setAttribute("x1", px); cross.setAttribute("x2", px); cross.setAttribute("visibility", "visible");
      let lines = [], date = "", nearest = null, nd = 1e9;
      vis.forEach((x) => {
        let lo = 0, hi = x.points.length - 1;
        while (lo < hi) { const mid = (lo + hi) >> 1; if (t(x.points[mid][0]) < xv) lo = mid + 1; else hi = mid; }
        const p = x.points[lo];
        if (!p) return;
        date = p[0];
        const dy = Math.abs(Y(p[1]) - py);
        if (dy < nd) { nd = dy; nearest = x.name; }
        lines.push([x, p[1]]);
      });
      if (vis.length > 6) lines = lines.filter(([x]) => x.name === nearest || x.bold);
      svg.querySelectorAll("path[data-name]").forEach((p) => p.setAttribute("opacity", vis.length > 3 && nearest && p.dataset.name !== nearest && !live.find((z) => z.name === p.dataset.name)?.bold ? 0.35 : 1));
      tip.innerHTML = `<div style="color:#7aa886">${date}</div>` + lines.map(([x, v]) =>
        `<div><span style="color:${x.color || PALETTE[live.indexOf(x) % PALETTE.length]}">●</span> ${x.name}: <b>${yFmt === compact ? Number(v).toLocaleString("en-US", { maximumFractionDigits: 2 }) : yFmt(v)}</b></div>`).join("");
      tip.style.display = "block";
      const tw = tip.offsetWidth;
      tip.style.left = Math.min(e.clientX - r.left + 14, r.width - tw - 4) + "px";
      tip.style.top = Math.max(0, e.clientY - r.top - 20) + "px";
    });
    hit.addEventListener("mouseleave", () => {
      tip.style.display = "none"; cross.setAttribute("visibility", "hidden");
      svg.querySelectorAll("path[data-name]").forEach((p) => p.setAttribute("opacity", 1));
    });
    if (legendEl) {
      legendEl.replaceChildren(...live.map((x) => {
        const sp = document.createElement("span");
        if (hidden.has(x.name)) sp.className = "off";
        sp.innerHTML = `<i style="background:${x.color || PALETTE[live.indexOf(x) % PALETTE.length]}"></i>${x.name}`;
        sp.onclick = () => { hidden.has(x.name) ? hidden.delete(x.name) : hidden.add(x.name); draw(); };
        return sp;
      }));
    }
  }
  requestAnimationFrame(draw);
  new ResizeObserver(() => draw()).observe(wrap);
  return wrap;
}

/** barChart({labels, values, height, tags}) - green for gains, red for losses */
export function barChart({ labels, values, height = 160, tags = {}, yFmt = compact }) {
  const wrap = document.createElement("div");
  wrap.className = "chart";
  const tip = document.createElement("div");
  tip.className = "tip";
  const svg = s("svg", { height });
  wrap.append(svg, tip);
  function draw() {
    const W = wrap.clientWidth || 600, H = height, m = { l: 52, r: 8, t: 10, b: 24 };
    svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
    svg.replaceChildren();
    if (!values.length) return;
    const lo = Math.min(0, ...values), hi = Math.max(0, ...values) || 1;
    const Y = (v) => m.t + (1 - (v - lo) / (hi - lo || 1)) * (H - m.t - m.b);
    const bw = (W - m.l - m.r) / values.length;
    for (const v of niceTicks(lo, hi, 4)) {
      s("line", { x1: m.l, x2: W - m.r, y1: Y(v), y2: Y(v), stroke: "rgba(0,255,65,0.07)" }, svg);
      const tx = s("text", { x: m.l - 6, y: Y(v) + 4, fill: "#5f8f6b", "font-size": 10.5, "text-anchor": "end", "font-family": "monospace" }, svg);
      tx.textContent = yFmt(v);
    }
    values.forEach((v, i) => {
      const x = m.l + i * bw + bw * 0.15, w = bw * 0.7;
      const oos = tags[labels[i]] === "out-of-sample";
      const col = v >= 0 ? (oos ? "#3ee6d0" : "#00ff41") : "#ff5c5c";
      const r = s("rect", { x, y: Math.min(Y(v), Y(0)), width: w, height: Math.max(1, Math.abs(Y(v) - Y(0))), fill: col, opacity: 0.8, rx: 2 }, svg);
      r.addEventListener("mousemove", (e) => {
        const b = svg.getBoundingClientRect();
        tip.innerHTML = `${labels[i]}${tags[labels[i]] ? " · " + tags[labels[i]] : ""}<br><b>${Number(v).toLocaleString("en-US", { maximumFractionDigits: 0 })}</b>`;
        tip.style.display = "block"; tip.style.left = (e.clientX - b.left + 12) + "px"; tip.style.top = (e.clientY - b.top - 30) + "px";
      });
      r.addEventListener("mouseleave", () => (tip.style.display = "none"));
      if (values.length <= 24 || i % Math.ceil(values.length / 24) === 0) {
        const tx = s("text", { x: x + w / 2, y: H - 6, fill: "#5f8f6b", "font-size": 10.5, "text-anchor": "middle", "font-family": "monospace" }, svg);
        tx.textContent = labels[i];
      }
    });
    s("line", { x1: m.l, x2: W - m.r, y1: Y(0), y2: Y(0), stroke: "#2a4a33" }, svg);
  }
  requestAnimationFrame(draw);
  new ResizeObserver(() => draw()).observe(wrap);
  return wrap;
}

export function sparkline(vals, color = "#00ff41") {
  const svg = s("svg", { viewBox: "0 0 100 40", preserveAspectRatio: "none" });
  if (!vals || vals.length < 2) return svg;
  const lo = Math.min(...vals), hi = Math.max(...vals);
  const d = vals.map((v, i) => `${i ? "L" : "M"}${(i / (vals.length - 1)) * 100},${38 - ((v - lo) / (hi - lo || 1)) * 34}`).join("");
  s("path", { d, fill: "none", stroke: color, "stroke-width": 1.5, "vector-effect": "non-scaling-stroke" }, svg);
  return svg;
}

/** Correlation heatmap as a table. */
export function heatmap(names, matrix, threshold = 0.5) {
  const tbl = document.createElement("table");
  tbl.className = "heat";
  // drop the prefix all names share (e.g. the run name) so the differences are readable
  let pre = names.length > 1 ? names[0] : "";
  for (const n of names) while (pre && !n.startsWith(pre)) pre = pre.slice(0, -1);
  pre = pre.slice(0, Math.max(0, pre.lastIndexOf("_") + 1) || pre.length);
  const short = (n0) => { const n = n0.slice(pre.length) || n0; return n.length > 22 ? n.slice(0, 20) + "…" : n; };
  const head = document.createElement("tr");
  head.append(document.createElement("th"));
  names.forEach((n) => { const th = document.createElement("th"); th.className = "col"; th.textContent = short(n); th.title = n; head.append(th); });
  tbl.append(head);
  names.forEach((n, i) => {
    const tr = document.createElement("tr");
    const th = document.createElement("th"); th.textContent = short(n); th.title = n; tr.append(th);
    matrix[i].forEach((v, j) => {
      const td = document.createElement("td");
      const a = Math.min(1, Math.abs(v));
      td.style.background = i === j ? "#0b1a10" : v >= 0 ? `rgba(255,92,92,${a * 0.75})` : `rgba(62,230,208,${a * 0.75})`;
      td.style.color = i === j ? "#4b7556" : a > 0.45 ? "#fff" : "#9cc5a6";
      td.style.fontWeight = Math.abs(v) >= threshold && i !== j ? "700" : "400";
      td.textContent = i === j ? "–" : v.toFixed(2);
      td.title = `${names[i]} × ${names[j]}: ${v.toFixed(3)}`;
      tr.append(td);
    });
    tbl.append(tr);
  });
  return tbl;
}
