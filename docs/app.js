// Insight Copilot page: parallax scrolling, the ask flow, results, schema cards.
import { render as renderChart } from "./chart.js";

const API = window.COPILOT_API || "";
const $ = s => document.querySelector(s);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const nf = v => typeof v === "number" ? v.toLocaleString("en-US", { maximumFractionDigits: 2 }) : esc(v ?? "–");
const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
let history = [], busy = false, lastResult = null;
window.__asks = 0;

// ---------- 2.5D parallax: every [data-depth] layer moves at its own speed ----------
const layers = [...document.querySelectorAll("[data-depth]")], bands = [...document.querySelectorAll("[data-band]")];
let mx = 0, my = 0, ticking = false;
function paint() {
  ticking = false;
  const y = scrollY, vh = innerHeight;
  layers.forEach(el => {
    const d = Number(el.dataset.depth);
    el.style.transform = `translate3d(${(mx * d * -30).toFixed(1)}px, ${(y * d + my * d * -20).toFixed(1)}px, 0) var(--turn, rotate(0deg))`;
  });
  bands.forEach(img => {
    const r = img.parentElement.getBoundingClientRect();
    img.style.transform = `translate3d(0, ${((r.top + r.height / 2 - vh / 2) * -Number(img.dataset.band)).toFixed(1)}px, 0)`;
  });
}
const queue = () => { if (!ticking) { ticking = true; requestAnimationFrame(paint); } };
if (!reduce) {
  addEventListener("scroll", queue, { passive: true });
  addEventListener("pointermove", e => { mx = e.clientX / innerWidth - .5; my = e.clientY / innerHeight - .5; queue(); }, { passive: true });
  paint();
}

// ---------- "How it works": the sticky photo follows the step in view ----------
const steps = document.querySelectorAll(".step");
const stepObserver = new IntersectionObserver(entries => entries.forEach(e => {
  if (!e.isIntersecting) return;
  const n = e.target.dataset.step;
  steps.forEach(s => s.classList.toggle("active", s === e.target));
  document.querySelectorAll(".how-photo img").forEach(img => img.classList.toggle("active", img.dataset.step === n));
}), { rootMargin: "-45% 0px -45% 0px" });
steps.forEach(s => stepObserver.observe(s));


// ---------- 3D: cards lean toward the pointer, with a glare that follows it ----------
function tilt(el) {
  const max = Number(el.dataset.tilt || 8);
  el.addEventListener("pointermove", e => {
    const r = el.getBoundingClientRect(), px = (e.clientX - r.left) / r.width, py = (e.clientY - r.top) / r.height;
    el.classList.add("tilting");
    el.style.setProperty("--gx", `${(px * 100).toFixed(1)}%`); el.style.setProperty("--gy", `${(py * 100).toFixed(1)}%`);
    const turn = `perspective(1000px) rotateX(${((.5 - py) * max).toFixed(2)}deg) rotateY(${((px - .5) * max).toFixed(2)}deg)`;
    if (el.dataset.depth) el.style.setProperty("--turn", turn); else el.style.transform = turn;
  });
  el.addEventListener("pointerleave", () => { el.classList.remove("tilting"); el.style.transform = ""; el.style.removeProperty("--turn"); });
}

// ---------- buttons: a ripple where you press, and a slight pull toward the pointer ----------
document.addEventListener("pointerdown", e => {
  const b = e.target.closest(".btn, .chips button");
  if (!b) return;
  const r = b.getBoundingClientRect(), dot = document.createElement("span");
  dot.className = "ripple"; dot.style.left = `${e.clientX - r.left}px`; dot.style.top = `${e.clientY - r.top}px`;
  b.appendChild(dot); setTimeout(() => dot.remove(), 700);
});
function magnet(b) {
  b.addEventListener("pointermove", e => {
    const r = b.getBoundingClientRect();
    b.style.translate = `${((e.clientX - r.left - r.width / 2) * .18).toFixed(1)}px ${((e.clientY - r.top - r.height / 2) * .25).toFixed(1)}px`;
  });
  b.addEventListener("pointerleave", () => { b.style.translate = ""; });
}

// ---------- 3D: panels swing up into place as they scroll into view ----------
const revealer = new IntersectionObserver(entries => entries.forEach(e => {
  if (e.isIntersecting) { e.target.classList.add("in"); revealer.unobserve(e.target); }
}), { rootMargin: "0px 0px -8% 0px" });
function decorate(root = document) {
  root.querySelectorAll(".reveal:not(.in)").forEach(el => reduce ? el.classList.add("in") : revealer.observe(el));
  if (!reduce && matchMedia("(hover: hover)").matches) {
    root.querySelectorAll(".tilt:not([data-fx])").forEach(el => { el.dataset.fx = 1; tilt(el); });
    root.querySelectorAll(".btn:not([data-fx])").forEach(el => { el.dataset.fx = 1; magnet(el); });
  }
}
decorate();

// ---------- the photo behind the glass follows the section in view ----------
const shots = [...document.querySelectorAll(".backdrop img")];
const sectionWatch = new IntersectionObserver(entries => entries.forEach(e => {
  if (e.isIntersecting) shots.forEach(img => img.classList.toggle("on", img.dataset.for === e.target.id));
}), { rootMargin: "-45% 0px -45% 0px" });
["ask", "how", "data"].forEach(id => document.getElementById(id) && sectionWatch.observe(document.getElementById(id)));

// ---------- API ----------
async function get(path) { const r = await fetch(API + path, { cache: "no-store" }); if (!r.ok) throw new Error(r.status); return r.json(); }

// The free server sleeps when idle and takes up to a minute to wake, so keep checking until it answers.
async function health(tries = 0) {
  const s = $("#status"), wait = window.COPILOT_RETRY_MS || 5000;
  try {
    const h = await get("/api/health");
    s.textContent = h.ai ? "Agents online" : "AI key missing";
    s.className = "status " + (h.ai ? "on" : "off");
  } catch {
    s.textContent = tries < 18 ? "Waking the server, about a minute" : "Server is slow to wake, still trying";
    s.className = "status";
    setTimeout(() => health(tries + 1), tries < 18 ? wait : wait * 3);
  }
}

// ---------- the ask flow ----------
const nodes = [...document.querySelectorAll("#pipeline .node")];
let timer = null;
function pipeline(state, trace) {
  clearInterval(timer);
  nodes.forEach(n => { n.className = "node"; n.querySelector("em")?.remove(); });
  if (state === "running") {              // light the agents up one by one while we wait
    let i = 0;
    nodes[0].classList.add("active");
    timer = setInterval(() => { if (i < nodes.length - 1) { nodes[i].className = "node done"; nodes[++i].classList.add("active"); } }, 1400);
  } else if (state === "done") {
    nodes.forEach(n => {
      const t = trace.filter(x => x.agent === n.dataset.agent);
      if (!t.length) return;
      n.classList.add(t.some(x => x.detail.includes("failed")) ? "failed" : "done");
      n.insertAdjacentHTML("beforeend", `<em>${esc(t.map(x => x.detail).join(" · "))}</em>`);
    });
  }
}

function showError(msg) {
  $("#answer").innerHTML = `<p class="error">${esc(msg)}</p>`;
}

function showSQL(steps) {
  const box = $("#sql-box");
  box.hidden = !steps.length;
  $("#sql").innerHTML = steps.map((s, i) => {
    const fails = (s.attempts || []).filter(a => a.error);
    const fix = s.ok && fails.length ? `<p class="fix">Fixed after ${s.attempts.length} tries. First error: <code>${esc(fails[0].error)}</code></p>` : "";
    const bad = !s.ok ? `<p class="fix">Could not run: <code>${esc(s.error)}</code></p>` : "";
    return `${steps.length > 1 ? `<h4>Step ${i + 1}: ${esc(s.question)}</h4>` : ""}${fix}${bad}<pre>${esc(s.sql || "(no SQL)")}</pre>`;
  }).join("");
}

function showTable(result) {
  lastResult = result;
  const box = $("#table-box");
  box.hidden = !result;
  if (!result) return;
  const numeric = result.columns.map((_, i) => result.rows.every(r => r[i] === null || typeof r[i] === "number"));
  $("#table thead").innerHTML = `<tr>${result.columns.map((c, i) => `<th class="${numeric[i] ? "n" : ""}">${esc(c)}</th>`).join("")}</tr>`;
  $("#table tbody").innerHTML = result.rows.slice(0, 200).map(r =>
    `<tr>${r.map((v, i) => `<td class="${numeric[i] ? "n" : ""}">${nf(v)}</td>`).join("")}</tr>`).join("");
}

async function ask(question) {
  question = question.trim();
  if (!question || busy) return;
  busy = true;
  $("#q").value = question;
  $("#ask-btn").disabled = true;
  $("#answer").innerHTML = `<p class="hint">Working on it…</p>`;
  $("#chart").innerHTML = $("#followups").innerHTML = "";
  showSQL([]); showTable(null);
  pipeline("running");
  try {
    const send = () => fetch(API + "/api/ask", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question, history }) }).catch(() => null);
    let r = await send();
    if (!r || r.status === 502) { await new Promise(ok => setTimeout(ok, 1200)); r = await send(); }   // one quiet retry for a hiccup
    if (!r) throw new Error("Couldn't reach the server. Check your connection and try again.");
    const j = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(typeof j.detail === "string" ? j.detail : `Something went wrong (${r.status}). Please try again.`);
    pipeline("done", j.trace || []);
    const nRows = (j.steps || []).reduce((s, x) => s + (x.ok ? x.result.row_count : 0), 0);
    $("#answer").innerHTML = `<p class="text"></p><p class="meta">${(j.steps || []).length} quer${(j.steps || []).length === 1 ? "y" : "ies"}, ` +
      `${nRows.toLocaleString("en-US")} rows, ${(j.ms / 1000).toFixed(1)} s${j.cached ? '<span class="tag">from cache</span>' : ""}</p>`;
    $("#answer .text").textContent = j.answer;                 // text only: the AI's words are never HTML
    const step = j.chart ? j.steps[j.chart.step] : null;
    const w = Math.round(Math.max(360, Math.min(640, $("#answer").clientWidth)));   // phones get a narrower chart
    $("#chart").innerHTML = step && step.ok ? renderChart(j.chart, step.result, w) : "";
    showSQL(j.steps || []);
    showTable((j.steps || []).find(s => s.ok)?.result || null);
    $("#followups").innerHTML = (j.follow_ups || []).map(f => `<button type="button">${esc(f)}</button>`).join("");
    history = [...history, [question, j.answer]].slice(-3);
  } catch (e) {
    pipeline("idle");
    showError(e instanceof TypeError ? "Can't reach the server. It may be waking up; try again in 30 seconds." : e.message);
  } finally {
    busy = false;
    $("#ask-btn").disabled = false;
    window.__asks++;
  }
}

$("#ask-form").addEventListener("submit", e => { e.preventDefault(); ask($("#q").value); });
$("#examples").addEventListener("click", e => { const b = e.target.closest("button"); if (b) { history = []; ask(b.textContent); } });
$("#followups").addEventListener("click", e => { const b = e.target.closest("button"); if (b) ask(b.textContent); });
$("#csv").addEventListener("click", e => {
  e.preventDefault(); e.stopPropagation();
  if (!lastResult) return;
  const cell = v => /[",\n]/.test(String(v ?? "")) ? `"${String(v).replace(/"/g, '""')}"` : String(v ?? "");
  const csv = [lastResult.columns.map(cell).join(","), ...lastResult.rows.map(r => r.map(cell).join(","))].join("\r\n");
  const a = Object.assign(document.createElement("a"), { href: URL.createObjectURL(new Blob(["﻿" + csv], { type: "text/csv" })),
    download: "insight-copilot-result.csv" });
  a.click(); URL.revokeObjectURL(a.href);
});

// ---------- examples and the data section ----------
async function loadExamples() {
  try { const ex = await get("/api/examples"); $("#examples").innerHTML = ex.map(q => `<button type="button">${esc(q)}</button>`).join(""); }
  catch { setTimeout(loadExamples, 8000); }
}
async function loadSchema() {
  try {
    const s = await get("/api/schema");
    $("#tables").innerHTML = Object.entries(s).map(([t, info]) => `<article class="table-card glass tilt reveal" data-tilt="6">
      <h3>${esc(t)} <small>${info.rows.toLocaleString("en-US")} rows</small></h3>
      <p>${esc(info.about)}</p><div class="cols">${info.columns.map(c => `<code>${esc(c)}</code>`).join("")}</div></article>`).join("");
    decorate($("#tables"));
  } catch { setTimeout(loadSchema, 8000); }
}
health(); loadExamples(); loadSchema();
