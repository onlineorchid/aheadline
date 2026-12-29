// Readings, words that people suddenly discuss, and whether the signals were right: parts of the Rising page.
import { $, h, plural, day, clock, ago, link, api, impact, certainty, origin, lab, book } from "./kit.js";

const STATES = { alert: ["Ahead of the news", "alert"], covered: ["Already reported", "covered"], watch: ["Watching", "watch"] };
const SEVERITY = ["Normal", "Unusual", "Serious", "Severe"];
const KINDS = { cloud_status: "Cloud services", internet_outages: "Internet", cables: "Undersea cables", sea_passages: "Ship traffic", air_emergencies: "Aviation", space_weather: "Space weather", markets: "Markets", airspace: "Airspace and GPS", military_flights: "Military flights", ports: "Ports", attention: "News volume" };
const CALM = { cloud_status: "No provider reports a problem", internet_outages: "No country is offline", cables: "No damage reported", sea_passages: "As usual", air_emergencies: "No emergency code", space_weather: "Quiet", markets: "Normal moves", airspace: "As usual, or still learning what is usual", military_flights: "As usual, or still learning what is usual", ports: "As usual", attention: "As usual" };
const usual = x => x.normal == null ? "" : x.source === "markets" ? `A normal day moves it by ${x.normal.toFixed(1)}%.` : x.gauge ? "" : `Usual: ${Math.round(x.normal)}${x.passage ? " ships a day" : " articles a day"}.`;
const open = new Set();

export function sensorDetail(ctx, x, tag = "h2") {
  return h("div", {}, h(tag, {}, x.title), h("p", { className: "scores" }, h("span", { className: "severity s" + x.severity }, SEVERITY[x.severity]), certainty({ score: x.certainty })), h("p", { className: "means" }, x.means),
    origin(x.source, x.ts, x.severity > 1 || x.second ? x.second ? `Second source: ${x.second}` : "No second source confirms this yet" : ""),
    h("p", { className: "small quiet" }, [usual(x), x.passage ? `Average of the 7 days up to ${day(x.ts)}.` : "", x.theme ? `Belongs to ${x.theme}.` : ""].filter(Boolean).join(" "), x.url ? [" ", link(x.url, "Source")] : ""),
    x.stories.length ? h("ul", { className: "refs" }, x.stories.map(s => h("li", {}, h("button", { className: "link story-link small", onclick: () => ctx.openStory(s.id) }, s.title)))) : x.severity ? h("p", { className: "small quiet" }, "No story about it yet.") : "");
}

// Damaged cables in the same form as a reading: one entry for each report, not for each cable that could be meant.
function cableRows(ctx, cables) {
  const by = new Map();
  for (const c of cables) { const k = c.how === "named" ? c.name : "near " + c.stories.map(s => s.id).join(); by.has(k) ? by.get(k).push(c) : by.set(k, [c]); }
  return [...by.values()].map(l => ({ source: "cables", title: l[0].how === "named" ? `Undersea cable ${l[0].name}: ${l[0].fixed ? "reported as repaired" : "damage reported"}` : `Undersea cable damaged${l[0].sea ? `, ${l[0].sea}` : ""}`, severity: l[0].fixed ? 1 : l[0].level, certainty: l[0].certainty, ts: null, stories: l[0].stories, cables: l.map(c => c.name),
    means: l[0].how === "named" ? "Headlines name this cable." : `The headlines name no cable. ${l.length === 1 ? "Meant could be" : "One of these could be meant:"} ${l.map(c => c.name).slice(0, 6).join(", ")}${l.length > 6 ? " …" : ""}.` }));
}

const short = x => x.source === "internet_outages" ? x.title.replace("Internet outage in ", "") : x.source === "attention" ? x.title.split(":")[0] : x.source === "sea_passages" ? x.title.split(":")[0] : x.title;

function kindRow(ctx, kind, list, calm) {
  const loud = list.filter(x => x.severity > 1), names = [...new Set((loud.length ? loud : list).map(short))];
  const line = !list.length ? h("span", { className: "quiet" }, calm ?? CALM[kind]) : [h("span", { className: loud.length ? "" : "quiet" }, names.slice(0, 3).join("; "), names.length > 3 ? `; ${names.length - 3} more` : ""), loud.length && list.length > loud.length ? h("span", { className: "quiet small" }, ` and ${plural(list.length - loud.length, "small one")}`) : ""];
  const top = Math.max(0, ...list.map(x => x.severity));
  const head = [h("span", { className: "kind" }, KINDS[kind] ?? ctx.nice(kind)), h("span", { className: "dots s" + top, title: SEVERITY[top] }, [1, 2, 3].map(n => h("i", { className: n <= top ? "on" : "" }))), h("span", { className: "sum" }, line)];
  if (!list.length) return h("div", { className: "kindrow calm" }, head);
  return h("details", { className: "kindrow", open: open.has(kind), ontoggle: e => open[e.target.open ? "add" : "delete"](kind) }, h("summary", {}, head),
    h("div", { className: "wrap" }, h("table", { className: "tight" }, h("tbody", {}, list.map(x => h("tr", {}, h("td", { className: "nowrap severity s" + x.severity }, SEVERITY[x.severity]), h("td", {}, h("b", {}, x.title), h("p", { className: "small quiet" }, [x.means, usual(x), x.second ? `Second source: ${x.second}.` : ""].filter(Boolean).join(" "), x.url ? [" ", link(x.url, "Source")] : ""),
      x.stories.slice(0, 2).map(s => h("p", {}, h("button", { className: "link story-link small", onclick: () => ctx.openStory(s.id) }, s.title)))), h("td", { className: "num small quiet nowrap" }, x.ts ? ago(x.ts) : "", h("p", {}, `certainty ${x.certainty}`))))))), kind === "cables" ? origin("cables") : origin(kind));
}

// One line for each kind of reading.
export function measured(ctx, data) {
  const rows = [...data.sensors.filter(x => x.severity), ...cableRows(ctx, data.cables)].sort((a, b) => b.severity - a.severity || b.certainty - a.certainty), by = {}, calm = data.sensors.filter(x => !x.severity && x.passage);
  for (const x of rows) (by[x.source] ??= []).push(x);
  return h("div", { className: "kinds" }, Object.keys(KINDS).map(k => kindRow(ctx, k, by[k] ?? [], k === "sea_passages" && calm.length ? `As usual: ${calm.map(x => x.title.split(":")[0]).slice(0, 8).join(", ")}${calm.length > 8 ? " and more" : ""}` : null)),
    Object.keys(by).filter(k => !KINDS[k]).map(k => kindRow(ctx, k, by[k])));
}

// Words that suddenly occupy many people, before or beside the news.
export function discussed(ctx, data) {
  const order = { alert: 0, covered: 1, watch: 2 }, talk = [...data.signals].sort((a, b) => order[a.status] - order[b.status] || b.impact.score - a.impact.score || b.ts - a.ts), watching = talk.filter(x => x.status === "watch"), strong = talk.filter(x => x.status !== "watch");
  return [h("p", { className: "small quiet" }, "Words that suddenly occupy unusually many people on Bluesky or Wikipedia. When a second kind of source agrees, the topic moves up from “Watching”."),
    data.learning ? h("p", { className: "note" }, `Still learning what is normal. These signals start in about ${plural(Math.ceil(data.learning), "hour")}. Everything else already works.`) : "",
    strong.length ? strong.map(x => topic(ctx, x)) : talk.length || data.learning ? "" : h("p", { className: "quiet" }, "No unusual activity in this time window."),
    watching.length ? h("details", { className: "gap", open: open.has("watch") || !strong.length && watching.length < 6, ontoggle: e => open[e.target.open ? "add" : "delete"]("watch") }, h("summary", {}, `Watching ${plural(watching.length, "topic")}`), watching.map(x => topic(ctx, x))) : ""];
}

const topic = (ctx, x) => h("article", { className: "topic" }, h("p", { className: "state small " + STATES[x.status][1] }, STATES[x.status][0], h("span", { className: "quiet" }, `, ${day(x.ts)} ${clock(x.ts)}`)), h("h3", {}, x.topic), h("p", { className: "scores" }, impact(x.impact), certainty(x.certainty)),
  h("p", { className: "small quiet" }, `Seen in ${x.kinds.join(" and ")}. `, x.outlets ? `${plural(x.outlets, "outlet")} ${x.outlets === 1 ? "reports" : "report"} it. ` : "No outlet has it yet. ", x.news_ts ? (x.news_ts > x.ts ? `You were ${Math.round((x.news_ts - x.ts) / 60)} min ahead. ` : `The first article came ${Math.round((x.ts - x.news_ts) / 60)} min earlier. `) : "", x.story ? h("button", { className: "link", onclick: () => ctx.openStory(x.story) }, "Open the story") : ""),
  x.evidence.length ? h("details", { className: "small" }, h("summary", {}, "What they write"), h("ul", {}, x.evidence.slice(0, 4).map(e => h("li", {}, link(e.url, e.text.slice(0, 200)))))) : "");

const CLAIMS = { signal: ["People talk about it", "became news with at least three outlets within two days"], story: ["Certainty of stories", "were well confirmed two days later"], effect: ["Cause and effect", "moved prices the expected way within five days"] };
export async function drawRecord() {
  let r;
  try { r = await api("record"); } catch { return; }
  $("#record")?.replaceChildren(h("h2", {}, "Were the signals right?"), h("p", { className: "small quiet" }, "Aheadline writes down what it claims and checks it later. This is the only honest way to know how much its scores are worth."),
    h("div", { className: "records" }, Object.entries(CLAIMS).map(([k, [name, text]]) => { const c = r[k], enough = c.checked >= 20, share = c.checked ? Math.round(100 * c.right / c.checked) : 0;
      return h("div", {}, h("h3", {}, name), c.checked ? [h("p", { className: "price" }, `${share}%`), h("p", { className: "small" }, `${c.right} of ${c.checked} ${text}.`, k === "effect" ? " Chance alone would give about 50%." : "", c.lead != null ? ` Usual lead: ${c.lead > 0 ? `${c.lead} min ahead` : `${-c.lead} min behind`}.` : ""), enough ? "" : h("p", { className: "small quiet" }, "Too few for a verdict. Wait for at least 20."),
        k === "effect" ? "" : h("table", { className: "tight small" }, h("tbody", {}, Object.entries(c.levels).filter(([, [n]]) => n).map(([level, [n, ok]]) => h("tr", {}, h("td", {}, `Certainty ${level}`), h("td", { className: "num" }, `${ok} of ${n}`)))))] : h("p", { className: "small quiet" }, c.open ? `${plural(c.open, "claim")} noted. The first checks come after ${k === "effect" ? "five" : "two"} days.` : "Nothing noted yet.")); })));
}
