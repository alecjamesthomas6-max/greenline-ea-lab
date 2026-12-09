// App shell: router, status pill, digital-rain header.
import { get } from "./api.js";
import { h } from "./ui.js";

const PAGES = {
  "": () => import("./pages/home.js"),
  optimize: () => import("./pages/optimize.js"),
  stress: () => import("./pages/stress.js"),
  finetune: () => import("./pages/finetune.js"),
  portfolio: () => import("./pages/portfolio.js"),
  live: () => import("./pages/live.js"),
  settings: () => import("./pages/settings.js"),
  help: () => import("./pages/help.js"),
};

let current = null;
async function route() {
  const name = (location.hash.replace(/^#\/?/, "").split("?")[0] || "").split("/")[0];
  document.querySelectorAll(".step").forEach((s) => s.classList.toggle("active", s.dataset.stage === name));
  document.querySelectorAll("[data-nav]").forEach((a) => a.classList.toggle("active", a.dataset.nav === (name || "home")));
  const app = document.getElementById("app");
  const loader = PAGES[name] || PAGES[""];
  const key = location.hash;
  current = key;
  app.replaceChildren(h("div.loader", "loading"));
  try {
    const mod = await loader();
    if (current !== key) return;
    const node = await mod.render();
    if (current !== key) return;
    app.replaceChildren(node);
    window.scrollTo(0, 0);
  } catch (e) {
    console.error(e);
    app.replaceChildren(h("div.notice.err", "Could not load this page: " + e.message));
  }
}
window.addEventListener("hashchange", () => {
  // pages that only update their query string call history.replaceState, so a real hashchange = new page
  route();
});

async function status() {
  const pill = document.getElementById("status-pill");
  try {
    const s = await get("/status");
    window.EALAB = s;
    const busy = s.active_jobs.length;
    pill.className = "pill" + (s.demo_mode ? " demo" : "") + (busy ? " busy" : "");
    pill.querySelector("span").textContent = (s.demo_mode ? "demo mode · " : "") +
      (busy ? `${busy} job${busy > 1 ? "s" : ""} running` : s.terminals === s.terminals_total
        ? `${s.terminals} terminal${s.terminals === 1 ? "" : "s"} ready` : `${s.terminals} of ${s.terminals_total} terminals ready`);
    if (!s.demo_mode && !s.terminals) pill.className = "pill demo";
    pill.title = s.demo_mode ? "Demo mode: results are simulated. Switch it off in Settings on your Windows PC with MT5." : "Connected to your MT5 terminals";
  } catch {
    pill.className = "pill";
    pill.querySelector("span").textContent = "app offline";
  }
}
setInterval(status, 4000);

// subtle digital rain behind the header
function rain() {
  const c = document.getElementById("rain");
  const ctx = c.getContext("2d");
  const chars = "01アイウエオカキクケコサシスセソ0123456789ABCDEF$%#";
  let cols = [], fs = 14;
  const resize = () => {
    c.width = c.offsetWidth; c.height = c.offsetHeight;
    cols = Array(Math.ceil(c.width / fs)).fill(0).map(() => Math.random() * -40);
  };
  resize();
  window.addEventListener("resize", resize);
  setInterval(() => {
    if (window.EALAB_RAIN === false) { ctx.clearRect(0, 0, c.width, c.height); return; }
    ctx.fillStyle = "rgba(2,6,4,0.18)";
    ctx.fillRect(0, 0, c.width, c.height);
    ctx.font = fs + "px monospace";
    cols.forEach((y, i) => {
      ctx.fillStyle = Math.random() > 0.97 ? "#b8ffc9" : "#00ff41";
      ctx.fillText(chars[(Math.random() * chars.length) | 0], i * fs, y * fs);
      cols[i] = y * fs > c.height && Math.random() > 0.96 ? 0 : y + 1;
    });
  }, 70);
}

(async () => {
  await status();
  try { const s = await get("/settings"); window.EALAB_RAIN = s.rain; } catch { /* ignore */ }
  rain();
  route();
})();
