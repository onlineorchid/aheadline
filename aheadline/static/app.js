import { WorldMap, loadWorld, s, symbol } from "./map.js";
import { $, h, plural, clock, day, ago, size, outside, link, quote, toast, tip, api, job, title, impact, certainty, reaction, verdict, move, book, lab, origin, peek, uses, warm } from "./kit.js";
import { checkForm } from "./check.js";
import { showStocks } from "./stocks.js";
import { sensorDetail } from "./signals.js";
import { showRising, stage, breadth, gainBars } from "./rising.js";
import { showAhead } from "./ahead.js";
import { showChains, WEB_TABS } from "./chains.js";
import { showMoney, showInvestors } from "./money.js";
import { beforeBox, showWhatIf, meaningBox, doorBox } from "./past.js";
import { showEnergy } from "./energy.js";
import { showVitals, gaugeDetail, gaugeItem, forceDetail, fleetDetail, loadWays, short } from "./vitals.js";
import { showBriefing, partLLM } from "./assistant.js";
import { showWeb, linkCard, signCard, webLook, webPaths } from "./web.js";
import { cyberBoard } from "./cyber.js";
import { lookItem, amounts, many, askField, close as closeTalk } from "./talk.js";
import { showSystem } from "./system.js";
import { showPlants, nearStory, placesNow } from "./plants.js";
import { partConnection } from "./connection.js";
import { licences, showAbout, partGuests, feedbackButton } from "./guests.js";
import { partViews, partTranslate, partAlerts, partStorage, finder } from "./options.js";

// --- state -----------------------------------------------------------------------------------------
const PAGES = { world: ["World", showWorld], rising: ["Rising", () => showRising(context)], ahead: ["Next 24 hours", () => showAhead(context)], web: ["Connections", arg => /^supply(\/|$)/.test(arg ?? "") ? showChains(context, arg.slice(7)) : /^whatif(\/|$)/.test(arg ?? "") ? showWhatIf(context, arg.slice(7)) : /^investors$/.test(arg ?? "") ? showInvestors(context) : /^places(\/|$)/.test(arg ?? "") && !meta.guest ? showPlants(context, arg.slice(7)) : showWeb(context, arg)], stocks: ["Markets", arg => /^money(\/|$)/.test(arg ?? "") ? showMoney(context, arg.slice(6)) : arg ? showMoney(context, arg) : showStocks(context)], vitals: ["Vital signs", arg => showVitals(context, arg)], energy: ["Energy", () => showEnergy(context)], briefing: ["Briefing", () => showBriefing(context)], settings: ["Settings", showSettings], system: ["System", () => showSystem(context)], about: ["About", () => showAbout(context)] };
const TOOLS = ["settings", "system", "about"], GUEST = ["world", "rising", "ahead", "web", "stocks", "vitals", "energy", "about"], TIMED = ["world", "web", "stocks", "rising"], OLD = { signals: "rising" };
const GROUPS = { conflict: "Conflict and crime", nature: "Disaster and health", power: "Politics, economy, tech", cyber: "Cyber and outages", other: "Sport, culture, other" };
const HOURS = { 6: "6 hours", 24: "24 hours", 72: "3 days", 168: "7 days", 720: "30 days" };
const keep = { get: (k, d) => { try { return JSON.parse(localStorage.getItem(k)) ?? d; } catch { return d; } }, set: (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)); } catch { /* private window */ } } };
const state = { page: "world", hours: keep.get("hours", 24), view: keep.get("view", ""), fresh: false, groups: new Set(keep.get("groups5", null) ?? [...keep.get("groups", ["conflict", "nature", "power"]), "cyber"]), region: "all", country: null, open: null, picked: null, find: "", most: 30, vehicles: keep.get("vehicles", true), sensors: keep.get("sensors", true), cables: keep.get("cables", true), forces: keep.get("forces", true), gauges: keep.get("gauges", true), lanes: keep.get("lanes", false), rails: keep.get("rails", true), roads: keep.get("roads", true), baltic: keep.get("baltic", true), places: keep.get("places", true), list: keep.get("list", "top"), minor: keep.get("minor", false), cable: null };
let meta, data, map;
// What is new since you last looked: the time of the last visit, renewed when you leave.
const seen = keep.get("seen", 0);
addEventListener("visibilitychange", () => { if (document.hidden && data) keep.set("seen", Math.round(Date.now() / 1000)); });
addEventListener("pagehide", () => { if (data) keep.set("seen", Math.round(Date.now() / 1000)); });
const seenAt = seen, isNew = st => seenAt > 0 && st.first > seenAt;

const place = cc => meta.countries[cc]?.n;
const context = {           // what the pages in other files need to know
  get meta() { return meta; }, get page() { return state.page; }, place, openStory: id => openStory(id), failed: (e, page) => failed(e, page),
  get data() { return data; }, refresh: loud => refresh(loud), keep, chips: st => chips(st),
  get hours() { return state.hours; }, get view() { return state.view; }, nice: n => nice(n), showCable: name => showCable(name),
  overview: async () => data ??= await api(ask()) };
const ask = () => `overview?hours=${state.hours}&view=${encodeURIComponent(state.view)}`;
addEventListener("signed-out", () => signIn().catch(begin));

// --- sign in ---------------------------------------------------------------------------------------
async function signIn() {
  const { password_set, imprint, privacy } = await api("hello"), invited = location.hash.match(/^#join\/((?:ah|nr)-[a-z2-7]{26})$/)?.[1];
  if (invited) history.replaceState(null, "", location.pathname);        // the code does not stay in the address
  $("#top").hidden = true;
  map = null;
  const error = h("p", { className: "err small", ariaLive: "polite", id: "door-error" });
  const input = h("input", { type: "password", id: "password", autocomplete: "current-password", required: true, "aria-describedby": "door-error" });
  const form = h("form", { className: "form", onsubmit: async e => {
    e.preventDefault();
    if (!input.value) { error.textContent = "Enter your password first."; return; }
    try { await api("login", { password: input.value }); begin(); } catch (x) { error.textContent = x.message; input.select(); }
  } }, h("label", {}, "Password or invitation code", input), error, h("button", { className: "btn main" }, "Sign in"));
  $("#main").replaceChildren(h("div", { className: "door" }, h("h1", {}, "Aheadline"),
    password_set ? form : [h("p", {}, "This page stays locked until you choose a password. On the Pi, run:"), h("p", { style: null }, h("code", {}, "cd ~/aheadline && .venv/bin/python -m aheadline password")),
      h("div", { className: "actions" }, h("button", { className: "btn", onclick: begin }, "Check again"))], imprint || privacy ? h("p", { className: "small quiet doorlinks" }, imprint ? h("a", outside(imprint), "Legal notice") : "", imprint && privacy ? ", " : "", privacy ? h("a", outside(privacy), "Privacy") : "") : ""));
  if (invited && password_set) { input.value = invited; form.requestSubmit(); } else if (password_set) input.focus();
}

let early = null;                                   // the first page, asked for together with everything else
async function start() {
  const { signed_in } = await api("hello");
  if (!signed_in) { loadWorld().catch(() => {}); return signIn(); }        // the outlines of the countries come while the password is typed
  const page = location.hash.slice(1).split("/")[0];
  if (!page || page === "world") { early = api(ask()); early.catch(() => {}); }
  [meta] = await Promise.all([api("meta"), loadWorld()]);
  $("#talk").hidden = true;
  Object.assign(book, meta.facts);
  $("#top").hidden = false;
  if (meta.guest) { meta.ai = meta.deep = false; const n = WEB_TABS.findIndex(t => t[0] === "places"); if (n >= 0) WEB_TABS.splice(n, 1); }
  $("#nav").replaceChildren(...Object.entries(PAGES).filter(([id]) => !TOOLS.includes(id) && (!meta.guest || GUEST.includes(id))).map(([id, [name]]) => h("a", { href: "#" + id }, name)));
  const hours = h("select", { ariaLabel: "Time window", id: "hours", onchange: e => { state.hours = +e.target.value; keep.set("hours", state.hours); refresh(true); } }, Object.entries(HOURS).map(([n, name]) => h("option", { value: n, selected: +n === state.hours }, name)));
  const looks = { "": "Auto", light: "Light", dark: "Dark" }, look = h("button", { className: "icon", onclick: () => { const all = Object.keys(looks), next = all[(all.indexOf(keep.get("look", "")) + 1) % 3]; keep.set("look", next); dress(next); toast(`Colours: ${looks[next]}`); } }, h("i"));
  look.title = "Light, dark or automatic"; look.setAttribute("aria-label", look.title);
  $("#tools").replaceChildren(meta.ai ? askField(context, looking) : "", h("span", { id: "timed" }, h("select", { id: "view", ariaLabel: "View", onchange: e => { if (e.target.value === "+") { part = "views"; location.hash = "#settings"; return; } state.view = e.target.value; keep.set("view", state.view); refresh(true); } }), hours), look, ...(meta.guest ? [feedbackButton(() => location.hash.slice(1) || "world"), h("a", { href: "#about", id: "to-about" }, "About"), h("button", { className: "link", onclick: async () => { await api("logout", {}).catch(() => {}); location.reload(); } }, "Sign out")] : TOOLS.filter(id => id !== "about").map(id => h("a", { href: "#" + id, id: "to-" + id }, PAGES[id][0]))));
  route();
  if (meta.guest) { $("#view").hidden = true; state.view = ""; } else fillViews();
  clearTimeout(advance); advance = setTimeout(ahead, 1500);
}
// The pages behind the tabs, one after the other and only while the browser has nothing else to do. The server does not count this as looking.
let advance;
async function ahead() {
  if (!data) { advance = setTimeout(ahead, 1500); return; }
  for (const path of ["ahead", ...webPaths(context), "vitals", "energy", ...(meta.guest ? [] : ["briefings"]), "money", "investors", "supply", "whatif", ...(meta.plants ? ["plants"] : [])]) {
    if (document.hidden) return;
    if (!peek(path)) try { await api(path, undefined, true); } catch { return; }
    await new Promise(done => (window.requestIdleCallback ?? setTimeout)(done, { timeout: 600 }));
  }
}
async function fillViews(changed = false) {
  let names;
  try { names = changed ? Object.keys((await api("settings")).views) : meta.views; } catch { return; }
  if (state.view && !names.includes(state.view)) { state.view = ""; keep.set("view", ""); }
  $("#view").replaceChildren(h("option", { value: "" }, "Everything"), ...names.map(n => h("option", { value: n }, n)), h("option", { value: "+" }, "Edit views …"));
  $("#view").value = state.view;
}
addEventListener("views-changed", () => { data = null; fillViews(true); });
addEventListener("corrected", () => { data = null; });
addEventListener("model-changed", async () => { try { meta = { ...meta, ...await api("meta") }; } catch { return; } $("#ask")?.remove(); if (meta.ai) $("#tools").prepend(askField(context, looking)); data = null; });

// What the person looks at right now, so that "this" in a question makes sense.
function looking() {
  const page = state.page, base = { page, view: TIMED.includes(page) ? state.view : "", hours: TIMED.includes(page) ? state.hours : 24 }, name = PAGES[page][0];
  if (page === "world" && typeof state.open === "number") return { ...base, story: state.open, words: `the story “${$(".detail h1")?.textContent ?? data?.stories.find(x => x.id === state.open)?.title ?? ""}”` };
  if (page === "world" && state.cable) return { ...base, words: `the undersea cable ${state.cable}` };
  if (page === "world") return { ...base, words: [state.country ? `stories from ${place(state.country)}` : state.region !== "all" ? `the map of ${meta.regions[state.region]}` : "the world map", state.view ? `view ${state.view}` : ""].filter(Boolean).join(", ") };
  if (page === "web" && /^#web\/places/.test(location.hash)) return { ...base, page: "places", hours: 72, words: `the page with your own places${/region:/.test(location.hash) ? `, the region ${$("#main h1")?.textContent ?? ""}` : ""}` };
  if (page === "web") return { ...base, hours: Math.max(24, state.hours), ...webLook() };
  if (page === "stocks") return { ...base, words: "the page with markets and stocks", tickers: [...document.querySelectorAll(".stocks .chip")].slice(0, 10).map(x => x.textContent) };
  return { ...base, words: `the page ${name}` };
}
const dress = look => look ? document.documentElement.dataset.theme = look : delete document.documentElement.dataset.theme;
dress(keep.get("look", ""));
addEventListener("keydown", e => { if (e.key === "/" && !/INPUT|TEXTAREA|SELECT/.test(document.activeElement?.tagName)) { const f = $("#main input[type=search]"); if (f) { e.preventDefault(); f.focus(); } } });

function marks() {
  for (const a of [...$("#nav").children, ...$("#tools").querySelectorAll("a")]) a.toggleAttribute("aria-current", a.hash === "#" + state.page);
  $("#timed").hidden = !TIMED.includes(state.page);
  const saved = TIMED.includes(state.page) ? data?.saved : [...uses].map(p => peek(p)?.saved).find(Boolean), stand = $("#stand");
  stand.hidden = !saved && !newer;
  if (newer) stand.replaceChildren("There is something newer for this page. ", h("button", { className: "link", onclick: again }, "Show it")); else if (saved) stand.textContent = `Aheadline has just started. This is the picture of ${Date.now() / 1000 - saved > 72000 ? day(saved) + ", " : ""}${clock(saved)}; the current one follows in a moment.`;
  if (data && $("#to-system")) { const n = data.trouble, a = $("#to-system"); a.classList.toggle("trouble", n > 0); a.title = n ? `${n} sources do not work` : "All sources work"; }
}

function route() {
  const [id, ...rest] = decodeURIComponent(location.hash.slice(1)).split("/"), arg = rest.join("/");
  if (!meta) return;
  state.page = PAGES[id] ? id : OLD[id] ?? "world"; state.arg = arg;
  if (meta.guest && !GUEST.includes(state.page)) state.page = "world";
  map = null; tip(); closeTalk();
  uses.clear(); touched = newer = false;
  marks();
  document.title = state.page === "world" ? "Aheadline" : `${PAGES[state.page][0]}, Aheadline`;
  scrollTo(0, 0);
  $("#main").replaceChildren(h("p", { className: "quiet pad" }, "Loading"));     // nothing of the old page may be clicked any more
  show();
}
// Draws the open page, and then says at the top if it is still the picture from before a restart.
const show = async () => { await PAGES[state.page][1](state.arg); marks(); };
addEventListener("checked", () => marks());
addEventListener("hashchange", route);
// Something newer has arrived for the open page. As long as you have not started to use it, it is simply drawn again.
let touched = false, newer = false;
for (const e of ["pointerdown", "keydown"]) $("#main").addEventListener(e, () => { touched = true; }, { passive: true });
const again = () => { newer = false; marks(); show(); };
addEventListener("newer", ({ detail }) => {
  if (!uses.has(detail) || state.page === "world" || detail.startsWith("web")) return;
  if (touched) { newer = true; marks(); } else again();
});

let asked = 0, soon;
async function refresh(loud) {
  if (!TIMED.includes(state.page)) return;
  if (state.page === "web") return loud ? PAGES.web[1](/^(supply|whatif|investors|places)/.test(state.arg ?? "") ? state.arg : undefined) : undefined;
  if (state.page === "stocks" && state.arg && !loud) return;      // the page of one company stays as it is while somebody reads it
  const mine = ++asked, known = loud ? peek(ask()) : null;
  const draw = fresh => { data = fresh; marks(); if (TIMED.includes(state.page) && state.page !== "web") PAGES[state.page][1](state.arg); };
  if (known && known !== data) draw(known);           // this window was open before: at once, and then what is new
  try {
    const first = early; early = null;
    const fresh = await (first ?? api(ask()));
    if (mine !== asked) return;                     // a newer request is on its way
    if (fresh === data && !(loud && !known)) marks(); else draw(fresh);         // nothing new, so nothing moves under your eyes
    clearTimeout(soon);
    if (data.writing || data.saved || data.coming) soon = setTimeout(() => refresh(), data.saved || data.coming ? 2500 : 7000);      // a newer picture is being made, or the model is just reading for this view
  } catch (e) {
    console.error(e);
    if (mine === asked && TIMED.includes(state.page) && (loud || !data)) failed(e);
  }
}
// page: who asks. If you have moved on in the meantime, the message is of no use any more.
const failed = (e, page = state.page) => { if (page === state.page && !$("#top").hidden) $("#main").replaceChildren(h("div", { className: "page" }, h("p", { className: "err" }, e.message), h("p", { className: "actions" }, h("button", { className: "btn", onclick: route }, "Try again")))); };
setInterval(() => { if (!document.hidden && meta) refresh(); }, 60000);
setInterval(() => { if (!document.hidden && meta && state.page === "ahead") showAhead(context); }, 300000);
addEventListener("redraw-ahead", () => { if (state.page === "ahead") showAhead(context); });
document.addEventListener("visibilitychange", () => { if (!document.hidden && meta && data && Date.now() / 1000 - data.now > 60) refresh(); });

// --- world -----------------------------------------------------------------------------------------
const loud = st => state.minor || !st.quiet, inView = st => state.groups.has(st.group) && (state.region === "all" || st.countries.some(cc => meta.countries[cc]?.r === state.region));

function chips(st, most = 4) {
  const all = Object.entries(st.stocks), named = all.filter(([, why]) => !why), themes = [...new Set(all.map(([, why]) => why).filter(Boolean))];
  if (!all.length) return null;
  return h("div", { className: "chips" }, named.slice(0, most).map(([t]) => h("span", { className: "chip", title: "Named in the story" }, t)),
    themes.slice(0, 2).map(t => h("span", { className: "chip theme", title: "Theme: " + all.filter(([, w]) => w === t).map(([x]) => x).join(", ") }, t)));
}

// rest: the other stories about the same development. They wait behind one line, so that one event does not fill the list.
const unfolded = new Set();
const opens = id => ({ onclick: () => openStory(id), onpointerenter: () => warm("story/" + id), onfocus: () => warm("story/" + id) });
const storyItem = (st, rest = [], t) => h("li", { className: "g-" + st.group }, h("button", { className: "story", ...opens(st.id) }, h("h3", {}, st.title, isNew(st) ? h("span", { className: "new" }, "new") : ""),
  h("p", { className: "facts-line" }, t && t.stage !== "steady" ? stage(t) : "", gauges(st), h("span", {}, [place(st.country), t ? breadth(t).replace("In ", "in ") : st.outlets > 1 ? plural(st.outlets, "outlet") : st.outlet, ago(st.last), t ? "" : st.rising ? "rising" : "", st.titled && data.now - st.titled < 6 * 3600 ? "new development" : "", st.wanted?.from.google ? `${many(st.wanted.from.google)}+ searches` : st.talked ? "people are talking" : ""].filter(Boolean).join(", "))),
  st.quiet ? h("p", { className: "small quiet" }, `In the background: ${st.quiet[0].toLowerCase()}${st.quiet.slice(1)}`) : st.take ? h("p", { className: "means take" }, aiTag(), st.take, since(st)) : h("p", { className: "means" }, st.impact.means, since(st)), st.match?.length ? h("p", { className: "match" }, `For ${data.view}: ${st.match.join(", ")}`) : ""),
  rest.length ? h("details", { className: "same", open: unfolded.has(st.about), ontoggle: e => unfolded[e.target.open ? "add" : "delete"](st.about) }, h("summary", {}, `${plural(rest.length, "more story", "more stories")} about this`), h("ul", {}, rest.slice(0, 40).map(sameItem))) : "");
const sameItem = x => h("li", { className: "g-" + x.group }, h("button", { className: "link story-link", ...opens(x.id) }, x.title), h("p", { className: "small quiet" }, [place(x.country), plural(x.outlets, "outlet"), ago(x.last)].filter(Boolean).join(", ")));
const aiTag = () => h("span", { className: "ai", title: "Written by the language model. It can be wrong. Everything without this mark follows fixed rules." }, "AI");
// Impact and certainty as two small signs. The words are in the story itself.
const gauges = st => h("span", { className: "gauges", title: `${st.impact.word} impact (${st.impact.score} of 100), certainty ${st.certainty.score} of 100` }, impact(st.impact, false).firstChild, h("b", {}, String(st.certainty.score)));
// The market move that says most, for the list.
function since(st) {
  const x = st.impact.expected.filter(e => e.move != null).sort((a, b) => Math.abs(b.times) - Math.abs(a.times))[0];
  return x ? h("span", { className: "quiet" }, ` ${x.name} ${x.move > 0 ? "+" : x.move < 0 ? "−" : ""}${Math.abs(x.move).toFixed(1)}% since then.`) : "";
}

let bare = false;                                   // the map stands, the stories are still to come
function showWorld() {
  if (!data) {
    if (!map || !$(".regions")) buildWorld();
    bare = true;
    $("#side").replaceChildren(h("p", { className: "quiet pad" }, "The stories are being put together"));
    return refresh(true);
  }
  const built = bare || !map || !$(".regions");     // an error message may have taken the place of the page
  if (!map || !$(".regions")) buildWorld();
  bare = false;
  const seen = data.stories.filter(inView);
  drawNow();
  drawMap(seen);
  for (const b of $(".regions").children) b.setAttribute("aria-pressed", b.dataset.region === state.region);
  if (built && state.open) { if (typeof state.open === "number") openStory(state.open); else if (state.open !== "cable" || !state.cable) state.open = null; }
  drawSide(seen);
  drawBelow();
}

// With a story open, the map shows only its own ships and planes.
const inTopic = new Set();
let spots = null;                                   // the regions with your own places, see plants.js
function drawMap(seen = data.stories.filter(inView), only = null) {
  // One minor story of a big topic is part of the picture; a topic with nothing but minor stories is not.
  inTopic.clear();
  for (const x of data.stories) if (loud(x)) inTopic.add(x.about);
  seen = seen.filter(x => inTopic.has(x.about));
  const shown = new Set(seen.map(x => x.id));
  if (map.cables.length) map.markCables(state.cables && !only, data.cables, state.cable);
  drawWays();
  const near = only && typeof state.open === "number" ? new Set((spots?.near[state.open] ?? []).map(x => x[0])) : null;
  map.update({ places: state.places && meta.plants && spots && !state.cable ? spots.regions.filter(r => near ? near.has(r.id) : !only) : [], forces: state.forces && !state.cable ? only && !forcesFor ? null : { ...data.forces, planes: data.forces.planes.filter(p => p.role !== "lift" || forcesFor), always: !!forcesFor } : null, gauges: state.gauges && !only && !state.cable ? data.odd.filter(g => g.lat != null && (g.level > 1 || g.group === "sea")).map(g => ({ ...g, label: short(g) })) : [], pins: only || state.cable ? [] : pinsHere(), stories: seen, names: meta.countries, selected: state.country, countries: data.countries, groups: state.region === "all" ? state.groups : null, focus: !!only, sensors: state.sensors && !only ? data.sensors.filter(x => x.severity && !x.gauge && !x.passage && x.source !== "air_emergencies") : [],
    vehicles: only ?? (state.vehicles ? (data.vehicles ?? []).filter(v => shown.has(v.story) || v.info.emergency && (!v.info.landed || data.now - v.info.landed.ts < 12 * 3600) && v.lat != null) : []) });
}
// Railways, motorways, sea lanes and the ships of the Baltic Sea: loaded when their layer is on.
let forcesFor = false, fishAt = 0;
async function drawWays() {
  const mine = map, wish = ["lanes", "rails", "roads"].filter(k => state[k]);
  for (const k of ["lanes", "rails", "roads"]) if (!state[k] && mine.ways[k]) mine.setWay(k, null);
  try {
    const ways = await loadWays(wish);
    if (mine !== map) return;
    for (const k of wish) if (state[k] && !mine.ways[k]) mine.setWay(k, ways[k]);
    if (!state.baltic) { if (mine.fishes) mine.setTraffic(null); fishAt = 0; } else if (!mine.fishes || Date.now() - fishAt > 6e5) { fishAt = Date.now(); const r = await api("ships"); if (mine === map) mine.setTraffic(r.ships); }
  } catch { /* the map works without them */ }
}

// --- what matters right now: three lines with numbers, and the same numbers on the map ---
const pins = () => data.situation.lines.map((x, i) => ({ ...x, n: i + 1 }));
const pinsHere = () => pins().filter(p => state.region === "all" || meta.countries[p.country]?.r === state.region);
function drawNow() {
  const s = data.situation, box = $("#now");
  if (!box) return;
  box.hidden = !s.lines.length;
  const hover = (n, on) => document.querySelector(`.pin[data-n="${n}"]`)?.classList.toggle("on", on);
  box.replaceChildren(h("div", { className: "nowhead" }, h("h2", {}, data.view ? `What matters right now, ${data.view}` : "What matters right now"), h("span", { className: "small quiet" }, s.by ? [aiTag(), ` chosen and worded by ${s.by}, ${ago(s.ts)}. Certainty by fixed rules`] : data.writing ? h("span", { className: "busy" }, "By fixed rules for the moment. The AI is reading the news for this view") : [lab("derived"), " chosen by fixed rules"])),
    h("ol", {}, s.lines.map((x, i) => h("li", { className: "g-" + x.group }, h("button", { onclick: () => openStory(x.story), onpointerenter: () => { hover(i + 1, true); warm("story/" + x.story); }, onpointerleave: () => hover(i + 1, false) },
      h("span", { className: "nr" }, i + 1), h("span", {}, h("b", {}, x.text), h("span", { className: "why" }, x.why), h("span", { className: "facts-line small quiet" }, gauges({ impact: { score: x.impact, word: WORDS.find(([n]) => x.impact >= n)[1] }, certainty: { score: x.certainty } }), [place(x.country), plural(x.outlets, "outlet"), ago(x.last)].filter(Boolean).join(", "))))))));
}
const WORDS = [[75, "Very high"], [50, "High"], [25, "Medium"], [0, "Low"]];

// Undersea cables: loaded once, when the map is drawn for the first time.
let ropes;
async function loadCables() {
  try { ropes ??= await (await fetch(new URL("cables.json", import.meta.url))).json(); } catch { ropes = null; return; }
  if (map && !map.cables.length) { map.setCables(ropes); if (data) map.markCables(state.cables, data.cables, state.cable); }
}
function showCable(name) {
  state.cable = name; state.open = "cable"; state.country = state.picked = null;
  if (state.page !== "world") { location.hash = "#world"; return; }
  if (!ropes) return;
  const c = ropes.find(x => x.n === name), x = data.cables.find(y => y.name === name), side = $("#side");
  drawMap();
  map.fitCable(name);
  side.replaceChildren(h("div", { className: "detail" }, h("button", { className: "btn", onclick: () => { state.open = state.cable = null; map?.view(state.region); showWorld(); } }, "Back to the list"), h("h1", {}, c.n),
    h("p", { className: "quiet" }, [c.t === "power" ? "Undersea power cable" : "Undersea data cable", c.y ? `in service since ${c.y}` : "", c.a.length ? `also called ${c.a.join(", ")}` : ""].filter(Boolean).join(", ") + "."),
    x ? h("p", { className: "note" }, h("b", { className: x.level > 1 && !x.fixed ? "err" : "" }, x.fixed ? "Reported as repaired. " : x.how === "named" ? (x.level > 2 ? "Damage well confirmed. " : "Damage reported. ") : "Possibly affected. "), x.how === "named" ? "Headlines name this cable." : `Headlines report damage${x.sea ? ` in the area “${x.sea}”` : ""} without a name. This is one of the cables that run there.`, x.dark.length ? ` The internet is measurably disturbed in ${x.dark.map(place).join(", ")}.` : "") : h("p", {}, "No damage reported in this time window."),
    x?.stories.length ? h("ul", { className: "refs" }, x.stories.map(z => h("li", {}, h("button", { className: "link story-link", onclick: () => { state.cable = null; openStory(z.id); } }, z.title)))) : "",
    h("section", {}, h("h2", {}, "Comes ashore in"), h("ul", { className: "plainlist" }, c.at.map(([n, cc]) => h("li", {}, n, h("span", { className: "quiet" }, place(cc) ? `, ${place(cc)}` : ""))))),
    h("p", { className: "origin gap" }, lab("estimated"), " The route is schematic: real landing points, joined through the sea. Nobody publishes the exact current routes for free.")));
  if (innerWidth <= 1080) side.scrollIntoView({ block: "start" });
}

function buildWorld() {
  const box = h("div", { className: "map" });
  const regions = h("div", { className: "regions", role: "group", ariaLabel: "Region" }, Object.entries({ all: "World", ...meta.regions }).map(([id, name]) => {
    const b = h("button", { onclick: () => { state.region = id; state.most = 30; state.country = state.picked = state.open = state.cable = null; map?.view(id); showWorld(); } }, name);
    b.dataset.region = id;
    return b;
  }));
  const keys = h("div", { className: "keys" }, Object.entries(GROUPS).map(([id, name]) => h("label", { className: "g-" + id }, h("input", { type: "checkbox", checked: state.groups.has(id), onchange: e => {
    state.groups[e.target.checked ? "add" : "delete"](id); keep.set("groups5", [...state.groups]); showWorld();
  } }), name)), h("details", { className: "menu layers" }, h("summary", {}, "Layers"), h("div", { className: "sheet" }, Object.entries({ sensors: "Measured signals", gauges: "Straits, ports, airspace and more, if unusual", vehicles: "Ships and planes in the news, planes in distress", forces: "Military planes and US Navy", cables: "Undersea cables", lanes: "Sea lanes", rails: "Railways, when zoomed in", places: "Your places", roads: "Motorways, when zoomed in", baltic: "Ships in the Baltic Sea, when zoomed in", minor: "Minor stories too" }).filter(([k]) => k !== "places" || meta.plants).map(([k, name]) =>
    h("label", { className: "row" }, h("input", { type: "checkbox", checked: state[k], id: "layer-" + k, onchange: e => { state[k] = e.target.checked; keep.set(k, state[k]); showWorld(); } }), name)))));
  $("#main").replaceChildren(h("div", { className: "world" },
    h("div", { className: "chart" }, h("section", { id: "now", className: "now", hidden: true, ariaLabel: "What matters right now" }), h("div", { className: "bar" }, regions, keys), box,
      h("details", { className: "legend" }, h("summary", {}, "What the signs mean"), h("div", {}, h("span", {}, h("span", { className: "ramp" }, h("i"), h("i"), h("i"), h("i")), "Fewer to more stories"), h("span", {}, h("span", { className: "ringkey" }), "People are talking about it"), h("span", {}, h("span", { className: "nightkey" }), "Night"), meta.plants ? h("span", {}, h("span", { className: "placekey" }), "Your places: outlined is quiet or a hint, orange a signal, pink a strong one") : "", h("span", {}, h("span", { className: "dotkey" }), "The place is known; bigger means more outlets"), h("span", {}, h("span", { className: "badgekey" }, "3"), "Stories somewhere in this country; zoom in to see more countries"), h("span", {}, symbol("ship"), symbol("plane"), "Ship or plane in a story, at its measured position"), h("span", {}, symbol("sensor"), "Measured, such as an internet outage"), h("span", {}, h("i", { className: "vkey l2" }), "A strait, port, airspace or river far from its usual value; the ring shows how much is left"), h("span", {}, symbol("navy"), "US Navy, sea area of the last report"), h("span", {}, symbol("force"), "Military plane, when zoomed in"), h("span", {}, h("i", { className: "wkey rail" }), "Railway"), h("span", {}, h("i", { className: "wkey road" }), "Motorway"), h("span", {}, h("span", { className: "ropekey" }), "Undersea cable, schematic"), h("span", {}, h("span", { className: "ropekey hurt" }), "Damage reported"))),
      h("div", { className: "below", id: "below" })),
    h("aside", { className: "side", ariaLabel: "Stories" }, h("div", { className: "inner", id: "side" }))));
  map = new WorldMap(box, { tip, onCountry: cc => { state.country = state.country === cc ? null : cc; state.picked = state.open = null; showWorld(); },
    onMark: list => { if (list.length === 1) return openStory(list[0].id); state.picked = list.map(x => x.id); state.country = state.open = null; showWorld(); }, onVehicle: v => { if (v.story) return openStory(v.story); openThing(h("ul", { className: "vehicles" }, vehicle(v))); map.fit([v]); }, onGauge: g => openThing(gaugeDetail(g, place(g.country)), g.stories), onPlace: r => { location.hash = "#web/places/" + r.id; }, onForce: p => openThing(forceDetail(p, place(p.from))), onFleet: f => openThing(fleetDetail(f)), onSensor: openSensor, onCable: showCable, onPin: p => openStory(p.story) });
  loadCables().then(() => { if (state.cable && state.page === "world" && map && data) showCable(state.cable); });
  if (state.region !== "all") map.view(state.region);
}

function openThing(...content) {
  state.open = "sensor";
  $("#side").replaceChildren(h("div", { className: "detail" }, h("button", { className: "btn", onclick: () => { state.open = null; map?.view(state.region); showWorld(); } }, "Back to the list"), ...content.filter(Boolean)));
  if (innerWidth <= 1080) $("#side").scrollIntoView({ block: "start" });
}

function openSensor(x) {
  state.open = "sensor";
  $("#side").replaceChildren(h("div", { className: "detail" }, h("button", { className: "btn", onclick: () => { state.open = null; showWorld(); } }, "Back to the list"), sensorDetail(context, x, "h1")));
  if (innerWidth <= 1080) $("#side").scrollIntoView({ block: "start" });
}

function drawSide(seen) {
  if (state.open) return;
  if (state.list === "fresh" && !state.country && !state.picked && !state.find.trim()) return drawFresh();
  if (state.list === "rising" && !state.country && !state.picked && !state.find.trim()) return drawRising();
  const side = $("#side"), back = () => { state.country = state.picked = null; state.fresh = false; showWorld(); };
  let list = seen, title = state.region === "all" ? data.view || "Big stories" : `${data.view || "Big stories"}, ${meta.regions[state.region]}`;
  if (state.picked) { list = data.stories.filter(x => state.picked.includes(x.id)); title = place(list[0]?.country) ?? "Here"; }
  if (state.country) { list = data.stories.filter(x => state.groups.has(x.group) && x.countries.includes(state.country)); title = place(state.country); }
  const minor = x => !inTopic.has(x.about);
  const hiddenTopics = state.minor ? 0 : new Set(list.filter(minor).map(x => x.about)).size;
  if (!state.minor && !state.find.trim()) list = list.filter(x => !minor(x));
  const fresh = seen.filter(x => isNew(x) && (state.minor || !minor(x)));
  if (state.fresh) { list = fresh; title = "New since your last visit"; }
  const q = state.find.trim().toLowerCase(), limited = state.country || state.picked || state.fresh;
  const box = h("ul", { className: "stories" }), more = h("div", { className: "actions" });
  const fill = (n = state.most) => {
    state.most = n;
    const text = x => [x.title, x.summary ?? "", ...x.countries.map(place), ...Object.keys(x.stocks), ...Object.values(x.stocks), ...(x.match ?? [])].join(" ").toLowerCase(), found = q ? list.filter(x => q.split(/\s+/).every(w => text(x).includes(w))) : list;
    const topics = new Map();                       // one line for each development, its most important story first
    for (const x of found) topics.has(x.about) ? topics.get(x.about).push(x) : topics.set(x.about, [x]);
    const big = new Map(); if (!data.view && !limited && !q) for (const t of data.big) for (const i of t.ids) big.set(i, t);
    // First what nobody can ignore: the ten topics that most outlets in most parts of the world report. It does not depend on your own priorities.
    const top = x => big.get(x.id)?.rank ?? 999, all = [...topics.values()].map(l => l[0]), first = big.size ? [...all].sort((a, b) => top(a) - top(b)).slice(0, 10).filter(x => top(x) < 999) : [], lead = [...first, ...all.filter(x => !first.includes(x))];
    const rows = lead.slice(0, n), cut = data.view && !limited ? rows.findIndex(x => !x.match?.length) : -1, items = rows.map((x, i) => storyItem(x, topics.get(x.about).slice(1), i < first.length ? big.get(x.id) : null));
    if (first.length && rows.length > first.length) items.splice(first.length, 0, h("li", { className: "divider" }, "More, sorted by your priorities"));
    if (cut >= 0) items.splice(cut, 0, h("li", { className: "divider" }, cut ? "Everything else" : `Nothing for ${data.view} in this time window. Everything else:`));
    box.replaceChildren(...items);
    more.replaceChildren(...(hiddenTopics && !q ? [h("button", { className: "btn", onclick: () => { state.minor = true; showWorld(); } }, `Show ${plural(hiddenTopics, "minor topic")} too`)] : state.minor && !keep.get("minor", false) ? [h("button", { className: "btn", onclick: () => { state.minor = false; showWorld(); } }, "Hide minor topics")] : []), ...(lead.length > n ? [h("button", { className: "btn", onclick: () => fill(n + 40) }, `Show more (${lead.length - n})`)] : []), ...(q ? [h("button", { className: "btn", onclick: () => lookBack(state.find) }, "Search the whole archive")] : []));
    if (!found.length) box.replaceChildren(h("li", { className: "quiet small pad" }, !data.stories.length ? "Nothing yet. The first stories appear a few minutes after the start." : q ? `No story in this time window mentions “${state.find}”.` : "No stories here in this time window. Try a longer one, or switch on more topics above the map."));
  };
  const search = h("input", { type: "search", placeholder: "Search, or press Enter for the archive", ariaLabel: "Search stories", value: state.find, oninput: e => { state.find = e.target.value; state.most = 30; drawSide(seen); }, onkeydown: e => { if (e.key === "Enter" && state.find.trim()) lookBack(state.find); } });
  const typing = document.activeElement?.type === "search" && side.contains(document.activeElement) ? document.activeElement.selectionStart : null;
  side.replaceChildren(limited ? "" : sideTabs(), h("div", { className: "head" }, h("h2", {}, title), limited ? h("button", { className: "link small", onclick: back }, "Show all") : fresh.length ? h("button", { className: "link small", onclick: () => { state.fresh = true; state.most = 30; showWorld(); } }, `${fresh.length} new since ${Date.now() / 1000 - seenAt < 72000 ? clock(seenAt) : day(seenAt)}`) : h("span", { className: "quiet small" }, `Updated ${clock(data.now)}`)),
    state.country || state.picked ? "" : h("div", {}, search), h("p", { className: "small quiet key" }, impact({ score: 60, word: "" }, false).firstChild, " impact and ", h("b", {}, "75"), " certainty of 100"), box, more);
  fill();
  if (typing !== null) { search.focus(); search.setSelectionRange(typing, typing); }
}

const sideTabs = () => h("div", { className: "segments sidetabs", role: "group", ariaLabel: "List" }, [["top", "Big stories"], ["rising", "Rising"], ["fresh", "Just in"]].map(([id, name]) => h("button", { "aria-pressed": state.list === id, onclick: () => { state.list = id; keep.set("list", id); state.fresh = false; showWorld(); } }, name)));

// Topics that gain faster than before. The page Rising shows the evidence for each.
function drawRising() {
  const rows = data.rising.filter(t => state.groups.has(t.group) && (state.region === "all" || meta.countries[t.country]?.r === state.region));
  $("#side").replaceChildren(sideTabs(), h("div", { className: "head" }, h("h2", {}, "Gaining right now"), h("a", { className: "small", href: "#rising" }, "All evidence")), rows.length ? h("ul", { className: "stories" }, rows.map(t => h("li", { className: "g-" + t.group }, h("button", { className: "story", ...opens(t.id) }, h("h3", {}, t.title),
    h("p", { className: "facts-line" }, stage(t), h("span", {}, [place(t.country), t.new ? `${plural(t.new, "more outlet")} in 3 hours` : ""].filter(Boolean).join(", "))), gainBars(t.bars, 260, 26), h("p", { className: "means" }, t.channels.filter(c => c.kind !== "news").slice(0, 2).map(c => `${c.name}: ${c.text}`).join(". ")))))) : h("p", { className: "note" }, "Nothing gains clearly here right now."));
}

// Where a story stands, what it touches along the supply chain, and what to expect.
function standing(st) {
  const t = st.topic_now;
  return !t ? "" : h("section", { className: "standing" }, h("p", { className: "facts-line" }, stage(t), h("span", {}, `${breadth(t)}, number ${t.rank} of the big stories`)), gainBars(t.bars, 300, 34), h("p", { className: "small quiet" }, `New outlets per hour, last 24 hours. ${t.new ? `${plural(t.new, "more outlet")} in the last 3 hours.` : "None in the last 3 hours."}`),
    st.ahead ? h("p", { className: "small" }, h("b", {}, "By tomorrow: "), `${st.ahead.say}, ${Math.round(st.ahead.shown * 100)}%. `, h("a", { href: "#ahead" }, "Next 24 hours")) : "");
}
function chainBox(st) {
  if (!st.supply?.length && !st.touched?.length && !st.investors?.length) return "";
  return h("section", { className: "along" }, st.investors?.length ? [h("h2", {}, "Investors in this story"), h("ul", { className: "plainlist small" }, st.investors.map(x => h("li", {}, h("a", { href: `#stocks/money/${encodeURIComponent(x.name)}` }, x.name), h("span", { className: "quiet" }, `: ${x.about}${x.behind ? `. Behind it: ${x.behind}` : ""}`))))] : "", st.supply?.length ? [h("h2", {}, "Along the supply chain"), st.supply.map(x => h("div", { className: "link-in" }, h("ol", { className: "steps-way" }, x.chain.map(c => h("li", {}, h("a", { href: `#web/supply/${c.id}` }, c.name)))), h("p", { className: "small" }, x.why + "."),
      x.firms.length ? h("p", { className: "small quiet" }, "Usually affected: ", x.firms.slice(0, 5).map((f, i) => [i ? ", " : "", h("a", { href: `#stocks/${f.ticker}` }, f.name), f.way > 0 && f.by === x.name ? " (sells it)" : ""])) : "")), h("p", { className: "origin" }, lab("estimated"), " Typical links. How much of it a company really buys is not public.")] : "",
    st.touched?.length ? [h("h2", { className: st.supply?.length ? "gap" : "" }, "Who else owns or is owned"), h("ul", { className: "plainlist small" }, st.touched.map(x => h("li", {}, h("a", { href: `#stocks/${x.ticker}` }, x.name), h("span", { className: "quiet" }, `: ${x.why}`))))] : "");
}

// What came in during the last hours, newest first: stories, new developments, readings, prices.
const CAME = { new: "New", update: "Development", measured: "Measured", talk: "People talk", price: "Price" };
function drawFresh() {
  const here = x => state.region === "all" || meta.countries[x.country]?.r === state.region, rows = data.fresh.filter(x => here(x) && (!x.group || state.groups.has(x.group))), open = x => x.story ? openStory(x.story) : x.sensor && data.sensors.find(s => s.id === x.sensor) ? openSensor(data.sensors.find(s => s.id === x.sensor)) : location.hash = "#rising";
  let last = "";
  $("#side").replaceChildren(sideTabs(), h("div", { className: "head" }, h("h2", {}, "The last 12 hours"), h("span", { className: "quiet small" }, `Updated ${clock(data.now)}`)), rows.length ? h("ul", { className: "ticker" }, rows.map(x => { const hour = clock(x.ts).slice(0, 2), head = hour !== last; last = hour;
    return h("li", { className: `${x.group ? "g-" + x.group : "g-plain"}${head ? " hour" : ""}` }, h("time", {}, clock(x.ts)), h("button", { onclick: () => open(x) }, h("span", { className: "came " + x.kind }, CAME[x.kind]), h("b", {}, x.text), x.before ? h("span", { className: "small quiet" }, `Before: ${x.before}`) : "", h("span", { className: "small quiet" }, [place(x.country), x.outlets > 1 ? plural(x.outlets, "outlet") : "", `certainty ${x.certainty}`].filter(Boolean).join(", ")))); })) : h("p", { className: "quiet" }, "Nothing new in the last twelve hours here."));
}

// Every story that was ever kept.
async function lookBack(text) {
  const side = $("#side"), back = h("button", { className: "btn", onclick: () => { state.open = null; showWorld(); } }, "Back to the list");
  state.open = "archive";
  side.replaceChildren(h("div", { className: "detail" }, back, h("p", { className: "quiet pad" }, "Searching")));
  let r;
  try { r = await api("search?q=" + encodeURIComponent(text)); if (r.can) wider(text); } catch (e) { state.open = null; toast(e.message); return showWorld(); }
  if (state.open !== "archive" || !side.isConnected) return;
  side.replaceChildren(h("div", { className: "detail" }, back, h("h1", {}, `“${text.trim()}”`), h("p", { className: "small quiet" }, r.total ? `${plural(r.total, "story", "stories")} since ${day(r.oldest)}${r.total > r.stories.length ? `, the latest ${r.stories.length}` : ""}` : `No story mentions this${r.oldest ? ` since ${day(r.oldest)}` : ""}.`),
    h("ul", { className: "stories" }, r.stories.map(x => h("li", { className: "g-" + x.group }, h("button", { className: "story", onclick: () => openStory(x.id) }, h("h3", {}, x.title), h("p", { className: "facts-line" }, [day(x.last), place(x.country), plural(x.outlets, "outlet")].filter(Boolean).join(", "))))))));
}

// The same question again, but by meaning. The model has to wake up first, so this comes a moment later.
async function wider(text) {
  let r;
  try { r = await api("search?meaning=1&q=" + encodeURIComponent(text)); } catch { return; }
  const box = $("#side .detail");
  if (state.open !== "archive" || !box || !r.meaning?.length) return;
  box.append(h("h2", { className: "group" }, "Same meaning, other words"), h("p", { className: "small quiet" }, "Found by the model for meaning, the closest first."), h("ul", { className: "stories" }, r.meaning.map(x => h("li", { className: "g-" + x.group }, h("button", { className: "story", onclick: () => openStory(x.id) }, h("h3", {}, x.title), h("p", { className: "facts-line" }, [day(x.last), place(x.country), plural(x.outlets, "outlet")].filter(Boolean).join(", ")))))));
}

async function openStory(id) {
  state.open = id;
  if (state.page !== "world") { location.hash = "#world"; return; }      // the page opens the story as soon as it is there
  const known = peek("story/" + id), short = data?.stories.find(x => x.id === id);
  if (known) drawStory(known); else if (short) drawStory(sketch(short)); else $("#side")?.replaceChildren(h("div", { className: "detail" }, back(), h("p", { className: "quiet pad" }, "One moment")));
  let st;
  try { st = await api("story/" + id); } catch (e) { if (state.open === id && !known) { state.open = null; if (state.page === "world" && data) showWorld(); } toast(e.message); return; }
  if (state.open === id && state.page === "world" && st !== known) drawStory(st, true);
}
const back = () => h("button", { className: "btn", onclick: () => { state.open = null; forcesFor = false; map?.view(state.region); showWorld(); } }, "Back to the list");
// What the list already knows about a story. The headlines and everything around it follow a moment later.
const sketch = s => ({ ...s, short: true, vehicles: [], listed: [], past: [], names: meta.names, same: data.stories.filter(x => x.about === s.about && x.id !== s.id), topic_now: data.big.find(t => t.ids?.includes(s.id)) });

function drawStory(st, more = false) {
  const side = $("#side"), id = st.id;
  if (!side) return;
  const named = Object.entries(st.stocks).filter(([, w]) => !w), themes = {};
  for (const [t, why] of Object.entries(st.stocks)) if (why) (themes[why] ??= []).push(t);
  const signal = data?.signals.find(x => x.story === id);
  forcesFor = !!st.around && (st.around.planes.length > 0 || st.around.fleet.length > 0);
  if (map && forcesFor && !st.vehicles.some(v => v.lat != null)) { drawMap(); const c = st.lat != null ? st : meta.countries[st.country]; if (c) map.near(c.lat, c.lon, 4.2); }
  if (map && st.vehicles.length) { drawMap(undefined, st.vehicles); if (st.vehicles.some(v => v.live || v.info.route?.length)) map.fit(st.vehicles); }
  side.replaceChildren(h("div", { className: "detail g-" + st.group },
    h("div", { className: "actions" }, back(), h("button", { className: "btn", onclick: () => { location.hash = "#web/story:" + id; } }, "Show connections")),
    h("h1", {}, st.title), st.summary ? h("p", { className: "summary" }, aiTag(), st.summary) : "",
    h("p", { className: "quiet" }, [meta.topics[st.topic], `${plural(st.outlets, "outlet")}, ${plural(st.articles, "article")}`, `First seen ${day(st.first)}, ${clock(st.first)}`].filter(Boolean).join(". ") + "."),
    st.foreign?.length ? h("p", { className: "small quiet" }, `Also reported in ${st.foreign.slice(0, 5).map(f => f.n > 1 ? `${f.language} (${f.n})` : f.language).join(", ")}${st.foreign.length > 5 ? " and more" : ""}. `, lab("derived"), " Matched by meaning.") : "",
    whereabouts(st),
    h("p", { className: "scores" }, impact(st.impact), certainty(st.certainty)), standing(st),
    meta.ai ? h("section", { className: "aibox", id: "ai-story" }, st.short ? [h("h2", {}, aiTag(), "Analysis"), st.take ? h("p", {}, st.take) : h("p", { className: "small quiet" }, "One moment")] : analysis(st)) : "",
    h("section", { className: "effect" }, h("h2", {}, "What it could mean"), h("p", {}, st.impact.means), h("p", { className: "origin" }, lab("estimated"), st.impact.by_llm ? [" ", aiTag(), " Worded by the language model."] : " By a rule of thumb. Price changes below are measured."),
      st.impact.because ? h("p", { className: "small quiet" }, `Because ${st.impact.because}. The headlines do not mention an effect yet.`) : st.impact.theme ? h("p", { className: "small quiet" }, `Typical for the theme ${st.impact.theme}${st.impact.way < 0 ? ", as the situation seems to ease" : st.impact.way ? "" : ", if the situation gets worse"}.`) : "",
      st.impact.expected.length ? [h("p", { className: "reacts" }, st.impact.expected.map(reaction)), h("p", { className: "small quiet" }, verdict(st.impact.verdict), st.impact.verdict ? " " : "", "Change since the last close before the story began. ✓ and ✗ compare with the whole market. Prices also move for other reasons.")] : "",
      st.impact.links.length ? h("ul", { className: "linked" }, st.impact.links.map(x => h("li", {}, symbol("sensor"), h("span", {}, link(x.url, x.title), h("span", { className: "small quiet" }, `. ${x.means} Certainty ${x.certainty}.`))))) : ""), h("section", { id: "near-places" }), beforeBox(st, context), chainBox(st),
    h("section", {}, h("h2", {}, `${st.certainty.word}, ${st.certainty.score} of 100`), h("ul", { className: "why" }, st.certainty.why.map(w => h("li", {}, w))), h("p", { className: "origin" }, lab("derived"), " A score for the evidence, by fixed rules. It is no probability, and prices or talk do not raise it.")),
    wantedBox(id), signal ? h("section", {}, h("p", { className: "note" }, h("b", {}, "People are talking about it. "), `Seen in ${signal.kinds.join(" and ")} at ${clock(signal.ts)}. `, h("a", { href: "#rising" }, "See the signal"))) : "",
    st.same?.length ? h("section", {}, h("h2", {}, "The same development"), h("ul", { className: "refs" }, st.same.slice(0, 8).map(sameItem)), st.same.length > 8 ? h("p", { className: "small quiet" }, `And ${st.same.length - 8} more.`) : "") : "",
    st.vehicles.length ? h("section", {}, h("h2", {}, "Ships and planes"), h("ul", { className: "vehicles" }, st.vehicles.map(vehicle))) : "",
    aroundBox(st),
    st.past?.length ? h("section", {}, h("h2", {}, "How it went on"), h("ol", { className: "steps" }, [{ ts: st.titled, title: st.raw_title, now: true }, ...[...st.past].reverse()].map(p => h("li", { className: p.now ? "now" : "" }, h("time", { className: "small quiet" }, `${day(p.ts)}, ${clock(p.ts)}`), p.url ? link(p.url, p.title) : h("b", {}, p.title)))), h("p", { className: "origin" }, lab("derived"), " The headline changes when a newer good one says something else.")) : "",
    st.short ? "" : h("section", {}, h("h2", {}, "Articles per hour"), hourChart(st)),
    Object.keys(st.stocks).length ? h("section", { className: "affected" }, h("h2", {}, "Stocks"), h("ul", {},
      named.map(([t]) => h("li", {}, h("a", { className: "chip", ...outside(quote(t)) }, t), h("span", {}, st.names[t], h("span", { className: "quiet small" }, ", named in the story"), st.why[t] ? h("p", { className: "small quiet" }, st.why[t]) : ""))),
      Object.entries(themes).map(([why, ts]) => h("li", {}, h("span", { className: "chip theme" }, "Theme"), h("span", {}, why, h("span", { className: "quiet small" }, ", possibly exposed: "), ts.map((t, i) => [i ? ", " : "", h("a", outside(quote(t)), st.names[t]), st.why[t] ? h("span", { className: "small quiet" }, ` (${st.why[t]})`) : ""]))))),
      h("p", { className: "origin" }, named.length ? [lab("reported"), " Named companies stand in the headlines. "] : "", Object.keys(themes).length ? [lab("estimated"), " Themes are a rule of thumb. "] : "", "This is no advice.")) : "",
    h("section", { className: "articles" }, h("h2", {}, "Headlines"), h("ul", {}, st.listed.map(a => h("li", {}, link(a.url, a.title), a.original ? h("p", { className: "small original", dir: "auto" }, a.original) : "", h("p", { className: "small quiet" }, `${a.outlet}${a.also ? ` and ${plural(a.also, "other outlet")}` : ""}, ${ago(a.ts)}${a.original ? ", translated" : ""}`)))),
      st.short ? h("p", { className: "quiet small" }, "One moment") : st.listed.length ? "" : h("p", { className: "quiet small" }, "Only the summary of this story was kept.")),
    meta.guest || st.short ? "" : h("details", { className: "wrong" }, h("summary", {}, st.fixed.length ? "You corrected this story" : "Something wrong here?"), checkForm(context, st, { done: () => { toast("Saved. It counts from now on."); reopen(id); } }),
      st.fixed.length ? h("button", { className: "link small", onclick: async () => { try { await api("check", { story: id, undo: true }); data = null; toast("Your correction is gone"); reopen(id); } catch (e) { toast(e.message); } } }, "Take my correction back") : "")));
  if (!st.short) nearStory(context, st, $("#near-places"));
  if (more) return;                                 // it was open already, so nothing jumps
  side.scrollTop = 0;
  if (innerWidth <= 1080) side.scrollIntoView({ block: "start" });
}

// The closer look by the language model: kept until the story goes on, written when somebody opens it.
const readers = new Map();
function analysis(st) {
  const a = st.ai_text, old = a && (a.base !== st.raw_title || st.articles >= 2 * a.articles), box = [h("h2", {}, aiTag(), "Analysis")];
  if (a) return [...box, a.state ? h("p", {}, a.state) : "", h("p", {}, a.meaning), a.reader ? h("p", { className: "forme" }, h("b", {}, "For your fields: "), a.reader) : "", a.open ? h("p", {}, h("b", {}, "Not clear yet: "), a.open) : "", a.next?.length ? [h("p", {}, h("b", {}, "What would show more:")), h("ul", { className: "why" }, a.next.map(x => h("li", {}, x)))] : "",
    h("p", { className: "origin" }, lab("estimated"), ` ${a.model}, ${ago(a.ts)}. It explains with general knowledge and can be wrong. `, old ? h("button", { className: "link small", onclick: () => think(st) }, "The story went on, read it again") : "")];
  if (meta.deep && !readers.has(st.id)) setTimeout(() => think(st));
  return [...box, st.take ? h("p", {}, st.take) : "", st.watch ? h("p", {}, h("b", {}, "Watch: "), st.watch) : "", readers.get(st.id) === "failed" || !meta.deep ? h("p", {}, h("button", { className: "btn", onclick: () => think(st) }, "Look closer at this story")) : h("p", { className: "small busy" }, "Taking a closer look")];
}
async function think(st) {
  if (readers.get(st.id) === "busy") return;
  readers.set(st.id, "busy");
  const box = () => state.open === st.id ? $("#ai-story") : null;
  try { st.ai_text = await job(`story/${st.id}/analysis`, {}); readers.delete(st.id); } catch (e) { readers.set(st.id, "failed"); box()?.append(h("p", { className: "small err" }, e.message)); return; }
  box()?.replaceChildren(...analysis(st).flat(3).filter(Boolean));
}

// What was measured around a story, and which forces are visible there.
function aroundBox(st) {
  const a = st.around;
  if (!a || !a.gauges.length && !a.fleet.length && !a.planes.length) return "";
  return h("section", {}, h("h2", {}, "Measured around it"), a.gauges.length ? h("ul", { className: "readings" }, a.gauges.slice(0, 5).map(g => gaugeItem(g, () => openThing(gaugeDetail(g, place(g.country))), true))) : "",
    a.fleet.map(f => h("p", { className: "small" }, symbol("navy"), " ", h("button", { className: "link", onclick: () => openThing(fleetDetail(f)) }, `US Navy, ${f.place}`), `: ${f.ships.slice(0, 4).map(x => x.name.replace(/^USS /, "")).join(", ")}${f.ships.length > 4 ? ` and ${f.ships.length - 4} more` : ""} (reported ${day(f.at)})`)),
    a.planes.length ? h("p", { className: "small" }, symbol("force"), ` ${plural(a.planes.length, "military plane")} within 900 km right now: `, a.planes.slice(0, 8).map((p, i) => [i ? ", " : "", h("button", { className: "link", onclick: () => openThing(forceDetail(p, place(p.from))) }, p.name), h("span", { className: "quiet" }, ` ${({ tanker: "refuelling", watch: "radar", spy: "reconnaissance", bomber: "bomber", lift: "transport", fighter: "fighter", warship: "warship" })[p.role] ?? ""}`)])) : "",
    h("p", { className: "origin" }, "Near in place and time. That does not prove a connection."));
}

// What people search for in connection with this story.
function wantedBox(id) {
  const x = data?.stories.find(y => y.id === id)?.wanted;
  return !x ? "" : h("section", {}, h("h2", {}, "People look for this"), h("p", {}, x.terms.map((t, i) => [i ? ", " : "", h("b", { dir: "auto" }, t)])), h("p", { className: "small quiet" }, amounts(x, place) + "."), h("p", { className: "origin" }, lab("measured"), " Shows how much it occupies people, not whether it is true. It does not change the certainty."));
}

const reopen = async id => { state.open = null; try { data = await api(ask()); } catch (e) { return toast(e.message); } if (state.page === "world") { showWorld(); openStory(id); } };

// Where it happens, and how we know.
const FROM = { headline: "named in the headlines", text: "named in the text below the headlines", outlet: "only guessed from the home of the outlet", hint: "only guessed from an institution in the headline", coordinates: "coordinates from the official alert", model: "read by the language model", you: "corrected by you" };
function whereabouts(st) {
  const p = st.place, others = st.countries.slice(1).map(place).filter(Boolean);
  if (!st.country) return h("p", { className: "where" }, h("b", {}, "No place found"), h("span", { className: "origin" }, lab("derived"), " The headlines name no country."));
  const kind = p.from === "coordinates" ? "measured" : p.from === "you" ? "reported" : p.from === "model" || p.from === "outlet" || p.from === "hint" ? "estimated" : "derived";
  return h("p", { className: "where" }, h("b", {}, place(st.country)), others.length ? h("span", { className: "quiet" }, `, also ${others.join(", ")}`) : "",
    h("span", { className: "origin" }, lab(kind), ` ${FROM[p.from] ?? "from the headlines"}`, p.of > 1 && !["you", "coordinates"].includes(p.from) ? `, ${p.agree} of ${p.of} agree` : "", p.exact ? "" : ". The exact place is not known"));
}

const compass = d => ["north", "northeast", "east", "southeast", "south", "southwest", "west", "northwest"][Math.round(d / 45) % 8];
function vehicle(v) {
  const i = v.info, code = v.id.split("|")[1], route = i.route ?? [], plane = v.kind === "plane";
  const stop = a => h("span", { title: a.name }, a.code, a.name ? h("span", { className: "quiet" }, ` ${a.name}`) : "");
  const e = i.emergency, land = i.landed;
  const now = !v.live ? "" : plane ? [i.height === "ground" ? "On the ground" : `In the air${i.height ? ` at ${Math.round(i.height * .3048 / 100) / 10} km` : ""}`, i.height !== "ground" && i.speed ? `${Math.round(i.speed * 1.852)} km/h` : "", i.heading != null && i.height !== "ground" ? `heading ${compass(i.heading)}` : ""]
    : [i.speed > .5 ? `Moving at ${i.speed} knots` : "Not moving", i.speed > .5 && i.heading != null ? `heading ${compass(i.heading)}` : ""];
  const links = plane ? [["Flightradar24", `https://www.flightradar24.com/data/flights/${v.name.toLowerCase()}`], ["FlightAware", `https://www.flightaware.com/live/flight/${code}`]]
    : [["VesselFinder", `https://www.vesselfinder.com/vessels?name=${encodeURIComponent(code)}`], ["MarineTraffic", `https://www.marinetraffic.com/en/ais/index/search/all?keyword=${encodeURIComponent(code)}`]];
  return h("li", {}, symbol(v.kind, v.live), h("div", {}, h("b", {}, v.name), i.type || i.registration ? h("span", { className: "quiet" }, ` ${[i.type, i.registration].filter(Boolean).join(", ")}`) : "",
    e ? h("p", {}, h("b", { className: "err" }, `Sent the code ${e.code} at ${clock(e.since)}`), land ? `, ${{ diverted: "landed instead in", returned: "returned to", planned: "landed as planned in" }[land.how] ?? "landed in"} ${land.name} (${land.code}) at ${clock(land.ts)}.` : v.live ? ", still in the air." : ", last seen on the map.") : "", v.guess ? h("p", { className: "small quiet" }, "The headlines give no flight number. Airline, place and time fit this flight.") : "",
    route.length > 1 ? h("p", {}, route.map((a, n) => [n ? " to " : "", stop(a)])) : "", i.destination ? h("p", {}, `Destination given by the crew: ${i.destination}`) : "",
    h("p", { className: "small" + (v.live ? "" : " quiet") }, v.live ? `${now.filter(Boolean).join(", ")}, ${clock(v.ts)}.` : e ? "The map shows the path since the code was sent." : v.near ? `The headlines place it in the ${v.near[0]}. No free service shows where exactly.` : plane ? (v.looked ? "Not in the air right now." : "Not looked up yet.") : v.looked ? "Not in the Baltic Sea, and no free service covers the rest of the world, so it is not on the map." : "Not looked up yet."),
    v.live ? origin(v.kind, v.ts) : "",
    plane && v.live && !e ? h("p", { className: "small quiet" }, "Airlines reuse flight numbers daily, so this may be a later flight than the one in the story.") : "",
    h("p", { className: "small quiet" }, "Look it up: ", links.map(([n, url], k) => [k ? ", " : "", h("a", outside(url), n)]))));
}

function hourChart(st) {
  const now = Math.floor(Date.now() / 36e5), first = Math.max(Math.min(...Object.keys(st.hours).map(Number), now - 11), now - 71), n = now - first + 1;
  const most = Math.max(...Object.values(st.hours), 1), w = 360, base = 48, step = w / n;
  const svg = s("svg", { class: "hours", viewBox: `0 0 ${w} 64`, role: "img", "aria-label": `Articles per hour, at most ${most}` });
  svg.append(s("line", { x1: 0, x2: w, y1: base + .5, y2: base + .5 }));
  for (let i = 0; i < n; i++) {
    const c = st.hours[first + i] ?? 0, H = c ? Math.max(3, c / most * (base - 4)) : 0, gap = Math.min(2, step * .25);
    if (c) svg.append(s("rect", { x: i * step + gap / 2, y: base - H, width: Math.max(1, step - gap), height: H, rx: Math.min(2, step / 4) }));
    const hit = s("rect", { class: "hit", x: i * step, y: 0, width: step, height: base });
    hit.addEventListener("pointermove", e => tip(e, [plural(c, "article"), `${day((first + i) * 3600)}, ${clock((first + i) * 3600)}`]));
    hit.addEventListener("pointerleave", () => tip());
    svg.append(hit);
  }
  svg.append(s("text", { x: 0, y: 62 }, `${day(first * 3600)}, ${clock(first * 3600)}`), s("text", { x: w, y: 62, "text-anchor": "end" }, "now"));
  return svg;
}

const chain = c => h("article", { className: "chain" }, h("div", {}, h("h3", {}, c.theme), h("p", { className: "scores" }, impact(c), certainty(c.certainty))),
  h("div", {}, h("p", {}, c.means), h("p", { className: "small" }, h("button", { className: "link story-link", onclick: () => openStory(c.top.id) }, c.top.title), c.stories > 1 ? h("span", { className: "quiet" }, ` and ${plural(c.stories - 1, "more story", "more stories")}`) : "")),
  h("div", {}, c.expected.length ? h("p", { className: "reacts" }, c.expected.map(reaction)) : "", c.passages.map(p => h("p", { className: "small " + (p.severity > 1 ? "err" : "quiet") }, `${p.title}, usual ${Math.round(p.normal)} (${day(p.ts)})`)), h("p", { className: "small quiet" }, verdict(c.verdict) || (c.expected.length ? "" : "No price shows this effect directly."))));

// The blocks below the map. A view decides which come first, and you can hide the ones you do not need.
const TITLES = { signs: "Several signs, one place", odd: "Far from usual", cyber: "Cyber incidents and outages", talk: "What people look for", effects: "Cause and effect", links: "Unexpected links", world: "Around the world", stocks: "Stocks in the news", places: "Your places" };
let hiddenLinks = null, hiddenFor = "";
function drawBelow() {
  const blocks = meta.plants ? ["places", ...data.blocks] : data.blocks, off = new Set(keep.get("hidden", [])), all = [...blocks, ...Object.keys(TITLES).filter(b => !blocks.includes(b) && b !== "places")];
  const shown = blocks.filter(b => !off.has(b)), head = (id, note) => h("div", { className: "head" }, h("h2", {}, TITLES[id]), note);
  const make = {
    places: () => { const box = h("section", { className: "wide" }, h("h2", {}, TITLES.places)); requestAnimationFrame(() => placesNow(context, box).then(d => { if (d && d !== spots) { spots = d; if (state.page === "world" && map && data && !state.open) drawMap(); } })); return box; },
    signs: () => h("section", { className: "wide" }, head("signs", h("span", { className: "origin" }, lab("derived"), " independent kinds of signs from the same place")), data.converging.length ? h("ul", { className: "signs" }, data.converging.slice(0, 6).map(x => signCard(context, x))) : h("p", { className: "quiet" }, "No place where different kinds of signs meet right now. That is the normal state.")),
    odd: () => h("section", { className: "wide" }, head("odd", h("a", { className: "small quiet", href: "#vitals" }, "All vital signs")), data.odd.length ? h("ul", { className: "readings three" }, data.odd.slice(0, 9).map(g => gaugeItem(g, () => { openThing(gaugeDetail(g, place(g.country))); $("#side").scrollIntoView({ block: "nearest" }); }, true))) : h("p", { className: "quiet" }, "Everything that has a usual value is near it.")),
    cyber: () => h("section", { className: "wide" }, head("cyber", ""), cyberBoard(context, data.cyber)),
    talk: () => { const list = data.interest.filter(x => !x.quiet), rest = data.interest.length - list.length; return h("section", { className: "wide" }, head("talk", h("a", { className: "small quiet", href: "#rising" }, "All signals")), list.length ? h("ul", { className: "looks" }, list.slice(0, 9).map(x => lookItem(context, x))) : h("p", { className: "quiet" }, rest ? "Right now mostly sport and entertainment." : "The first lists come a few minutes after the start.")); },
    effects: () => h("section", { className: "wide" }, head("effects", h("span", { className: "origin" }, lab("estimated"), " what the news usually does, ", lab("measured"), " what really moves")), data.chains.length ? data.chains.slice(0, 5).map(chain) : h("p", { className: "quiet" }, "No story touches supply, prices or trade at the moment.")),
    links: () => h("section", { className: "wide" }, head("links", h("a", { className: "small quiet", href: "#web" }, "Open the web")), h("div", { id: "links" }, linkList())),
    world: () => h("section", {}, head("world", h("span", { className: "quiet small" }, `${plural(data.total, "story", "stories")} from ${plural(data.articles, "article")}`)), h("table", { className: "around" }, h("tbody", {}, Object.entries(meta.regions).map(([id, name]) => {
      const st = data.stories.find(x => x.group !== "other" && meta.countries[x.country]?.r === id);
      return h("tr", {}, h("td", {}, name), h("td", {}, st ? h("button", { className: "link story-link", onclick: () => openStory(st.id) }, st.title) : h("span", { className: "quiet" }, "Nothing notable")));
    })))),
    stocks: () => { const named = data.stocks.filter(x => x.named && x.stories.length).slice(0, 8); return h("section", {}, head("stocks", h("a", { className: "small quiet", href: "#stocks" }, "All stocks")), named.length ? h("table", { className: "around" }, h("tbody", {}, named.map(x => h("tr", {}, h("td", {}, h("b", {}, x.name), h("p", { className: "small" }, x.quote ? move(x.quote.d1) : "")), h("td", {}, h("button", { className: "link story-link", onclick: () => openStory(x.stories[0].id) }, x.stories[0].title)))))) : h("p", { className: "quiet" }, "No company is named at the moment.")); } };
  // One faulty block must not take the others with it.
  const safe = b => { try { return make[b](); } catch (e) { console.error(b, e); return h("section", { className: "wide" }, head(b, ""), h("p", { className: "quiet" }, "This part could not be shown. The rest of the page is fine.")); } };
  $("#below").replaceChildren(...shown.map(safe), h("section", { className: "wide choose" }, h("details", { className: "menu up" }, h("summary", {}, "Choose what is shown here"), h("div", { className: "sheet" }, all.map(b => h("label", { className: "row" }, h("input", { type: "checkbox", checked: shown.includes(b), onchange: e => { off[e.target.checked ? "delete" : "add"](b); if (e.target.checked && !data.blocks.includes(b)) data.blocks.push(b); keep.set("hidden", [...off]); drawBelow(); } }), TITLES[b])), h("p", { className: "small quiet" }, "The order comes from the view."))) ));
  const key = `${state.hours}|${state.view}|${Math.floor(data.now / 300)}`;
  if (shown.includes("links") && hiddenFor !== key) { hiddenFor = key; api(`web/hidden?hours=${Math.max(24, state.hours)}&view=${encodeURIComponent(state.view)}`).then(r => { hiddenLinks = r.links; $("#links")?.replaceChildren(linkList()); }).catch(() => { hiddenLinks = []; $("#links")?.replaceChildren(linkList()); }); }
}
const linkList = () => !hiddenLinks ? h("p", { className: "quiet" }, "Looking for links") : hiddenLinks.length ? h("ul", { className: "pairs two" }, hiddenLinks.slice(0, 4).map(x => linkCard(x, () => { location.hash = "#web/pair:" + x.way.map(w => w.id).join("|"); }))) : h("p", { className: "quiet" }, "No unexpected links in this time window. A longer one may show some.");

// --- settings --------------------------------------------------------------------------------------
let set, part = "feeds";
addEventListener("open-llm-settings", () => { part = "llm"; location.hash = "#settings"; });
addEventListener("open-settings", e => { part = e.detail; location.hash = "#settings"; });
const PARTS = { feeds: ["News feeds", () => partFeeds()], sources: ["Other sources", () => partSources()], translate: ["Translation", async () => { const [head, ...rest] = [await partTranslate(showSettings)].flat(3); return [head, rest[0], await meaningBox(showSettings, { job, toast }), h("h2", { className: "group" }, "Translation into English"), ...rest.slice(1)]; }], views: ["Views", () => partViews(set, meta, showSettings)], priorities: ["Priorities", () => partPriorities()], watchlist: ["Watchlist", () => partWatchlist()], follow: ["Stocks to follow", () => partFollow()], sensitivity: ["Sensitivity", () => partSensitivity()], llm: ["Language model", () => partLLM(showSettings)], alerts: ["Messages to your phone", () => partAlerts(set, showSettings)], connection: ["Connection", () => partConnection(set, showSettings, nice)], storage: ["Storage", () => partStorage(set, showSettings)], files: ["Settings files", () => partFiles()], guests: ["Guests", () => partGuests(showSettings)], licences: ["Sources and licences", () => licences(true, nice)], password: ["Password and access", async () => [partPassword(), await doorBox(showSettings, toast)]] };

const GROUPED = { feeds: "What comes in", views: "What matters", llm: "Helpers", connection: "This Pi" };

let settingsRun = 0;
async function showSettings() {
  const mine = ++settingsRun;
  let body;
  try { [set, state.health] = await Promise.all([api("settings"), api("health")]); body = await PARTS[part][1](); } catch (e) { console.error(e); return mine === settingsRun ? failed(e, "settings") : undefined; }
  if (state.page !== "settings" || mine !== settingsRun) return;
  $("#main").replaceChildren(h("div", { className: "page" }, h("div", { className: "settings" },
    h("div", { className: "subnav" }, Object.entries(PARTS).map(([id, [name]]) => [GROUPED[id] ? h("p", {}, GROUPED[id]) : "", h("button", { "aria-current": id === part ? "true" : null, onclick: () => { part = id; showSettings(); } }, name)])),
    h("div", { id: "part" }, body))));
}
async function save(change, done) {
  try { await api("settings", change); toast(done); await showSettings(); return true; } catch (e) { toast(e.message); return false; }
}
const feedUrl = f => typeof f === "string" ? f : f.url;
const NAMES = { own_regions: "Weather at your places (Open-Meteo)", heat_spots: "Heat at your places (NASA)", travel_advice: "Travel warnings (German Foreign Office)", eu_imports: "Clothes the EU buys abroad (Eurostat)", shop_demand: "Prices and sales in shops (Eurostat)", app_ranks: "Shopping apps (Apple)", news_us: "US", news_middle_east: "Middle East", news_latin_america: "Latin America", gdelt: "GDELT worldwide", gdelt_other_languages: "GDELT, other languages", cert_bund: "CERT-Bund", sec_filings: "SEC filings", warnungen: "German civil protection warnings", cisa: "CISA advisories (US)", news_local: "Local languages", gas_storage: "Gas storage (AGSI)", sea_passages: "Ship traffic in straits", air_emergencies: "Aircraft emergencies", fred: "Oil, gas and US prices (FRED)", home_energy: "Household electricity and gas", news_transport: "Shipping and aviation", news_cyber: "Hacking and IT security", news_security: "Defence", cloud_status: "Cloud services (status pages)", exploited: "Security holes in use (CISA)", ransomware: "Claims by ransomware gangs", ports: "Ports", airspace: "Airspace and GPS", military_flights: "Military flights", fleet: "US Navy (USNI News)", airports_us: "US airports", weather: "Weather", reservoirs: "Reservoirs", rivers: "Rivers", rail: "Railways", motorways: "Motorways", ships: "Ships in the Baltic Sea", flights: "Flights in the news", google_trends: "Google searches", bluesky_trends: "Bluesky trends", mastodon_links: "News shared on Mastodon", listings: "New companies on the stock market", news_more_countries: "More countries, in English", port_countries: "Ports by country", rivers_world: "Large rivers worldwide", trains: "Punctuality of trains", agenda: "Economic calendar and rocket launches", ownership: "Who owns whom (Wikidata)", filings: "New large stakes (SEC)", wiki_views: "Wikipedia readers" };
const nice = name => NAMES[name] ?? name.replace(/^news_/, "").replace(/_/g, " ").replace(/^./, c => c.toUpperCase());
const LABELS = { url: "Address", interval: "Check every (seconds)", list: "Path to the list", min_level: "Lowest level (green, orange, red)", most: "At most this many at a time", pause: "Pause between two requests (seconds)", history_days: "Days to load at the start", countries: "Countries (two letters)", skip: "Services to leave out", servers: "Mastodon servers", least: "Smallest value that counts", base: "Address for tests, leave empty" };

const STATES = { failing: ["Failing", "err"], never: ["Never worked", "err"], silent: ["Silent", "warn"], paused: ["Paused", "warn"], starting: ["Starting", "quiet"], working: ["Working", "ok"], off: ["Off", "quiet"] };
function partFeeds() {
  const groups = Object.entries(set.sources).filter(([, x]) => x.type === "rss"), known = Object.fromEntries(state.health.parts.map(p => [p.source + "|" + p.part, p]));
  const bad = state.health.parts.filter(p => p.type === "rss" && ["failing", "never"].includes(p.state)).length;
  const group = h("select", { id: "f-group" }, groups.map(([n]) => h("option", { value: n }, nice(n)))), name = h("input", { type: "text", id: "f-name", required: true, maxLength: 60 }), url = h("input", { type: "url", id: "f-url", required: true, placeholder: "https://" });
  const country = h("select", { id: "f-country" }, h("option", { value: "" }, "Worldwide"), Object.entries(meta.countries).sort((a, b) => a[1].n.localeCompare(b[1].n)).map(([cc, c]) => h("option", { value: cc }, c.n)));
  const lang = h("select", { id: "f-lang" }, h("option", { value: "" }, "English or found out by itself"), Object.entries(set.languages).map(([c, n]) => h("option", { value: c }, n)));
  return [title("News feeds", "Every outlet that offers RSS or Atom works here. New feeds start within seconds."),
    bad ? h("p", { className: "note" }, `${plural(bad, "feed")} ${bad === 1 ? "does" : "do"} not work. `, h("a", { href: "#system" }, "See why and fix it")) : "",
    h("section", { className: "group" }, h("div", { className: "head" }, h("h2", {}, "Add a feed")), finder((address, site) => { url.value = address; name.value ||= site.replace(/^https?:\/\//, "").replace(/^www\./, "").split(/[./]/)[0].replace(/^./, c => c.toUpperCase()); name.focus(); name.scrollIntoView({ block: "center" }); toast("Address filled in below. Check the name and add it."); }),
      h("form", { className: "form gap", onsubmit: e => { e.preventDefault(); save({ op: "put_feed", source: group.value, name: name.value.trim(), url: url.value.trim(), country: country.value, lang: lang.value }, `Added ${name.value.trim()}`); } },
      h("div", { className: "two" }, h("label", {}, "Name", name), h("label", {}, "Group", group)), h("label", {}, "Address of the feed", url),
      h("div", { className: "two" }, h("label", {}, "Country", h("span", {}, "Used when a headline names no place"), country), h("label", {}, "Language", h("span", {}, "Others than English and German need translation"), lang)),
      h("div", { className: "actions" }, h("button", { className: "btn main" }, "Add feed")))),
    groups.map(([src, x]) => { const on = x.enabled !== false;
      return h("section", { className: "group" }, h("div", { className: "head" }, h("h2", {}, nice(src)), toggle(src, on)),
        h("table", { className: "feeds tight" }, h("tbody", {}, Object.entries(x.feeds ?? {}).map(([n, f]) => { const p = known[src + "|" + n], [label, tone] = STATES[p?.state ?? "starting"];
          return h("tr", {}, h("td", {}, h("b", {}, n), f.lang ? h("span", { className: "small quiet" }, ` ${set.languages[f.lang] ?? f.lang}`) : "", h("p", { className: "small quiet raw" }, feedUrl(f)), p?.why && p.state !== "working" ? h("p", { className: "small" }, p.why) : ""), h("td", { className: "small nowrap " + tone }, label, p?.items ? h("p", { className: "quiet" }, `${p.items} in 24 h`) : ""),
            h("td", { className: "num" }, h("button", { className: "link small", onclick: () => confirm(`Remove ${n}?`) && save({ op: "drop_feeds", source: src, names: [n] }, `Removed ${n}`) }, "Remove"))); })))); })];
}
const toggle = (src, on) => h("input", { type: "checkbox", className: "switch", checked: on, ariaLabel: `Use ${nice(src)}`, onchange: e => save({ op: "switch", source: src, enabled: e.target.checked }, `${nice(src)} is ${e.target.checked ? "on" : "off"}`) });

function partSources() {
  const rows = Object.entries(set.sources).filter(([, x]) => x.type !== "rss"), isData = x => set.types[x.type]?.kind === "data";
  return [title("Other sources", "Live streams, official warnings and data services. Changes apply at once."),
    rows.map(([src, x]) => { const on = x.enabled !== false, p = state.health.parts.find(y => y.source === src), [label, tone] = STATES[p?.state ?? "starting"], secret = x.type === "gas_storage" ? set.keys.agsi : null;
      const box = h("div", {}), key = h("input", { type: "password", autocomplete: "off", ariaLabel: "Key" });
      return h("section", { className: "group" }, h("div", { className: "row" }, h("div", { className: "grow" }, h("h2", {}, nice(src)), h("p", { className: "small quiet" }, set.types[x.type]?.about ?? x.type), h("p", { className: "small" }, h("span", { className: tone }, label), p?.why ? `. ${p.why}` : p?.last_ok ? `, last answer ${ago(p.last_ok)}` : ""),
          secret ? h("form", { className: "row gap", onsubmit: async e => { e.preventDefault(); try { await api("key", { name: "agsi", key: key.value.trim() }); toast(key.value.trim() ? "Key saved" : "Key removed"); showSettings(); } catch (z) { toast(z.message); } } }, key, h("button", { className: "btn" }, secret.saved ? "Replace key" : "Save key"), h("a", { className: "small", ...outside(secret.url) }, "Get a free key")) : ""),
        h("button", { className: "link small", onclick: () => box.childElementCount ? box.replaceChildren() : box.replaceChildren(sourceForm(src, x)) }, "Edit"), toggle(src, on)), box); }),
    h("section", { className: "group", id: "add-source" }, h("div", { className: "head" }, h("h2", {}, "Add a source")), h("p", { className: "small quiet" }, "json_api reads any web service that returns a list. The README shows an example."),
      h("div", { className: "actions" }, Object.keys(set.types).filter(t => t !== "rss").map(t => h("button", { className: "btn", onclick: () => $("#add-source").append(sourceForm("", { type: t }, true)) }, t))))];
}

function sourceForm(src, x, fresh) {
  const type = set.types[x.type], fields = {}, result = h("p", { className: "small", ariaLive: "polite" });
  const field = (key, label, value, sample, hint) => {
    let el, read;
    if (typeof sample === "boolean") { el = h("select", {}, h("option", { value: "yes" }, "Yes"), h("option", { value: "no" }, "No")); el.value = value ? "yes" : "no"; read = () => el.value === "yes"; }
    else if (typeof sample === "number") { el = h("input", { type: "number", step: "any", value }); read = () => Number(el.value); }
    else if (Array.isArray(sample)) { el = h("input", { type: "text", value: (value ?? []).join(", ") }); read = () => el.value.split(",").map(v => v.trim()).filter(Boolean); hint ??= "Separated by commas"; }
    else if (typeof sample === "object") { el = h("textarea", { rows: 4, value: JSON.stringify(value ?? {}, null, 2) }); read = () => { try { return JSON.parse(el.value || "{}"); } catch { throw new Error(`${label}: this is not valid JSON`); } }; hint ??= "As JSON"; }
    else { el = h("input", { type: "text", value: value ?? "" }); read = () => el.value.trim(); }
    fields[key] = { read, was: JSON.stringify(value), given: key in x };
    return h("label", {}, label, hint ? h("span", {}, hint) : "", el);
  };
  const name = h("input", { type: "text", value: src, required: true });
  const kind = h("select", {}, set.kinds.filter(k => k !== "data").map(k => h("option", { value: k }, k))); kind.value = x.kind ?? type.kind;
  const inputs = Object.entries(type.options).map(([k, d]) => field(k, LABELS[k] ?? k.replace(/_/g, " ").replace(/^./, c => c.toUpperCase()), x[k] ?? d, d));
  const keepHours = field("retention_hours", "Keep raw items for (hours)", x.retention_hours ?? (kind.value === "social" ? 6 : 72), 1);
  const gather = () => {
    const out = { type: x.type };
    if (type.kind !== "data" && (fresh || x.kind)) out.kind = kind.value;
    for (const k of ["enabled", "on_map"]) if (k in x) out[k] = x[k];
    for (const [k, f] of Object.entries(fields)) { const v = f.read(); if (f.given || JSON.stringify(v) !== f.was) out[k] = v; }
    return out;
  };
  const run = async (e, act) => { e.preventDefault(); try { await act(gather()); } catch (y) { result.className = "small err"; result.textContent = y.message; } };
  return h("form", { className: "form group", onsubmit: e => run(e, async o => { await api("settings", { op: "put_source", source: fresh ? name.value : src, options: o, new: !!fresh }); toast("Saved"); showSettings(); }) },
    fresh ? h("label", {}, `Name of the new ${x.type} source`, name) : "", type.kind === "data" ? "" : h("label", {}, "Kind", h("span", {}, "records and trends are signals by themselves, news fills the map, social and attention are watched for bursts"), kind), inputs, type.kind === "data" ? "" : keepHours, result,
    h("div", { className: "actions" }, h("button", { className: "btn main" }, fresh ? "Add source" : "Save changes"), h("button", { type: "button", className: "btn", onclick: e => run(e, async o => { result.className = "small quiet"; result.textContent = "Testing, up to 20 seconds"; const r = await api("test", { options: o }); result.className = "small " + (r.ok ? "ok" : "err"); result.textContent = (r.ok ? "Works: " : "Does not work: ") + r.message; }) }, "Test it first"),
      fresh ? "" : h("button", { type: "button", className: "link small", onclick: () => confirm(`Delete the source ${nice(src)}? Its stored items stay until they expire.`) && save({ op: "drop_source", source: src }, `Deleted ${nice(src)}`) }, "Delete source")));
}

function sliders(op, names, values) {
  const now = { ...values };
  return h("section", { className: "group" }, Object.entries(names).filter(([k]) => k in values).map(([k, name]) => { const out = h("output", { className: "num" }, values[k].toFixed(1)); return h("label", { className: "slide" }, name, h("input", { type: "range", min: 0, max: 2, step: .1, value: values[k], oninput: e => { now[k] = +e.target.value; out.textContent = now[k].toFixed(1); } }), out); }),
    h("div", { className: "actions" }, h("button", { className: "btn main", onclick: () => save({ op, values: now }, "Priorities saved") }, "Save")));
}
const partPriorities = () => [title("Priorities", "How much a region or topic counts when stories are ranked. 1 is normal, 0 never reaches the top. Everything stays on the map."), h("h2", {}, "Regions"), sliders("regions", meta.regions, set.regions), h("h2", {}, "Topics"), sliders("topics", meta.topics, set.topics)];

function wordList(op, values, label, hint, done) {
  const box = h("textarea", { className: "words", rows: 8, value: values.join("\n") });
  return h("form", { className: "form", onsubmit: e => { e.preventDefault(); save({ op, values: box.value.split(/[\n,;]/) }, done); } }, h("label", {}, label, h("span", {}, hint), box), h("div", { className: "actions" }, h("button", { className: "btn main" }, "Save")));
}
const partWatchlist = () => [title("Watchlist", "Companies, places or words that matter to you. An official record that contains one of them, such as a security advisory, a warning or an earthquake, becomes an early signal at once."), wordList("watchlist", set.watchlist, "Words to watch", "One per line", "Watchlist saved")];

function partFollow() {
  const names = h("datalist", { id: "tickers" }, Object.entries(set.companies).sort((a, b) => a[1].localeCompare(b[1])).map(([t, n]) => h("option", { value: t }, n)));
  const input = h("input", { type: "text", list: "tickers", placeholder: "Company or ticker", ariaLabel: "Company or ticker" }); input.setAttribute("list", "tickers");
  const add = e => { e.preventDefault(); const v = input.value.trim(), t = set.companies[v.toUpperCase()] ? v.toUpperCase() : Object.keys(set.companies).find(k => set.companies[k].toLowerCase() === v.toLowerCase());
    if (!t) return toast(`“${v}” is not in the list. You can add it under Settings files, in stocks: extra.`);
    save({ op: "stocks", values: [...set.follow, t] }, `Following ${set.companies[t]}`); };
  return [title("Stocks to follow", "These stay on top of the stock page, even when nothing is reported about them."),
    h("form", { className: "row", onsubmit: add }, h("div", { className: "grow" }, input, names), h("button", { className: "btn main" }, "Follow")),
    set.follow.length ? h("table", {}, h("tbody", {}, set.follow.map(t => h("tr", {}, h("td", {}, h("span", { className: "chip" }, t)), h("td", {}, set.companies[t] ?? "Not in the company list, so it cannot be found in headlines"), h("td", { className: "num" }, h("button", { className: "link small", onclick: () => save({ op: "stocks", values: set.follow.filter(x => x !== t) }, `No longer following ${t}`) }, "Remove")))))) : h("p", { className: "quiet group" }, "You are not following any stock yet.")];
}

function partSensitivity() {
  const d = set.detector, inputs = {};
  const field = (key, label, hint, value) => h("label", {}, label, h("span", {}, hint), inputs[key] = h("input", { type: "number", min: 0, step: "any", value, required: true }));
  return [title("Sensitivity", "Controls the early signals. Lower numbers mean more signals and more noise."), h("form", { className: "form", onsubmit: e => { e.preventDefault(); save({ op: "sensitivity", values: Object.fromEntries(Object.entries(inputs).map(([k, i]) => [k, +i.value])) }, "Sensitivity saved"); } },
    h("div", { className: "two" }, field("social.min_people", "Bluesky: people", "Different people within 5 minutes", d.social.min_people), field("social.min_score", "Bluesky: score", "How far above normal", d.social.min_score),
      field("attention.min_people", "Wikipedia: editors", "Different editors within an hour", d.attention.min_people), field("attention.min_score", "Wikipedia: score", "How far above normal", d.attention.min_score)),
    field("covered_outlets", "Already reported", "Outlets needed before a topic counts as known", d.covered_outlets), field("confirm_minutes", "Second source", "Minutes within which a second kind must agree", d.confirm_minutes), h("div", { className: "actions" }, h("button", { className: "btn main" }, "Save")))];
}

function partFiles() {
  const editor = (op, name, text, about) => { const box = h("textarea", { rows: 22, value: text, spellcheck: false, ariaLabel: name }); return h("section", { className: "group form" }, h("h2", {}, name), h("p", { className: "small quiet" }, about), box, h("div", { className: "actions" }, h("button", { className: "btn main", onclick: () => save({ op, text: box.value }, `${name} saved`) }, "Check and save"))); };
  return [title("Settings files", "Everything else can be changed here. A file with a mistake is not saved, and the message says where the mistake is."),
    editor("config_file", "config.yaml", set.config, "All settings. The previous version is kept on the Pi as config.yaml.bak."), editor("themes_file", "themes.yaml", set.themes, "Which stocks a theme could touch, and which words belong to it.")];
}

function partPassword() {
  const old = h("input", { type: "password", autocomplete: "current-password", required: true }), next = h("input", { type: "password", autocomplete: "new-password", minLength: 8, required: true });
  return [title("Password and access", "Changing the password signs out every other browser."), h("form", { className: "form", onsubmit: async e => { e.preventDefault(); try { await api("password", { old: old.value, new: next.value }); toast("Password changed"); old.value = next.value = ""; } catch (x) { toast(x.message); } } }, h("label", {}, "Current password", old), h("label", {}, "New password", h("span", {}, "At least 8 characters"), next), h("div", { className: "actions" }, h("button", { className: "btn main" }, "Change password"), h("button", { type: "button", className: "btn", onclick: async () => { await api("logout", {}); signIn(); } }, "Sign out")))];
}

// What goes wrong on the page itself is written to the log of the Pi, so that it is in the report.
let oops = 0;
const tell = text => { if (++oops <= 5) fetch("/api/oops", { method: "POST", headers: { "Content-Type": "application/json", "X-Aheadline": "1" }, body: JSON.stringify({ text: `${location.hash || "#world"}: ${text}` }) }).catch(() => {}); };
addEventListener("error", e => { if (e.message) tell(`${e.message} (${(e.filename ?? "").split("/").pop()}:${e.lineno})`); });
addEventListener("unhandledrejection", e => e.reason?.told || e.reason?.signedOut || tell(`${e.reason?.message ?? e.reason} ${String(e.reason?.stack ?? "").split("\n").slice(0, 3).join(" ").replaceAll(location.origin, "")}`));
const shout = console.error;
console.error = (...a) => { shout(...a); const e = a.find(x => x instanceof Error); if (e && !e.signedOut && !e.told) tell(`${e.message} ${String(e.stack ?? "").split("\n").slice(0, 3).join(" ").replaceAll(location.origin, "")}`); };

// Right after an update or a power cut the Pi may not answer yet. The page then keeps trying.
const begin = () => start().catch(e => { if (e.signedOut) return; console.error(e); $("#main").replaceChildren(h("div", { className: "pad" }, h("p", { className: "err" }, e.message), h("p", { className: "quiet" }, "Trying again every few seconds."))); setTimeout(begin, 4000); });
begin();
