import { get } from "../api.js";
import { badge, empty, h, table } from "../ui.js";

const STAGES = [
  ["1", "Optimize", "#/optimize", "Run MT5's optimiser on an in-sample window. Thousands of passes in, the best candidates out, grouped into families.", "runs"],
  ["2", "Stress test", "#/stress", "Out-of-sample, real ticks, perturbed inputs, other symbols and higher costs. A clear PASS, CAUTION or FAIL.", "stress"],
  ["3", "Finetune", "#/finetune", "Retune a strategy on a recent window and keep only variants that also hold up on the years it never saw.", "finetune"],
  ["4", "Portfolio", "#/portfolio", "Combine the survivors, check correlation, size lots to a drawdown target and export ready .set files.", "portfolios"],
  ["5", "Live check", "#/live", "Read your account read-only, rerun the same period and compare every trade: entries, exits, slippage.", "live"],
];
const LABEL = { runs: "runs", stress: "batches", finetune: "tunings", portfolios: "portfolios", live: "checks" };

export async function render() {
  const [st, runs] = await Promise.all([get("/status"), get("/runs")]);
  const root = h("div");
  root.append(h("div.hero",
    h("h1", "From one optimisation to a live portfolio"),
    h("p", "Greenline EA Lab drives the MetaTrader 5 strategy tester for you, throws out strategies that only look good on paper, and shows whether live trading matches the backtest.")));
  if (st.demo_mode) {
    root.append(h("div.notice", h("b", "Demo mode is on. "),
      "Every result is simulated so you can try the whole workflow now. On your Windows PC or VPS with MT5, set up your terminals and switch demo mode off in ",
      h("a", { href: "#/settings" }, "Settings"), "."));
  }
  root.append(h("div.stage-cards", STAGES.map(([n, t, href, text, key]) => h("a.stage-card", { href },
    h("div.num", n), h("h3", t), h("p", text), h("div.meta", `${st.counts[key] || 0} ${LABEL[key]} →`)))));
  const card = h("div.card", { style: { marginTop: "22px" } },
    h("div.card-head", h("h2", "Recent optimisation runs"), h("div.right", h("a.btn.primary", { href: "#/optimize?new=1" }, "+ New optimisation"))));
  if (!runs.length) {
    card.append(empty("No runs yet", "Start with a new optimisation. In demo mode it takes a few seconds.",
      h("a.btn.primary", { href: "#/optimize?new=1" }, "Start the first run")));
  } else {
    card.append(table([
      { key: "name", label: "Run", fmt: (r) => h("b", r.name) },
      { key: "symbol", label: "Symbol", fmt: (r) => `${r.symbol} ${r.timeframe}` },
      { key: "is_from", label: "In-sample", fmt: (r) => `${r.is_from} → ${r.is_to}` },
      { key: "candidates", label: "Candidates", n: true },
      { key: "status", label: "Status", fmt: (r) => badge(r.status === "done" ? "PASS" : r.status === "running" ? "info" : "FAIL", r.status) },
      { key: "created", label: "Created", cls: "muted" },
    ], runs.slice(0, 8), { onRow: (r) => (location.hash = `#/optimize?run=${r.id}`) }));
  }
  root.append(card);
  root.append(h("div.card",
    h("div.card-head", h("h2", "How it fits together")),
    h("div.grid.g3",
      h("div", h("b", "Runs on your own machine. "), h("span.muted", "The app runs locally next to MT5 and starts the tester from the command line with generated .ini files. Nothing leaves your computer.")),
      h("div", h("b", "Several terminals at once. "), h("span.muted", "Point it at two or more portable MT5 installs and batches of backtests run side by side.")),
      h("div", h("b", "Read-only on your account. "), h("span.muted", "The live check only reads closed trades. It never places, changes or closes an order.")))));
  return root;
}
