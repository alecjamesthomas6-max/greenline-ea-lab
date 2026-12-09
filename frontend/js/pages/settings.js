import { get, post, put } from "../api.js";
import { checkbox, dateToInput, field, guard, h, inputToDate, pageHead, table, toast } from "../ui.js";

export async function render() {
  const s = await get("/settings");
  const root = h("div");
  root.append(pageHead("Settings", "Where your MT5 terminals are, the defaults for new tests, and the verdict rules of the stress tests."));
  const terms = structuredClone(s.terminals);
  const termBox = h("div");
  const drawTerms = () => termBox.replaceChildren(table([
    { key: "enabled", label: "On", nosort: true, fmt: (t) => h("input", { type: "checkbox", checked: t.enabled, onchange: (e) => (t.enabled = e.target.checked) }) },
    { key: "name", label: "Name", nosort: true, fmt: (t) => h("input", { value: t.name, style: { width: "150px" }, oninput: (e) => (t.name = e.target.value) }) },
    { key: "path", label: "terminal64.exe", nosort: true, fmt: (t) => h("input", { value: t.path, style: { width: "460px" }, oninput: (e) => (t.path = e.target.value) }) },
    { key: "data_dir", label: "Data folder (only if not portable)", nosort: true, fmt: (t) => h("input", { value: t.data_dir || "", placeholder: "same folder", style: { width: "260px" }, oninput: (e) => (t.data_dir = e.target.value) }) },
    { key: "rm", label: "", nosort: true, fmt: (t) => h("button.btn.small.ghost", { onclick: () => { terms.splice(terms.indexOf(t), 1); drawTerms(); } }, "✕") },
  ], terms));
  drawTerms();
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
        h("div", checkbox("Portable terminals (/portable)", f.portable, (v) => (f.portable = v)), h("p.hint", "Recommended: each terminal keeps its data in its own folder, so several can run at once.")),
        h("div", checkbox("Digital rain in the header", f.rain, (v) => (f.rain = v)))),
      h("div.grid.g4", { style: { marginTop: "12px" } }, field("Demo speed", f.speed, "Higher = faster simulated tests"))),
    h("div.card", h("div.card-head", h("h2", "MT5 test terminals"), h("span.sub", "One row per MT5 install. Each runs one test at a time; more terminals = more tests side by side."),
      h("div.right",
        h("button.btn.small", { onclick: () => { terms.push({ name: `Terminal ${terms.length + 1}`, path: `C:\\MT5\\Terminal${terms.length + 1}\\terminal64.exe`, enabled: true }); drawTerms(); } }, "+ Add terminal"),
        h("button.btn.small", { onclick: async () => {
          const r = await guard(() => post("/settings/check_terminals"));
          if (r) toast(r.map((t) => `${t.name}: ${t.exists ? "found" : "not found"}`).join(" · "), r.some((t) => !t.exists));
        } }, "Check paths (save first)"))),
      termBox,
      h("p.hint", "Make each one with the MT5 installer into its own folder (for example C:\\MT5\\Terminal1, C:\\MT5\\Terminal2), log in once to your broker in each, and make sure the EA's .ex5 is in every copy's MQL5\\Experts folder. See Help for the full setup.")),
    h("div.card", h("div.card-head", h("h2", "Defaults")),
      h("div.grid.g4", field("History starts", f.history_start, "Start of the full-history backtests"), field("Deposit", f.deposit), field("Currency", f.currency), field("Leverage", f.leverage),
        field("Max minutes per test", f.timeout), field(".ini file encoding", f.enc), field("Live account terminal", f.live, "Used by the live check (read-only)"))),
    rulesCard,
    h("div.row", { style: { justifyContent: "flex-end" } }, save));
  return root;
}
