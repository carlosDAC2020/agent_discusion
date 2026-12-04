(() => {
"use strict";
const $ = (s, r = document) => r.querySelector(s), $$ = (s, r = document) => [...r.querySelectorAll(s)];
const el = (tag, parent, text, attrs = {}) => {
  const e = document.createElement(tag);
  if (text != null) e.textContent = text;
  for (const k in attrs) e.setAttribute(k, attrs[k]);
  parent.append(e);
  return e;
};
const store = {
  get(k) { try { return localStorage.getItem(k); } catch (e) { return null; } },
  set(k, v) { try { localStorage.setItem(k, v); } catch (e) {} },
};

/* ---------------- navegacion ---------------- */
const slides = $$(".slide");
const ACTS = [
  ["Previa", "var(--grass)"], ["Arquitectura", "var(--blau)"], ["Agentes y datos", "var(--grana)"],
  ["Redes", "var(--gold)"], ["El bar", "var(--grass)"], ["Pitido final", "var(--gold)"],
];
const isPresenter = new URLSearchParams(location.search).has("presenter");
const channel = "BroadcastChannel" in window ? new BroadcastChannel("clasico-deck") : null;
const hooks = {};
let cur = 0, step = 0;
const maxStep = i => +slides[i].dataset.steps;

const progress = $(".progress");
const segs = ACTS.map(([name], a) => {
  const n = slides.filter(s => +s.dataset.act === a).length;
  const seg = el("div", progress, null, { class: "seg", style: `--n:${n}` });
  const fill = el("span", el("div", seg, null, { class: "bar" }));
  el("div", seg, name, { class: "name" });
  return { seg, fill, n, first: slides.findIndex(s => +s.dataset.act === a) };
});

function go(i, s = 0, fromRemote = false) {
  i = Math.max(0, Math.min(slides.length - 1, i));
  const changed = i !== cur || !slides[i].classList.contains("active");
  cur = i;
  step = Math.max(0, Math.min(maxStep(i), s));
  slides.forEach((x, k) => x.classList.toggle("active", k === cur));
  $$("[data-step]", slides[cur]).forEach(x => x.classList.toggle("on", +x.dataset.step <= step));
  const act = +slides[cur].dataset.act;
  $(".act span").textContent = ACTS[act][0];
  $(".act").style.setProperty("--act-c", ACTS[act][1]);
  $("#num").textContent = String(cur + 1).padStart(2, "0");
  $("#tot").textContent = slides.length;
  segs.forEach((g, a) => {
    g.fill.style.width = `${Math.max(0, Math.min(1, (cur - g.first + 1) / g.n)) * 100}%`;
    g.seg.classList.toggle("here", a === act);
  });
  $("#ptitle").textContent = `${cur + 1}. ${slides[cur].dataset.title}  (paso ${step}/${maxStep(cur)})`;
  $("#pnotes").textContent = $(".notes", slides[cur]).textContent;
  $("#pnext").textContent = slides[cur + 1] ? `Sigue: ${slides[cur + 1].dataset.title}` : "Última diapositiva";
  history.replaceState(null, "", `#${cur + 1}`);
  if (changed && hooks[cur]) hooks[cur]();
  if (!fromRemote && channel) channel.postMessage({ i: cur, s: step });
}
const next = () => step < maxStep(cur) ? go(cur, step + 1) : cur < slides.length - 1 && go(cur + 1, 0);
const prev = () => step > 0 ? go(cur, step - 1) : cur > 0 && go(cur - 1, maxStep(cur - 1));
if (channel) channel.onmessage = e => {
  if (e.data.hello) { if (!isPresenter) channel.postMessage({ i: cur, s: step }); return; }
  go(e.data.i, e.data.s, true);
};

const overview = $(".overview");
slides.forEach((s, i) => {
  const b = el("button", overview, s.dataset.title);
  b.prepend(Object.assign(document.createElement("span"), { textContent: String(i + 1).padStart(2, "0") }));
  b.addEventListener("click", () => { overview.classList.remove("on"); go(i, maxStep(i)); });
});
function toggleOverview() {
  overview.classList.toggle("on");
  $$("button", overview).forEach((b, i) => b.classList.toggle("on", i === cur));
}
function setTheme(t) { document.documentElement.dataset.theme = t; store.set("clasico-theme", t); drawBar(); }

addEventListener("keydown", e => {
  if (e.ctrlKey || e.metaKey || e.altKey) return;
  if (e.target.matches("input") && e.key.startsWith("Arrow")) return;
  const k = e.key.toLowerCase();
  if (["arrowright", "arrowdown", "pagedown", " ", "enter"].includes(k)) {
    if (e.target.matches("button, a") && (k === " " || k === "enter")) return;
    e.preventDefault(); next();
  } else if (["arrowleft", "arrowup", "pageup", "backspace"].includes(k)) { e.preventDefault(); prev(); }
  else if (k === "home") go(0);
  else if (k === "end") go(slides.length - 1);
  else if (k === "t") setTheme(document.documentElement.dataset.theme === "dark" ? "light" : "dark");
  else if (k === "o") toggleOverview();
  else if (k === "?") $(".help").classList.toggle("on");
  else if (k === "b") $(".blackout").classList.toggle("on");
  else if (k === "f") document.fullscreenElement ? document.exitFullscreen() : document.documentElement.requestFullscreen();
  else if (k === "p" && !isPresenter) window.open("?presenter#" + (cur + 1), "presentador", "width=980,height=640");
  else if (k === "escape") { overview.classList.remove("on"); $(".help").classList.remove("on"); $(".blackout").classList.remove("on"); }
});
$("#next").addEventListener("click", e => { e.currentTarget.blur(); next(); });
$("#prev").addEventListener("click", e => { e.currentTarget.blur(); prev(); });
$(".help").addEventListener("click", () => $(".help").classList.remove("on"));
let touchX = null;
addEventListener("touchstart", e => { touchX = e.target.closest("input, canvas, pre") ? null : e.touches[0].clientX; }, { passive: true });
addEventListener("touchend", e => {
  if (touchX == null) return;
  const dx = e.changedTouches[0].clientX - touchX;
  if (Math.abs(dx) > 50) dx < 0 ? next() : prev();
  touchX = null;
});
const scale = () => document.documentElement.style.setProperty("--s", Math.min(innerWidth / 1920, innerHeight / 1080));
addEventListener("resize", scale);

/* ---------------- orquestador ---------------- */
let rounds = 2, timers = [];
const NAMES = { barcelona: "Josep", real_madrid: "Paco" };
const lit = ids => $$("#graph .node, #graph path").forEach(n => n.classList.toggle("on", ids.includes(n.id)));
function resetGraph() { timers.forEach(clearTimeout); timers = []; lit([]); $("#turns").textContent = ""; }
function play() {
  resetGraph();
  const order = Math.random() < .5 ? ["barcelona", "real_madrid"] : ["real_madrid", "barcelona"];
  const seq = Array.from({ length: rounds * 2 }, (_, i) => order[i % 2]);
  const frames = [["n-start", order[0] === "barcelona" ? "e-sb" : "e-sm"]];
  seq.forEach((t, i) => {
    const edge = i === seq.length - 1 ? (t === "barcelona" ? "e-be" : "e-me") : (t === "barcelona" ? "e-bm" : "e-mb");
    frames.push([`n-${t}`, edge]);
  });
  frames.push(["n-end"]);
  frames.forEach((f, i) => timers.push(setTimeout(() => {
    lit(f);
    if (i > 0 && i <= seq.length) el("span", $("#turns"), `${i}. ${NAMES[seq[i - 1]]}`, { class: seq[i - 1] });
  }, i * 750)));
}
$("#play").addEventListener("click", e => { e.currentTarget.blur(); play(); });
$$("#rounds button").forEach(b => b.addEventListener("click", () => {
  rounds = +b.dataset.r; b.blur(); resetGraph();
  $$("#rounds button").forEach(x => x.classList.toggle("on", x === b));
}));

/* ---------------- contexto del turno ---------------- */
const CTX = {
  debate: `Pregunta del usuario: ¿Quien tiene mejor cantera?

Debate hasta ahora:
- Paco: La Fábrica surte a más profesionales en las grandes ligas europeas que nadie...

Lo ULTIMO que dijo Paco (tu rival en este turno) fue:
"La Fábrica surte a más profesionales en las grandes ligas europeas que nadie..."

Tu respuesta tiene que partir directamente de ese ultimo mensaje: o lo refutas
con un contraargumento concreto, o lo complementas con un dato/angulo nuevo que
termine reforzando tu postura.`,
  answer: `Pregunta del usuario: ¿Quien tiene mejor cantera?`,
};
function setStyle(s) {
  $("#ctx").textContent = CTX[s];
  $$("#styles button").forEach(b => b.classList.toggle("on", b.dataset.s === s));
}
$$("#styles button").forEach(b => b.addEventListener("click", () => { b.blur(); setStyle(b.dataset.s); }));

/* ---------------- herramientas MCP ---------------- */
const TOOLS = window.TOOL_SAMPLES || [];
TOOLS.forEach((t, i) => {
  const b = el("button", $("#tools"), t.name);
  const show = () => {
    $$("#tools button").forEach(x => x.classList.toggle("on", x === b));
    $("#out").textContent = `>>> ${t.call}\n\n${t.output}`;
    $("#out").scrollTop = 0;
  };
  b.addEventListener("click", () => { b.blur(); show(); });
  if (i === 0) show();
});

/* ---------------- BDI ---------------- */
const PERS = { josep: { bar: .70, tv: .60, exp: .65, soc: .70, name: "Josep" }, paco: { bar: .70, tv: .85, exp: .55, soc: .65, name: "Paco" } };
const LABELS = { DRINK: "va a la barra a beber", REST: "busca dónde sentarse", SOCIALIZE: "se acerca a su rival", EXPLORE: "se da una vuelta por el bar" };
let who = "josep";
const rows = Object.keys(LABELS).map(k => {
  const row = el("div", $("#bars"), null, { class: "b" });
  el("span", row, k);
  const fill = el("i", el("div", row, null, { class: "tr" }));
  return { k, row, fill, val: el("span", row) };
});
function bdi() {
  const p = PERS[who];
  const [thirst, energy, soc] = ["#thirst", "#energy", "#soc"].map(id => {
    const input = $(id);
    $("output", input.parentElement).textContent = `${input.value} %`;
    return input.value / 100;
  });
  const u = {
    DRINK: thirst ** 1.2 * 1.20 + p.bar * .25,
    REST: (1 - energy) ** 1.5 * 1.15 + p.tv * .30,
    SOCIALIZE: soc * .90 + p.soc * .20 + .35,
    EXPLORE: .35 + p.exp * .25,
  };
  const best = Object.keys(u).reduce((a, b) => u[b] > u[a] ? b : a);
  rows.forEach(r => {
    r.fill.style.width = `${Math.min(u[r.k] / 1.7, 1) * 100}%`;
    r.val.textContent = u[r.k].toFixed(2);
    r.row.classList.toggle("win", r.k === best);
  });
  $("#verdict").textContent = `${p.name} ${LABELS[best]}.`;
}
$$(".bdi input").forEach(i => i.addEventListener("input", bdi));
$$("#who button").forEach(b => b.addEventListener("click", () => {
  who = b.dataset.w; b.blur();
  $$("#who button").forEach(x => x.classList.toggle("on", x === b));
  bdi();
}));

/* ---------------- A* ---------------- */
const COLS = 24, ROWS = 12, C = 50;
const cv = $("#astar"), g = cv.getContext("2d");
const blocked = new Set();
const furniture = [[3, 1, 2, 9], [8, 2, 3, 2], [8, 8, 3, 2], [14, 4, 3, 2], [14, 9, 3, 2], [19, 1, 4, 2], [19, 7, 1, 4]];
furniture.forEach(([x, y, w, h]) => { for (let i = x; i < x + w; i++) for (let j = y; j < y + h; j++) blocked.add(`${i},${j}`); });
let pos = [1, 5], goal = [21, 9], path = [], seen = [], walk = null;
function solve(a, b) {
  const key = p => p.join(",");
  const h = p => Math.abs(p[0] - b[0]) + Math.abs(p[1] - b[1]);
  const open = [{ p: a, g: 0, f: h(a), from: null }], best = { [key(a)]: 0 }, closed = new Set(), order = [];
  while (open.length) {
    open.sort((x, y) => x.f - y.f || y.g - x.g);
    const n = open.shift(), k = key(n.p);
    if (closed.has(k)) continue;
    closed.add(k); order.push(n.p);
    if (k === key(b)) { const route = []; for (let m = n; m; m = m.from) route.unshift(m.p); return { route, order }; }
    for (const [dx, dy] of [[1, 0], [-1, 0], [0, 1], [0, -1]]) {
      const p = [n.p[0] + dx, n.p[1] + dy], pk = key(p), cost = n.g + 1;
      if (p[0] < 0 || p[1] < 0 || p[0] >= COLS || p[1] >= ROWS || blocked.has(pk) || closed.has(pk) || cost >= (best[pk] ?? Infinity)) continue;
      best[pk] = cost;
      open.push({ p, g: cost, f: cost + h(p), from: n });
    }
  }
  return { route: [], order };
}
function drawBar() {
  if (!g) return;
  const css = n => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
  g.fillStyle = css("--surface"); g.fillRect(0, 0, cv.width, cv.height);
  g.globalAlpha = .22; g.fillStyle = css("--blau");
  seen.forEach(([x, y]) => g.fillRect(x * C, y * C, C, C));
  g.globalAlpha = 1; g.strokeStyle = css("--line"); g.lineWidth = 1;
  for (let x = 0; x <= COLS; x++) { g.beginPath(); g.moveTo(x * C, 0); g.lineTo(x * C, ROWS * C); g.stroke(); }
  for (let y = 0; y <= ROWS; y++) { g.beginPath(); g.moveTo(0, y * C); g.lineTo(COLS * C, y * C); g.stroke(); }
  furniture.forEach(([x, y, w, h]) => { g.fillStyle = "#7A4A2A"; g.fillRect(x * C + 4, y * C + 4, w * C - 8, h * C - 8); });
  g.fillStyle = "#fff"; g.font = "600 18px sans-serif"; g.textAlign = "center";
  g.fillText("BARRA", 4 * C, 5.6 * C); g.fillText("TV", 21 * C, 2.15 * C);
  if (path.length) {
    g.strokeStyle = css("--gold"); g.lineWidth = 7; g.lineJoin = "round"; g.beginPath();
    path.forEach(([x, y], i) => g[i ? "lineTo" : "moveTo"]((x + .5) * C, (y + .5) * C));
    g.stroke();
    g.strokeStyle = css("--gold"); g.lineWidth = 4; g.strokeRect(goal[0] * C + 8, goal[1] * C + 8, C - 16, C - 16);
  }
  const cx = (pos[0] + .5) * C, cy = (pos[1] + .5) * C;
  g.fillStyle = "#A50044"; g.beginPath(); g.arc(cx, cy, 19, 0, 7); g.fill();
  g.fillStyle = "#fff"; g.font = "700 20px sans-serif"; g.fillText("J", cx, cy + 7);
}
function send(target) {
  clearInterval(walk);
  const r = solve(pos, target);
  if (!r.route.length) return;
  goal = target; path = r.route; seen = r.order;
  $("#ainfo").textContent = `celdas exploradas: ${seen.length}\npasos de la ruta: ${path.length - 1}`;
  let i = 0;
  drawBar();
  walk = setInterval(() => {
    if (++i >= r.route.length) return clearInterval(walk);
    pos = r.route[i]; drawBar();
  }, 110);
}
cv.addEventListener("click", e => {
  const b = cv.getBoundingClientRect();
  const p = [Math.floor((e.clientX - b.left) / b.width * COLS), Math.floor((e.clientY - b.top) / b.height * ROWS)];
  if (p[0] >= 0 && p[1] >= 0 && p[0] < COLS && p[1] < ROWS && !blocked.has(p.join(","))) send(p);
});

/* ---------------- arranque ---------------- */
const indexOf = sel => slides.findIndex(s => $(sel, s));
hooks[indexOf("#graph")] = play;
hooks[indexOf("#astar")] = () => { pos = [1, 5]; send([21, 9]); };
setStyle("debate");
bdi();
scale();
setTheme(store.get("clasico-theme") || "dark");
if (isPresenter) {
  document.body.classList.add("is-presenter");
  const t0 = Date.now();
  setInterval(() => {
    const s = Math.floor((Date.now() - t0) / 1000);
    $("#ptimer").textContent = `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`;
  }, 1000);
}
const fromHash = () => (parseInt(location.hash.slice(1), 10) || 1) - 1;
go(fromHash(), 0, true);
addEventListener("hashchange", () => go(fromHash()));
if (channel && isPresenter) channel.postMessage({ hello: true });
setTimeout(() => $(".toast").classList.add("off"), 5000);
})();
