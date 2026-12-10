"use strict";
const $ = (id) => document.getElementById(id);
const COLORS = { clear: "#2e6b47", warning: "#8a5300", flooded: "#b42318" };
const SVG = "http://www.w3.org/2000/svg";
let filledSelects = false;

function el(tag, text, cls) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text; // textContent only: no HTML injection
  if (cls) node.className = cls;
  return node;
}

function svgEl(tag, attrs) {
  const node = document.createElementNS(SVG, tag);
  Object.entries(attrs).forEach(([k, v]) => node.setAttribute(k, v));
  return node;
}

async function api(path, options = {}) {
  const res = await fetch(path, { headers: { "Content-Type": "application/json" }, ...options });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) {
    const detail = Array.isArray(body.detail) ? body.detail.map((d) => d.msg).join("; ") : body.detail;
    throw new Error(detail || `Request failed (${res.status})`);
  }
  return body;
}

function say(msg, isError = false) {
  $("status").textContent = msg;
  $("status").className = isError ? "err" : "";
}

function drawMap(state) {
  const map = $("map");
  [...map.querySelectorAll("line,circle,text,polyline")].forEach((n) => n.remove());
  const pos = Object.fromEntries(state.nodes.map((n) => [n.id, n]));
  state.edges.forEach((e) => {
    const a = pos[e.from], b = pos[e.to];
    map.append(svgEl("line", { x1: a.x, y1: a.y, x2: b.x, y2: b.y, stroke: "#8aa3b5", "stroke-width": 3 }));
  });
  state.dispatches.filter((d) => d.status === "en_route").forEach((d) => {
    const pts = d.route.map((id) => `${pos[id].x},${pos[id].y}`).join(" ");
    map.append(svgEl("polyline", { points: pts, fill: "none", stroke: "#245f86", "stroke-width": 6, "stroke-dasharray": "10 6", opacity: 0.8 }));
  });
  state.nodes.forEach((n) => {
    map.append(svgEl("circle", { cx: n.x, cy: n.y, r: n.risk === "flooded" ? 16 : 11, fill: COLORS[n.risk], stroke: "#fff", "stroke-width": 3 }));
    const label = svgEl("text", { x: n.x, y: n.y - 20, "text-anchor": "middle", "font-size": 13, "font-weight": 700, fill: "#13263b" });
    label.textContent = n.id;
    map.append(label);
  });
}

function render(state) {
  if (!filledSelects) {
    state.nodes.forEach((n) => { $("dest").append(el("option", n.id)); $("wx-node").append(el("option", n.id)); });
    filledSelects = true;
  }
  drawMap(state);
  $("zones").replaceChildren(...state.nodes.map((n) => {
    const tr = el("tr");
    tr.append(el("th", n.id), el("td", String(n.rainfall_mm)), el("td", n.risk, n.risk));
    tr.firstChild.scope = "row";
    return tr;
  }));
  $("empty").hidden = state.dispatches.length > 0;
  $("dispatches").replaceChildren(...state.dispatches.slice().reverse().map((d) => {
    const tr = el("tr");
    const action = el("td");
    if (d.status !== "delivered") {
      const btn = el("button", "Mark delivered");
      btn.type = "button";
      btn.setAttribute("aria-label", `Mark ${d.id} delivered`);
      btn.addEventListener("click", () => complete(d.id));
      action.append(btn);
    }
    tr.append(el("td", d.id), el("td", `${d.quantity} ${d.item} to ${d.destination}`), el("td", d.priority),
      el("td", d.supplier), el("td", d.vehicle), el("td", d.route.join(" > ")), el("td", `${d.eta_min} min`),
      el("td", d.status.replace("_", " "), d.status), action);
    return tr;
  }));
  $("fleet").replaceChildren(...state.vehicles.map((v) =>
    el("li", `${v.id}: ${v.status.replace("_", " ")} at ${v.location}, carries ${v.capacity}`)));
  $("log").replaceChildren(...state.log.slice(0, 30).map((e) => el("li", `${e.time} ${e.agent}: ${e.message}`)));
}

async function refresh() {
  try { render(await api("/api/state")); } catch (err) { say(err.message, true); }
}

async function complete(id) {
  try { await api(`/api/dispatches/${encodeURIComponent(id)}/complete`, { method: "POST" }); say(`${id} delivered.`); refresh(); }
  catch (err) { say(err.message, true); }
}

function formJSON(form, numbers) {
  const data = Object.fromEntries(new FormData(form));
  numbers.forEach((k) => { data[k] = Number(data[k]); });
  return JSON.stringify(data);
}

document.addEventListener("DOMContentLoaded", () => {
  $("req-form").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    try {
      const d = await api("/api/requests", { method: "POST", body: formJSON(ev.target, ["quantity"]) });
      say(`${d.id} planned: ${d.vehicle} from ${d.supplier}, ETA ${d.eta_min} min.`);
      refresh();
    } catch (err) { say(err.message, true); }
  });
  $("wx-form").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    try {
      const r = await api("/api/weather", { method: "POST", body: formJSON(ev.target, ["rainfall_mm"]) });
      say(r.rerouted.length ? `Weather updated. Re-planned: ${r.rerouted.join(", ")}.` : "Weather updated. No deliveries affected.");
      refresh();
    } catch (err) { say(err.message, true); }
  });
  $("brief-btn").addEventListener("click", async () => {
    $("brief").textContent = "Generating briefing";
    try { const b = await api("/api/briefing"); $("brief").textContent = `${b.text} (source: ${b.source})`; }
    catch (err) { $("brief").textContent = err.message; }
  });
  refresh();
  setInterval(() => { if (!document.hidden) refresh(); }, 5000);
});
