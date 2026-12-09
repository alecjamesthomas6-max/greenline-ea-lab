import { get, post, put } from "../api.js";
import { badge, checkbox, dateToInput, field, guard, h, inputToDate, modal, pageHead, table, toast } from "../ui.js";

export async function render() {
  const s = await get("/settings");
  const root = h("div");
  root.append(pageHead("Settings", "Where your MT5 terminals are, the defaults for new tests, and the verdict rules of the stress tests."));
  const terms = structuredClone(s.terminals);
  terms.forEach((t) => { if (t.portable == null) t.portable = s.portable; });
  const termBox = h("div");
  const status = new Map();
  let checkTimer;
  const recheck = () => { clearTimeout(checkTimer); checkTimer = setTimeout(async () => {
    if (s.demo_mode) return;
    try {
      const r = await post("/settings/check_terminals", { terminals: terms, portable: s.portable });
      r.forEach((x, i) => status.set(terms[i], x.problems));
      drawTerms(false);
    } catch { /* ignore */ }
  }, 400); };
  const statusCell = (t) => {
    if (s.demo_mode) return h("span.dim", "demo mode");
    const pr = status.get(t);
    if (!pr) return h("span.dim", "checking…");
    return pr.length ? h("div.cell-test", badge("FAIL", "not ready"), ...pr.map((x) => h("div.why.f", x.replace(/^[^:]+: /, "")))) : badge("PASS", "ready");
  };
  const drawTerms = (check = true) => {
    termBox.replaceChildren(terms.length ? table([
      { key: "enabled", label: "On", nosort: true, fmt: (t) => h("input", { type: "checkbox", checked: t.enabled, onchange: (e) => (t.enabled = e.target.checked) }) },
      { key: "name", label: "Name", nosort: true, fmt: (t) => h("input", { value: t.name, style: { width: "140px" }, oninput: (e) => (t.name = e.target.value) }) },
      { key: "path", label: "terminal64.exe (full path)", nosort: true, fmt: (t) => h("input", { value: t.path, style: { width: "400px" }, onchange: (e) => { t.path = e.target.value.trim().replace(/^"|"$/g, ""); recheck(); } }) },
      { key: "portable", label: "Portable", nosort: true, fmt: (t) => h("input", { type: "checkbox", checked: t.portable, title: "Started with /portable: its data lives in its own folder", onchange: (e) => { t.portable = e.target.checked; recheck(); } }) },
      { key: "data_dir", label: "Data folder (if not portable)", nosort: true, fmt: (t) => h("input", { value: t.data_dir || "", placeholder: "MT5: File > Open Data Folder", style: { width: "240px" }, onchange: (e) => { t.data_dir = e.target.value.trim(); recheck(); } }) },
      { key: "st", label: "Status", nosort: true, fmt: statusCell },
      { key: "rm", label: "", nosort: true, fmt: (t) => h("button.btn.small.ghost", { onclick: () => { terms.splice(terms.indexOf(t), 1); drawTerms(); } }, "✕") },
    ], terms) : h("div.notice", "No terminals yet. Press 'Detect MT5 installs' or add one."));
    if (check) recheck();
  };
  drawTerms();
  async function detect() {
    const r = await guard(() => get("/settings/detect_terminals"));
    if (!r) return;
    if (!r.found.length) return toast(r.note || "No MT5 install found. Install MT5, start it once and log in, then try again.", true);
    const pick = new Set(r.found.filter((t) => !t.problems.length).map((t) => t.path));
    const close = modal(`Found ${r.found.length} MT5 install${r.found.length === 1 ? "" : "s"}`, h("div",
      h("p.hint", "Tick the ones to use for testing. Ready = the terminal and its MQL5 folder were found."),
      table([
        { key: "u", label: "Use", nosort: true, fmt: (t) => h("input", { type: "checkbox", checked: pick.has(t.path), onchange: (e) => (e.target.checked ? pick.add(t.path) : pick.delete(t.path)) }) },
        { key: "name", label: "Name", fmt: (t) => h("b", t.name) }, { key: "path", label: "terminal64.exe", cls: "mono small" },
        { key: "source", label: "Type", cls: "muted small" },
        { key: "st", label: "Status", nosort: true, fmt: (t) => t.problems.length ? h("div.cell-test", badge("CAUTION", "check"), ...t.problems.map((x) => h("div.why", x.replace(/^[^:]+: /, "")))) : badge("PASS", "ready") },
      ], r.found),
      h("div.row", { style: { justifyContent: "flex-end", marginTop: "14px" } }, h("button.btn.primary", { onclick: () => {
        const chosen = r.found.filter((t) => pick.has(t.path));
        if (!chosen.length) return toast("Tick at least one.", true);
        terms.splice(0, terms.length, ...chosen.map((t) => ({ name: t.name, path: t.path, data_dir: t.data_dir || "", portable: t.portable, enabled: true })));
        drawTerms(); close(); toast("Terminals filled in. Press Save settings to keep them.");
      } }, "Use the ticked"))));
  }
  const f = {
    demo_mode: s.demo_mode, portable: s.portable, rain: s.rain,
    history_start: h("input", { type: "date", value: dateToInput(s.history_start) }),
    deposit: h("input.num", { type: "number", value: s.deposit }), currency: h("input", { value: s.currency }),
    leverage: h("input.num", { type: "number", value: s.leverage }), timeout: h("input.num", { type: "number", value: s.test_timeout_min }),
    live: h("input", { value: s.live_terminal_path, placeholder: "C:\\Program Files\\MetaTrader 5\\terminal64.exe" }),
    speed: h("input.num", { type: "number", step: "0.5", value: s.demo_speed }),
    enc: h("select", h("option", { value: "utf-16", selected: s.ini_encoding === "utf-16" ? "" : null }, "UTF-16 (recommended)"), h("option", { value: "utf-8", selected: s.ini_encoding === "utf-8" ? "" : null }, "UTF-8")),
  };
  const R = structuredClone(s.rules);
  const ruleGroups = [
    ["A · Out-of-sample / full history", [["A_fail_min_pf", "PF below = FAIL"], ["A_caution_min_pf", "PF below = CAUTION"], ["A_caution_min_r2", "Curve R² below = CAUTION"], ["A_caution_year_loss_pct", "OOS year loss > % of net = CAUTION"], ["A_caution_trade_drop_pct", "OOS trades/yr < % of IS = CAUTION"], ["A_fail_shape", "Shape grade = FAIL at/below", "text"], ["A_caution_shape", "Shape grade = CAUTION at/below", "text"]]],
    ["B · Real ticks vs OHLC", [["B_window_months", "Window (months)"], ["B_pass_ratio", "PF ratio to PASS"], ["B_caution_ratio", "PF ratio for CAUTION"]]],
    ["C · Parameter perturbation", [["C_variants", "Variants"], ["C_jitter_pct", "Move inputs by ±%"], ["C_pass_profitable_pct", "% profitable to PASS"], ["C_caution_profitable_pct", "% profitable for CAUTION"], ["C_min_median_pf_ratio", "Median PF ≥ × base PF"]]],
    ["D · Other symbols", [["D_symbols", "Symbols", "text"], ["D_pass_profitable_pct", "% profitable to PASS"], ["D_caution_profitable_pct", "% profitable for CAUTION"]]],
    ["E · Higher costs", [["E_extra_points", "Extra points per trade"], ["E_pass_min_pf", "PF to PASS"], ["E_caution_min_pf", "PF for CAUTION"]]],
    ["Duplicates", [["dup_corr", "Daily correlation counted as duplicate"]]],
  ];
  const rulesCard = h("div.card", h("div.card-head", h("h2", "Stress test verdict rules (defaults)"), h("span.sub", "Each new batch starts from these; you can still change them per batch.")),
    h("div.grid.g3", ruleGroups.map(([title, items]) => h("div", h("h3.mono.small", { style: { color: "var(--green2)", margin: "4px 0 10px" } }, title),
      title.includes(" · ") ? h("div", { style: { display: "flex", gap: "10px", alignItems: "center", marginBottom: "10px" } }, checkbox("on by default", R[title[0] + "_enabled"] ?? true, (v) => (R[title[0] + "_enabled"] = v))) : null,
      h("div.grid", items.map(([k, lab, type]) => field(lab, h("input" + (type ? "" : ".num"), { value: R[k], onchange: (e) => (R[k] = type ? e.target.value : Number(e.target.value)) }))))))));
  const save = h("button.btn.primary.big", { onclick: async () => {
    const body = {
      demo_mode: f.demo_mode, portable: f.portable, rain: f.rain, terminals: terms, history_start: inputToDate(f.history_start.value),
      deposit: Number(f.deposit.value), currency: f.currency.value, leverage: Number(f.leverage.value), test_timeout_min: Number(f.timeout.value),
      live_terminal_path: f.live.value, demo_speed: Number(f.speed.value), ini_encoding: f.enc.value, rules: R,
    };
    if (await guard(() => put("/settings", body), "Settings saved")) { window.EALAB_RAIN = f.rain; }
  } }, "Save settings");
  root.append(
    h("div.card", h("div.card-head", h("h2", "Mode")),
      h("div.grid.g3",
        h("div", checkbox("Demo mode (simulated results)", f.demo_mode, (v) => (f.demo_mode = v)), h("p.hint", "On a Mac or without MT5 the app simulates the tester. Switch it off on your Windows PC with MT5.")),
        h("div", checkbox("New terminals are portable by default", f.portable, (v) => (f.portable = v)), h("p.hint", "Each terminal row has its own Portable tick; this is only the default.")),
        h("div", checkbox("Digital rain in the header", f.rain, (v) => (f.rain = v)))),
      h("div.grid.g4", { style: { marginTop: "12px" } }, field("Demo speed", f.speed, "Higher = faster simulated tests"))),
    h("div.card", h("div.card-head", h("h2", "MT5 test terminals"), h("span.sub", "One row per MT5 install. Each runs one test at a time; more terminals = more tests side by side."),
      h("div.right",
        h("button.btn.small", { onclick: () => { terms.push({ name: `Terminal ${terms.length + 1}`, path: "", portable: false, enabled: true }); drawTerms(); } }, "+ Add terminal"),
        h("button.btn.small.primary", { onclick: detect }, "Detect MT5 installs"))),
      termBox,
      h("p.hint", "Easiest: press Detect MT5 installs. A normal MT5 install is not portable and keeps its data (MQL5 folder, EAs) in the folder MT5 opens with File > Open Data Folder. Close a terminal's window before running tests on it. For several tests at once, install MT5 more than once into separate folders. See Help for the full setup.")),
    h("div.card", h("div.card-head", h("h2", "Defaults")),
      h("div.grid.g4", field("History starts", f.history_start, "Start of the full-history backtests"), field("Deposit", f.deposit), field("Currency", f.currency), field("Leverage", f.leverage),
        field("Max minutes per test", f.timeout), field(".ini file encoding", f.enc), field("Live account terminal", f.live, "Used by the live check (read-only)"))),
    rulesCard,
    h("div.row", { style: { justifyContent: "flex-end" } }, save));
  return root;
}
