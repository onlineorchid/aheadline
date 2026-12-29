// The Connections page: a spider web of stories and what they share. Click shows details, double click moves the centre.
import { tabs, WEB_TABS } from "./chains.js";
import { s, symbol } from "./map.js";
import { $, h, plural, day, ago, tip, toast, api, job, impact, certainty, pct, outside, quote, lab, quick } from "./kit.js";

const TYPES = { country: "Countries", company: "Companies and markets", theme: "Themes", resource: "Materials and products", investor: "Investors and owners", region: "Your places", name: "People and organisations", vehicle: "Ships and planes", cable: "Undersea cables", search: "What people search for", sensor: "Measured signals", story: "Single stories" };
const ONE = { topic: "Topic", story: "Story", country: "Country", company: "Company", theme: "Theme", resource: "Material or product", investor: "Investor or owner", region: "Your places", name: "Name", vehicle: "Ship or plane", cable: "Undersea cable", search: "Many people search for this", sensor: "Measured signal" };
const isNews = n => n.type === "topic" || n.type === "story", grow = n => 6 + n.impact / 14 + Math.min(8, 1.6 * Math.log2(n.stories ?? 1));
const STRENGTH = { strong: "Strong link", possible: "Possible link", loose: "Loose link" };
let ctx, center = "", part = null, chosen = null, links = null, linksFor = "", least = 0, wish = 0, hide = new Set(), place = {}, trail = [], view = { k: 1, x: 0, y: 0 }, run = 0;
// What you moved stays where you put it: {centre: {thing: [x, y] as a share of the sheet}}. Kept in this browser.
let moved = {}, notes = null, judging = false, canJudge = false;
const keepMoved = () => { const all = Object.entries(moved).filter(([, v]) => Object.keys(v).length).slice(-12); moved = Object.fromEntries(all); ctx.keep.set("moved", moved); $("#web-tidy")?.toggleAttribute("disabled", !moved[center]); };
export const webLook = () => { const n = part?.nodes.find(x => x.id === (chosen || center)); return { center: chosen || center, words: n ? `the web of connections, looking at “${short(n.name, 120)}”` : "the web of connections" }; };
let W = 1000, H = 680;
// The picture is as large as the space it has, so that letters keep their size. More things need a larger sheet, which is then scaled down.
function measure() {
  const box = $("#canvas").getBoundingClientRect(), w = Math.max(320, box.width), h = Math.max(360, box.height), room = w * h / 23000;
  most = wish || size(room);
  const f = Math.max(1, Math.sqrt(most / room));
  W = Math.round(w * f); H = Math.round(h * f);
}
let most = 28;
const size = room => Math.max(10, Math.min(50, Math.round(room / 5) * 5));
// What this page will ask for, so that it can be fetched in advance.
export const webPaths = context => { const q = new URLSearchParams({ hours: Math.max(context.hours, 24), view: context.view }); return [`web?${q}&center=&most=${size((innerWidth - 400) * (innerHeight - 170) / 23000)}&least=0&hide=`, `web/hidden?${q}`]; };

const short = (t, n) => t.length > n ? t.slice(0, t.lastIndexOf(" ", n) > n * .6 ? t.lastIndexOf(" ", n) : n) + "…" : t;
const query = more => new URLSearchParams({ hours: Math.max(ctx.hours, 24), view: ctx.view, ...more });

export async function showWeb(context, start) {
  ctx = context;
  if (!Object.keys(moved).length) moved = ctx.keep.get("moved", {});
  const pair = start?.startsWith("pair:") ? start.slice(5).split("|") : null;
  if (pair) { trail = []; center = pair[0]; chosen = null; if (!$("#web")) build(); await connect("", "", pair); return loadLinks(); }
  if (start) { center = start; trail = []; }
  if (!$("#web")) build();
  await Promise.all([load(center), loadLinks(), ctx.overview().then(d => { joined = d.converging ?? []; if ($("#web") && !chosen && !part?.way) side(); }).catch(() => {})]);
}
const overview = () => { trail = []; center = ""; chosen = null; load(""); };

function build() {
  const box = (label, placeholder, act) => {
    const input = h("input", { type: "search", placeholder, ariaLabel: label }), list = h("ul", { className: "suggest", hidden: true });
    let timer;
    const pick = x => { input.value = x.name; list.hidden = true; act(x); };
    input.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(async () => {
      if (input.value.trim().length < 2) { list.hidden = true; return; }
      try { const { found } = await api("web/find?" + query({ q: input.value.trim() })); list.replaceChildren(...(found.length ? found.map(x => h("li", {}, h("button", { type: "button", onclick: () => pick(x) }, h("span", { className: "small quiet" }, ONE[x.type]), short(x.name, 80)))) : [h("li", { className: "quiet small pad" }, "Nothing in this time window")])); list.hidden = false; } catch { /* the next letter tries again */ }
    }, 250); });
    input.addEventListener("keydown", e => { if (e.key === "Escape") list.hidden = true; if (e.key === "Enter") { e.preventDefault(); list.querySelector("button")?.click(); } });
    return h("div", { className: "finder" }, input, list);
  };
  const from = box("Put in the centre", "Put in the centre: a story, company, country, person", x => { move(x.id); });
  const to = box("Connect with", "How is it connected with …", x => { const from = chosen || center; from ? connect(from, x.id) : (move(x.id), toast("Now choose the second thing in the same field")); });
  const filters = h("details", { className: "menu" }, h("summary", {}, "Filter"), h("div", { className: "sheet" }, Object.entries(TYPES).filter(([k]) => k !== "story").map(([k, name]) => h("label", { className: "row" }, h("input", { type: "checkbox", checked: !hide.has(k), onchange: e => { hide[e.target.checked ? "delete" : "add"](k); load(center); } }), name)),
    h("label", {}, "Stories with a certainty of at least ", h("output", {}, String(least)), h("input", { type: "range", min: 0, max: 90, step: 10, value: least, oninput: e => { least = +e.target.value; e.target.previousSibling.textContent = least; }, onchange: () => load(center) })),
    h("label", {}, "How many things to show", h("input", { type: "range", min: 12, max: 56, step: 4, value: wish || 28, onchange: e => { wish = +e.target.value; load(center); } }))));
  $("#main").replaceChildren(h("div", { id: "web", className: "web" },
    h("div", { className: "bar" }, tabs("web", "", WEB_TABS), from, to, filters, h("button", { className: "btn", id: "web-back", onclick: () => { if (!trail.length) return; const t = trail.pop(); center = t; chosen = null; load(t, true); } }, "Back"), h("button", { className: "btn", id: "web-all", onclick: overview }, "Overview"), h("button", { className: "btn", id: "web-tidy", title: "Forget what you moved", onclick: () => { delete moved[center]; keepMoved(); layout(); draw(); } }, "Tidy up")),
    h("div", { className: "canvas", id: "canvas" }, h("div", { className: "zoom" }, h("button", { ariaLabel: "Zoom in", onclick: () => zoom(1.35) }, "+"), h("button", { ariaLabel: "Zoom out", onclick: () => zoom(1 / 1.35) }, "−"), h("button", { ariaLabel: "Fit", onclick: () => { view = { k: 1, x: 0, y: 0 }; apply(); } }, "⤢"))),
    h("p", { className: "legend" }, h("span", {}, h("i", { className: "wire" }), "Said in headlines or measured"), h("span", {}, h("i", { className: "wire dashed" }), "Typical, a rule of thumb"), h("span", {}, h("i", { className: "ring" }), "Topic of several stories"), h("span", { className: "faded" }, "Faded: connected with nearly everything"), h("span", {}, "Drag to move things, click for details, double click to put something in the centre")),
    h("aside", { className: "side" }, h("div", { className: "inner", id: "web-side" }))));
}

let wave = 0, wanted = "";
// A newer picture is there. While you look at one thing, it stays as it is.
addEventListener("newer", ({ detail }) => { if (!$("#web")) return; if (detail.startsWith("web/hidden")) { links = null; loadLinks(); } else if (detail === wanted && !chosen && !part?.way) load(center, true); });
async function load(id, keep) {
  if (!$("#canvas")) return;
  measure();
  const mine = ++wave;
  let fresh;
  try { fresh = await quick(wanted = "web?" + query({ center: id, most, least, hide: [...hide].join(",") })); } catch (e) { if (mine === wave) $("#canvas")?.append(h("p", { className: "err pad" }, e.message)); return; }
  if (!$("#web") || mine !== wave) return;          // you have moved on in the meantime
  part = fresh;
  center = part.center;
  if (!keep) view = { k: 1, x: 0, y: 0 };
  $("#web-back").disabled = !trail.length; $("#web-all").disabled = !center; $("#web-tidy").disabled = !moved[center];
  if (!part.nodes.length) { $("#canvas").append(h("p", { className: "quiet pad" }, "No stories in this time window yet.")); return; }
  layout(); draw();
  if (chosen && part.nodes.some(n => n.id === chosen)) details(chosen); else { chosen = null; side(); }
}
function move(id) { if (id === center) return; trail.push(center); chosen = id; load(id); }

async function connect(a, b, way) {
  const mine = ++wave;
  let p;
  try { p = await api("web/path?" + query(way ? { way: way.join("|") } : { a, b })); } catch (e) { if (mine === wave) side(e.message); return; }
  if (!$("#web") || mine !== wave) return;
  if (!p.way.length) { side("There is no connection between these two in this time window. A longer one may show it."); return; }
  trail.push(center);
  measure();
  part = { nodes: p.nodes, edges: p.edges, center: p.way[0], way: p.way };
  $("#web-back").disabled = $("#web-all").disabled = false;
  const n = p.way.length;
  // Wide sheet: from left to right. Narrow sheet: from top to bottom.
  const wide = W > 640;
  place = {};
  p.way.forEach((id, i) => { const t = n > 1 ? i / (n - 1) : .5, side = n > 2 ? (i % 2 ? 1 : -1) : 0; place[id] = wide ? { x: 110 + (W - 220) * t, y: H / 2 + side * 60 } : { x: W / 2 + side * W * .16, y: 60 + (H - 150) * t }; });
  view = { k: 1, x: 0, y: 0 };
  draw();
  const steps = h("ol", { className: "steps" }, p.steps.map(x => h("li", {}, h("b", {}, short(x.from, 90)), h("p", {}, x.why, x.sure ? "" : h("span", { className: "small quiet" }, " (rule of thumb)")))), h("li", {}, h("b", {}, short(p.steps.at(-1).to, 90))));
  $("#web-side").replaceChildren(h("button", { className: "btn", onclick: () => { center = trail.pop() ?? ""; chosen = null; load(center); } }, "Back to the web"), h("h2", { className: "gap" }, "How they are connected"), steps, h("p", { className: "small quiet" }, "A connection is a hint to look closer. It does not prove that one caused the other."));
}

// --- layout: things push each other away, connections pull, and in the end no label covers another ---
const boxOf = n => isNews(n) ? { w: 156, up: 5 + grow(n), down: 17 + grow(n) + 13 * lines(n.name, 25, 3).length }
  : n.type === "sensor" || n.type === "vehicle" || n.type === "cable" ? { w: 140, up: 12, down: 40 } : { w: Math.min(26, n.name.length) * 6.6 + 30, up: 16, down: n.d1 != null ? 32 : 16 };
function layout() {
  const nodes = part.nodes, N = nodes.length, index = Object.fromEntries(nodes.map((n, i) => [n.id, i])), ring = new Set();
  for (const e of part.edges) { if (e.a === center) ring.add(e.b); if (e.b === center) ring.add(e.a); }
  const B = nodes.map(boxOf), E = part.edges.map(e => [index[e.a], index[e.b], e.weight]), first = nodes.filter(n => ring.has(n.id));
  // Start: the centre, around it what it is connected with, and behind each of those what belongs to it.
  const angle = {};
  first.forEach((n, i) => angle[n.id] = 2 * Math.PI * i / first.length - Math.PI / 2);
  let loose = 0, heads = 0;
  const news = nodes.filter(isNews), start = {};
  // Without a centre the topics stand in rows across the sheet, and everything else starts between the topics it belongs to.
  if (!center) {
    // Topics that share something become neighbours.
    const holds = Object.fromEntries(news.map(n => [n.id, new Set(part.edges.filter(e => e.a === n.id || e.b === n.id).map(e => e.a === n.id ? e.b : e.a))])), order = [news.shift()].filter(Boolean);
    while (news.length) { const near = n => order.slice(-3).reduce((s, o, k) => s + (k + 1) * [...holds[n.id]].filter(x => holds[o.id].has(x)).length, 0); order.push(news.splice(news.indexOf([...news].sort((a, b) => near(b) - near(a))[0]), 1)[0]); }
    news.push(...order);
    const across = Math.max(2, Math.round(Math.sqrt(news.length * W / H))), rows = Math.ceil(news.length / across); news.forEach((n, i) => { const row = Math.floor(i / across), here = row === rows - 1 ? news.length - row * across : across, col = row % 2 ? here - 1 - i % across : i % across; start[n.id] = { x: W * (col + (here < across ? .5 : row % 2 ? .62 : .42)) / here, y: H * (row + .44) / rows }; });
  }
  const P = nodes.map(n => {
    if (!center) {
      if (start[n.id]) return { ...start[n.id] };
      const mine = part.edges.filter(e => e.a === n.id || e.b === n.id).map(e => start[e.a === n.id ? e.b : e.a]).filter(Boolean), a = ++heads * 2.4;
      return { x: (mine.length ? mine.reduce((s, p) => s + p.x, 0) / mine.length : W / 2) + 70 * Math.cos(a), y: (mine.length ? mine.reduce((s, p) => s + p.y, 0) / mine.length : H / 2) + 55 * Math.sin(a) };
    }
    if (n.id === center) return { x: W / 2, y: H / 2, fixed: true };
    let a = angle[n.id], r = Math.min(.27, 300 / W);
    if (a === undefined) { const via = part.edges.find(e => (e.a === n.id && angle[e.b] !== undefined) || (e.b === n.id && angle[e.a] !== undefined)); a = (via ? angle[via.a === n.id ? via.b : via.a] : 0) + (++loose % 2 ? 1 : -1) * .13 * (loose % 5); r = Math.min(.43, 560 / W); }
    return { x: W / 2 + Math.cos(a) * r * W, y: H / 2 + Math.sin(a) * r * H };
  });
  const mine = moved[center] ?? {};
  nodes.forEach((n, i) => { if (mine[n.id]) Object.assign(P[i], { x: mine[n.id][0] * W, y: mine[n.id][1] * H, fixed: true }); });
  const flat = H / W, inside = (p, b) => { p.x = Math.min(W - b.w / 2 - 4, Math.max(b.w / 2 + 4, p.x)); p.y = Math.min(H - b.down - 4, Math.max(b.up + 4, p.y)); };
  const reach = Math.min(300, Math.sqrt(W * H / Math.max(6, N)) * .95);
  for (let step = 0; step < 220; step++) {
    const cool = 1 - step / 220, F = P.map((p, i) => { const s = start[nodes[i].id]; return s ? [(s.x - p.x) * .5, (s.y - p.y) * .5] : [0, 0]; });      // topics keep to their place
    for (let i = 0; i < N; i++) for (let j = i + 1; j < N; j++) {
      const dx = (P[j].x - P[i].x) * flat || .1, dy = P[j].y - P[i].y || .1, d2 = dx * dx + dy * dy, push = reach * reach * flat / d2 * (center ? .3 : .12), d = Math.sqrt(d2);
      F[i][0] -= dx / d * push * d / 20; F[i][1] -= dy / d * push * d / 20; F[j][0] += dx / d * push * d / 20; F[j][1] += dy / d * push * d / 20;
    }
    for (const [a, b, w] of E) { const dx = P[b].x - P[a].x, dy = P[b].y - P[a].y, d = Math.hypot(dx, dy) || 1, pull = Math.max(0, d - reach * (center ? .8 : .45)) * (center ? .05 : .12) * (.4 + w); F[a][0] += dx / d * pull; F[a][1] += dy / d * pull; F[b][0] -= dx / d * pull; F[b][1] -= dy / d * pull; }
    P.forEach((p, i) => { if (p.fixed) return; const f = Math.hypot(...F[i]) || 1, most = 26 * cool + 1; p.x += F[i][0] / f * Math.min(f, most); p.y += F[i][1] / f * Math.min(f, most); inside(p, B[i]); });
  }
  const f = W / Math.max(320, $("#canvas").getBoundingClientRect().width);          // the zoom buttons take part, so that nothing hides behind them
  P.push({ x: W - 31 * f, y: 64 * f, fixed: true }); B.push({ w: 58 * f, up: 62 * f, down: 62 * f });
  for (let step = 0; step < 500; step++) {
    let moved = false;
    for (let i = 0; i <= N; i++) for (let j = i + 1; j <= N; j++) {
      const a = P[i], b = P[j], dx = b.x - a.x, ox = (B[i].w + B[j].w) / 2 + 8 - Math.abs(dx), up = b.y >= a.y, oy = (up ? B[i].down + B[j].up : B[j].down + B[i].up) + 5 - Math.abs(b.y - a.y);
      if (ox <= 0 || oy <= 0) continue;
      if (a.fixed && b.fixed) continue;
      moved = true;
      const share = a.fixed || b.fixed ? 1 : .5, sideways = ox < oy * 1.2, by = (sideways ? ox * (dx >= 0 ? 1 : -1) : oy * (up ? 1 : -1)) * share + (Math.random() - .5);
      if (!a.fixed) { a[sideways ? "x" : "y"] -= by; inside(a, B[i]); }
      if (!b.fixed) { b[sideways ? "x" : "y"] += by; inside(b, B[j]); }
    }
    if (!moved) break;
  }
  place = Object.fromEntries(nodes.map((n, i) => [n.id, { x: P[i].x, y: P[i].y }]));
}

function lines(text, n, max) {
  const out = [""];
  for (const w of text.split(" ")) { if ((out.at(-1) + " " + w).trim().length <= n) out[out.length - 1] = (out.at(-1) + " " + w).trim(); else if (out.length < max) out.push(w); else { out[max - 1] = short(out[max - 1], n - 1).replace(/…$/, "") + "…"; break; } }
  return out;
}

let layer;
function draw() {
  const mine = ++run, svg = s("svg", { viewBox: `0 0 ${W} ${H}`, role: "group", "aria-label": "Web of connections" });
  layer = s("g");
  const wires = s("g"), dots = s("g"), at = id => place[id];
  for (const e of part.edges) {
    const a = at(e.a), b = at(e.b), pos = { x1: a.x, y1: a.y, x2: b.x, y2: b.y };
    const line = s("line", { class: (e.a.startsWith("cable:") || e.b.startsWith("cable:") ? "wire rope" : "wire") + (e.sure ? "" : " dashed"), ...pos, "stroke-width": (1 + e.weight * 1.2).toFixed(1) }), hit = s("line", { class: "wirehit", ...pos });
    hit.addEventListener("pointermove", ev => { tip(ev, [e.why, `${short(name(e.a), 60)} and ${short(name(e.b), 60)}`]); });
    hit.addEventListener("pointerleave", () => tip());
    const g = s("g", { class: "edge" }, line, hit);
    g.dataset.a = e.a; g.dataset.b = e.b;
    wires.append(g);
  }
  for (const n of part.nodes) dots.append(knot(n));
  layer.append(wires, dots); svg.append(layer);
  const old = $("#canvas").querySelector("svg.net"); svg.classList.add("net");
  for (const x of $("#canvas").querySelectorAll("p")) x.remove();
  old ? old.replaceWith(svg) : $("#canvas").prepend(svg);
  let from = null;
  svg.addEventListener("pointerdown", e => { if (e.pointerType === "mouse" && !e.target.closest(".knot")) { from = [e.clientX, e.clientY, view.x, view.y]; svg.setPointerCapture(e.pointerId); } });
  svg.addEventListener("pointermove", e => { if (from) { const f = W / svg.getBoundingClientRect().width; view.x = from[2] + (e.clientX - from[0]) * f; view.y = from[3] + (e.clientY - from[1]) * f; apply(); } });
  svg.addEventListener("pointerup", e => { if (from && Math.hypot(e.clientX - from[0], e.clientY - from[1]) < 4 && chosen) { chosen = null; mark(); side(); } from = null; });
  svg.addEventListener("pointercancel", () => { from = null; });
  svg.addEventListener("wheel", e => { if (e.ctrlKey || e.metaKey) { e.preventDefault(); zoom(Math.exp(-e.deltaY / 200)); } }, { passive: false });
  if (mine === run) { apply(); mark(); }
}
const name = id => part.nodes.find(n => n.id === id)?.name ?? id;
function apply() { layer?.setAttribute("transform", `translate(${view.x} ${view.y}) scale(${view.k})`); }
function zoom(f) { const k = Math.min(4, Math.max(.5, view.k * f)), r = k / view.k; view = { k, x: W / 2 - (W / 2 - view.x) * r, y: H / 2 - (H / 2 - view.y) * r }; apply(); }

// --- moving things by hand -------------------------------------------------------------------------
// What hangs only on the thing you move comes along. Everything else stays, the lines follow, and small things in the way step aside.
let spots = {}, lines_ = {};
function wiresOf() {
  spots = {}; lines_ = {};
  for (const g of layer.querySelectorAll(".knot")) spots[g.dataset.id] = g;
  for (const g of layer.querySelectorAll(".edge")) for (const [end, id] of [["1", g.dataset.a], ["2", g.dataset.b]]) (lines_[id] ??= []).push([end, g.children]);
}
function put(id, x, y) {
  place[id] = { x, y };
  spots[id]?.setAttribute("transform", `translate(${x} ${y})`);
  for (const [end, lines] of lines_[id] ?? []) for (const l of lines) { l.setAttribute("x" + end, x); l.setAttribute("y" + end, y); }
}
function grab(id) {
  const near = i => part.edges.filter(e => e.a === i || e.b === i).map(e => e.a === i ? e.b : e.a), fixed = moved[center] ?? {};
  const along = [id, ...near(id).filter(o => near(o).length === 1 && !fixed[o] && o !== center)], begin = Object.fromEntries(along.map(i => [i, { ...place[i] }])), touched = new Set(along), box = Object.fromEntries(part.nodes.map(n => [n.id, boxOf(n)]));
  wiresOf();
  return {
    to(dx, dy) {
      for (const i of along) put(i, begin[i].x + dx, begin[i].y + dy);
      for (const n of part.nodes) {                 // step aside
        if (along.includes(n.id) || fixed[n.id] || n.id === center) continue;
        for (const i of along) {
          const a = place[i], b = place[n.id], A = box[i], B = box[n.id], ox = (A.w + B.w) / 2 + 6 - Math.abs(b.x - a.x), under = b.y >= a.y, oy = (under ? A.down + B.up : B.down + A.up) + 4 - Math.abs(b.y - a.y);
          if (ox <= 0 || oy <= 0) continue;
          touched.add(n.id);
          ox < oy ? put(n.id, b.x + ox * (b.x >= a.x ? 1 : -1), b.y) : put(n.id, b.x, b.y + oy * (under ? 1 : -1));
        }
      }
    },
    done() { if (part.way) return; const m = moved[center] ??= {}; for (const i of touched) m[i] = [+(place[i].x / W).toFixed(4), +(place[i].y / H).toFixed(4)]; keepMoved(); spots[id]?.classList.add("held"); } };
}

function knot(n) {
  const p = place[n.id], g = s("g", { class: `knot ${n.type}${n.id === center ? " centre" : ""}${n.hub ? " hub" : ""}${n.group ? " g-" + n.group : ""}`, transform: `translate(${p.x} ${p.y})`, tabindex: 0, role: "button", "aria-label": `${ONE[n.type]}: ${n.name}` });
  g.dataset.id = n.id;
  const label = (text, y, cls) => s("text", { class: cls, y }, text);
  if (isNews(n)) {
    const r = grow(n), b = boxOf(n);
    if (n.type === "topic") g.append(s("circle", { class: "halo", r: r + 3.5 }));
    g.append(s("rect", { class: "hitbox", x: -b.w / 2, y: -b.up, width: b.w, height: b.up + b.down - 6 }), s("circle", { class: "dot", r }), ...lines(n.name, 25, 3).map((t, i) => label(t, r + 13 + i * 13, "l")));
  } else if (n.type === "sensor") g.append(s("rect", { class: "hitbox", x: -65, y: -12, width: 130, height: 50 }), s("path", { class: "shape", d: "M0,-9L9,0L0,9L-9,0Z" }), ...lines(n.name, 24, 2).map((t, i) => label(t, 22 + i * 12, "l")));
  else if (n.type === "cable") g.append(s("rect", { class: "hitbox", x: -65, y: -14, width: 130, height: 48 }), s("path", { class: "coil", d: "M-13,0C-9,-9 -4,-9 0,0S9,9 13,0" }), ...lines(n.name, 24, 2).map((t, i) => label(t, 22 + i * 12, "l b")));
  else if (n.type === "vehicle") { const i = symbol(n.ship ? "ship" : "plane"); i.setAttribute("x", -9); i.setAttribute("y", -9); i.setAttribute("width", 18); i.setAttribute("height", 18); g.append(s("circle", { class: "hitbox", r: 13 }), i, label(n.name, 23, "l b")); }
  else {
    const text = short(n.name, 26), glass = n.type === "search" ? 15 : 0, w = text.length * 6.6 + 18 + glass;
    g.append(s("rect", { class: "shape", x: -w / 2, y: -12, width: w, height: 24, rx: n.type === "country" ? 3 : 12 }), label(text, 4.5, "in"));
    if (glass) { g.lastChild.setAttribute("x", glass / 2); g.append(s("path", { class: "glass", d: `M${-w / 2 + 17},3l4,4M${-w / 2 + 18.5},-1a4,4 0 1,1 -8,0a4,4 0 1,1 8,0` })); }
    if (n.d1 != null) g.append(s("text", { class: "l " + (n.d1 > 0 ? "up" : n.d1 < 0 ? "down" : ""), y: 26 }, pct(n.d1)));
  }
  let clicks = 0, hold = null, dragged = false;
  g.addEventListener("pointerdown", e => { if (e.button) return; e.stopPropagation(); dragged = false; hold = { x: e.clientX, y: e.clientY, f: W / $("#canvas").getBoundingClientRect().width / view.k, act: null }; g.setPointerCapture(e.pointerId); });
  g.addEventListener("pointermove", e => { if (!hold) return; const dx = e.clientX - hold.x, dy = e.clientY - hold.y; if (!hold.act && Math.hypot(dx, dy) < 5) return; if (!hold.act) { hold.act = grab(n.id); g.classList.add("moving"); tip(); } dragged = true; hold.act.to(dx * hold.f, dy * hold.f); });
  const drop = () => { if (hold?.act) hold.act.done(); hold = null; g.classList.remove("moving"); };
  g.addEventListener("pointerup", drop); g.addEventListener("pointercancel", drop);
  g.addEventListener("click", e => { e.stopPropagation(); if (dragged) { dragged = false; return; } if (++clicks > 1) { clicks = 0; tip(); move(n.id); return; } details(n.id); setTimeout(() => clicks = 0, 380); });
  g.addEventListener("keydown", e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); chosen === n.id ? move(n.id) : details(n.id); } const by = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[e.key]; if (by) { e.preventDefault(); const act = grab(n.id); act.to(by[0] * 24, by[1] * 24); act.done(); } });
  if (moved[center]?.[n.id]) g.classList.add("held");
  g.addEventListener("pointermove", e => { if (e.pointerType === "mouse" && !hold) { e.stopPropagation(); tip(e, [n.name, n.means ?? ONE[n.type]]); } });
  g.addEventListener("pointerleave", () => tip());
  return g;
}

// Highlight what belongs to the chosen thing.
function mark() {
  const near = new Set(chosen ? [chosen] : []);
  for (const e of part.edges) { if (e.a === chosen) near.add(e.b); if (e.b === chosen) near.add(e.a); }
  for (const g of layer.querySelectorAll(".knot")) { g.classList.toggle("dim", !!chosen && !near.has(g.dataset.id)); g.classList.toggle("on", g.dataset.id === chosen); }
  for (const g of layer.querySelectorAll(".edge")) g.classList.toggle("dim", !!chosen && g.dataset.a !== chosen && g.dataset.b !== chosen);
}

function details(id) {
  chosen = id; mark();
  const n = part.nodes.find(x => x.id === id), first = +id.split(":")[1], mine = part.edges.filter(e => e.a === id || e.b === id).sort((a, b) => b.weight - a.weight);
  $("#web-side").replaceChildren(h("div", {}, h("button", { className: "btn", onclick: () => { chosen = null; mark(); side(); } }, "Close"), h("p", { className: "small quiet gap" }, n.type === "topic" ? `Topic of ${plural(n.stories, "story", "stories")}` : ONE[n.type]), h("h1", {}, n.name), n.hub ? h("p", { className: "small quiet" }, "Nearly every topic touches this, so a line to it says little.") : "",
    isNews(n) ? [h("p", { className: "scores" }, impact({ score: n.impact, word: n.impact >= 75 ? "Very high" : n.impact >= 50 ? "High" : n.impact >= 25 ? "Medium" : "Low" }), certainty({ score: n.certainty })), h("p", { className: "small quiet" }, [ctx.place(n.country), plural(n.outlets, "outlet"), ago(n.last)].filter(Boolean).join(", ")), h("p", { className: "means" }, n.means), h("p", { className: "origin" }, lab("estimated"), " impact, ", lab("derived"), " certainty")] : n.means ? h("p", { className: "means" }, n.means) : "",
    n.type === "company" ? h("p", { className: "small" }, n.d1 != null ? `${pct(n.d1)} in a day, ${pct(n.w1)} in a week. ` : "", n.gauge ? h("a", outside(quote(n.ticker)), n.ticker) : h("a", { href: `#stocks/${n.ticker}` }, "Owners, holdings and what moves with it")) : "", n.type === "resource" ? h("p", { className: "small" }, h("a", { href: `#web/supply/${id.split(":")[1]}` }, "Show its supply chain")) : "", n.type === "region" ? h("p", { className: "small" }, h("a", { href: id.startsWith("region:") ? `#web/places/${id}` : "#web/places" }, "What happens there, and who is behind it")) : "", n.type === "investor" ? h("p", { className: "small" }, h("a", { href: `#stocks/money/${encodeURIComponent(id.slice(9))}` }, "Everything it holds"), ", ", h("a", outside(n.link), "source")) : "",
    h("div", { className: "actions gap" }, isNews(n) ? h("button", { className: "btn main", onclick: () => ctx.openStory(first) }, n.type === "topic" ? "Open the main story" : "Open the story") : "", id !== center ? h("button", { className: "btn", onclick: () => move(id) }, "Put in the centre") : "", n.type === "cable" ? h("button", { className: "btn", onclick: () => ctx.showCable(id.slice(6)) }, "Show it on the map") : ""),
    h("h2", { className: "gap" }, `Connected with ${plural(n.degree, "thing")}`), h("ul", { className: "joins" }, mine.map(e => { const o = e.a === id ? e.b : e.a; return h("li", {}, h("button", { className: "link story-link", onclick: () => details(o) }, short(name(o), 110)), h("p", { className: "small quiet" }, e.why, e.sure ? "" : ". A rule of thumb, not said in the news")); })),
    mine.length < n.degree ? h("p", { className: "small quiet" }, id === center ? "Show more things with the filter." : "Put it in the centre to see the rest.") : ""));
}

// --- unexpected links -----------------------------------------------------------------------------
async function loadLinks() {
  const key = query({}).toString();
  if (links && linksFor === key) { if (!chosen && !part?.way) side(); return; }
  try { const r = await quick("web/hidden?" + query({})); links = r.links; notes = r.analysis; canJudge = r.ai; linksFor = key; } catch { links = []; notes = null; }
  if ($("#web") && !chosen && !part?.way) side();
  if (canJudge && !notes && links.length > 1) judge();
}
// The language model says in a few sentences what the links together point to, and which are worth a look.
async function judge() {
  if (judging) return;
  judging = true;
  const key = linksFor;
  if (!chosen && !part?.way) side();
  try { const r = await job("web/analysis?" + query({}), {}); if (key === linksFor) notes = r; } catch (e) { if (key === linksFor) notes = { error: e.message, links: {} }; }
  judging = false;
  if ($("#web") && !chosen && !part?.way) side();
}
const WORTH = { look: "Worth a look", known: "Well-known connection", chance: "Probably chance" };
const noteOf = x => notes?.links?.[`${x.a.id}|${x.b.id}`];
export const linkCard = (x, open, note) => h("li", { className: "pair" + (note ? " " + note.worth : "") }, h("button", { onclick: open }, h("span", { className: "strength " + x.strength }, STRENGTH[x.strength], note ? h("span", { className: "worth" }, `, ${WORTH[note.worth].toLowerCase()}`) : ""), h("span", { className: "ends" }, h("span", { className: "g-" + x.a.group }, x.a.name), h("span", { className: "between" }, x.way.slice(1, -1).map((w, i) => [i ? " and " : "", w.name])), h("span", { className: "g-" + x.b.group }, x.b.name)),
  note?.text ? h("span", { className: "small" }, note.text) : h("span", { className: "small quiet" }, x.why.join(". ") + ".")));
// Several signs from one place: which kinds, what they say, and whether anybody reports it already.
export const signCard = (ctx, x, small) => h("li", { className: "sign" + (x.early ? " early" : "") }, h("div", { className: "signhead" }, h("h3", {}, ctx.place(x.country) ?? x.country), h("span", { className: "tag " + (x.early ? "early" : "") }, x.early ? "Few reports yet" : "Widely reported"), h("span", { className: "small quiet", title: "How strong the signs are together, from 0 to 100. Only different kinds count." }, `${x.about ? `${x.about}, ` : ""}${x.kinds} kinds, strength ${x.score}`)),
  x.ai ? h("p", {}, h("span", { className: "ai", title: "Written by the language model. It can be wrong." }, "AI"), x.ai) : "",
  h("ul", { className: "why" }, x.signs.slice(0, small ? 4 : 6).map((r, i) => h("li", {}, h("span", { className: "kindtag" }, KIND[r.kind] ?? r.kind), r.ref.story ? h("button", { className: "link", onclick: () => ctx.openStory(r.ref.story) }, r.text) : r.ref.gauge ? h("a", { href: "#vitals/" + (FIELD[r.kind] ?? "all") }, r.text) : r.text))),
  x.blind?.length ? h("p", { className: "small quiet" }, `Not measured there: ${x.blind.join(", ").toLowerCase()}. So these signs may be missing.`) : "",
  h("p", { className: "small" }, h("a", { href: "#web/country:" + x.country }, "Show connections"), x.story ? [", ", h("button", { className: "link", onclick: () => ctx.openStory(x.story) }, "open the story")] : ""));
const KIND = { news: "News", attention: "Attention", sea: "Ships", port: "Ports", air: "Air traffic", gps: "GPS", military: "Military flights", airport: "Airports", internet: "Internet", water: "Water", weather: "Weather", search: "Searches", talk: "Social media", market: "Prices", odds: "Betting odds", rail: "Railways", road: "Roads" };
const FIELD = { sea: "sea", port: "sea", air: "air", gps: "air", military: "air", airport: "air", water: "water", weather: "weather", rail: "land", road: "land" };

let joined = [];
function side(message) {
  const card = x => linkCard(x, () => connect(x.a.id, x.b.id, x.way.map(w => w.id)), noteOf(x)), weak = (links ?? []).filter(x => ["known", "chance"].includes(noteOf(x)?.worth)), rest = (links ?? []).filter(x => !weak.includes(x));
  $("#web-side")?.replaceChildren(h("div", {}, message ? h("p", { className: "note" }, message) : "", part && !part.center && !part.way && part.topics ? h("p", { className: "small quiet" }, `${plural(part.topics, "topic")} from ${plural(part.stories, "story", "stories")}. The picture shows the ${part.nodes.filter(isNews).length} that matter most, from as many places as possible.`) : "", joined.length && !part?.center && !part?.way ? h("section", { className: "gap" }, h("h2", {}, "Several signs, one place"), h("p", { className: "small quiet" }, "Independent kinds of signs that point to the same place at the same time."), h("ul", { className: "signs one" }, joined.slice(0, 3).map(x => signCard(ctx, x, true)))) : "", h("h2", { className: part?.topics && !part.center ? "gap" : "" }, "Unexpected links"),
    judging ? h("p", { className: "quiet small" }, "The language model is looking at the links") : notes?.summary ? h("div", { className: "judged" }, h("p", {}, notes.summary), h("p", { className: "origin" }, lab("estimated"), ` by ${notes.model}, ${ago(notes.ts)}. `, h("button", { className: "link small", onclick: () => { notes = null; judge(); } }, "Again"))) : notes?.error ? h("p", { className: "small quiet" }, `No analysis: ${notes.error}. `, h("button", { className: "link small", onclick: () => { notes = null; judge(); } }, "Try again")) : "",
    notes?.summary ? "" : h("p", { className: "small quiet" }, "Topics from different places or subjects that share something. Strong: a ship, a cable, a flight or several names in common, and both sides well reported. A link is a hint, not a proof."),
    !links ? h("p", { className: "quiet small pad" }, "Looking for links") : links.length ? [rest.length ? h("ul", { className: "pairs" }, rest.map(card)) : h("p", { className: "quiet" }, "Nothing stands out."), weak.length ? h("details", { className: "gap" }, h("summary", {}, `${plural(weak.length, "link")} that ${weak.length === 1 ? "says" : "say"} little`), h("ul", { className: "pairs" }, weak.map(card))) : ""] : h("p", { className: "quiet" }, "None found in this time window. Try a longer one.")));
}
