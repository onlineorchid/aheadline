// The Energy page: what electricity, gas and fuel cost in each country.
import { WorldMap, s } from "./map.js";
import { $, h, plural, day, ago, tip, api, origin, lab, quick } from "./kit.js";

const remember = (k, v) => { try { localStorage.setItem(k, v); } catch { /* private window */ } };
const recall = (k, d) => { try { return localStorage.getItem(k) ?? d; } catch { return d; } };
let metric = recall("metric", "power_spot"), country = recall("energyCountry", "DE"), data, map, ctx, all = false;

const THEMES = ["Oil supply", "Gas and LNG", "Nuclear and uranium"];
const WORDS = /\b(oil|crude|gas|lng|opec\+?|petrol|gasoline|diesel|fuel|energy|electricity|power (?:grid|plant|cut|price|outage|supply)|blackout|pipeline|refiner\w+|nuclear (?:plant|power|reactor)|strom\w*|energie\w*|öl|erdgas|gaspreis\w*)\b/i;
const month = ts => new Date(ts * 1000).toLocaleDateString("en-GB", { month: "short", year: "numeric" });
const m = () => data.metrics[metric];
const fmt = (v, d = m().digits) => v.toLocaleString("en", { minimumFractionDigits: d, maximumFractionDigits: d }).replace(/^-(?=0(\.0+)?$)/, "");
const when = (cc, ts) => metric.endsWith("_home") ? (cc === "US" ? month(ts) : `${new Date(ts * 1000).getUTCMonth() < 6 ? "1st" : "2nd"} half ${new Date(ts * 1000).getUTCFullYear()}`) : day(ts);
function change(now, before, digits) {
  if (before == null) return "";
  if (metric === "power_spot" || metric === "gas_storage") { const d = Math.round(now - before); return d > 0 ? `+${d}` : d < 0 ? `−${-d}` : "0"; }
  return percent(now, before);
}
const percent = (now, before) => { const p = (now / before - 1) * 100; return Math.abs(p) < .05 ? "0%" : `${p > 0 ? "+" : "−"}${Math.abs(p).toFixed(Math.abs(p) < 10 ? 1 : 0)}%`; };

export async function showEnergy(context) {
  ctx = context;
  if (!data) $("#main").replaceChildren(h("p", { className: "quiet pad" }, "Loading"));
  try { data = await quick("energy"); } catch (e) { return ctx.failed(e, "energy"); }
  if (ctx.page !== "energy") return;
  if (!data.metrics[metric]) metric = "power_spot";
  const off = !Object.keys(data.sources).length, bad = Object.entries(data.sources).filter(([, x]) => x.state === "retrying");
  $("#main").replaceChildren(h("div", { className: "page wide" }, h("h1", {}, "Energy prices"),
    off ? h("p", { className: "note" }, "All price sources are switched off. You can switch them on under ", h("a", { href: "#settings" }, "Settings, Other sources"), ".") : "",
    bad.length ? h("p", { className: "note" }, `Not answering at the moment: ${bad.map(([n]) => n.replace(/_/g, " ")).join(", ")}. The last known prices stay. The reason is on the System page.`) : "",
    data.world.length ? h("dl", { className: "facts bench" }, data.world.map(benchmark)) : "",
    h("div", { className: "bar flat" }, h("div", { className: "segments wrapped", role: "group", ariaLabel: "Price" }, Object.entries(data.metrics).map(([id, x]) => h("button", { "aria-pressed": id === metric, onclick: () => { metric = id; remember("metric", id); showEnergy(ctx); } }, x.name)))),
    h("div", { className: "energy" }, h("div", {}, h("div", { className: "map", id: "price-map" }), h("div", { className: "legend", id: "price-legend" })), h("section", { id: "price-country" })),
    h("div", { id: "price-table" }), h("section", { id: "energy-news" })));
  drawMap(); drawCountry(); drawTable(); drawNews();
}

const benchmark = b => h("div", {}, h("dt", {}, b.name), h("dd", {}, fmt(b.value, b.digits), h("span", { className: "unit" }, " " + b.unit),
  h("small", {}, b.before ? `${percent(b.value, b.before)} in ${b.monthly ? "a month" : "4 weeks"}, ` : "", b.monthly ? `average of ${month(b.ts)}` : b.live ? ago(b.ts) : day(b.ts)), spark(b), h("p", { className: "small" }, b.means), origin(b.live ? "world_live" : "world")));
function spark(b) {
  const lo = Math.min(...b.line), hi = Math.max(...b.line), pts = b.line.map((v, i) => `${(i / (b.line.length - 1 || 1) * 118 + 1).toFixed(1)},${(25 - (v - lo) / (hi - lo || 1) * 22).toFixed(1)}`);
  return s("svg", { class: "spark", viewBox: "0 0 120 28", role: "img", "aria-label": `${b.name} over a year, from ${fmt(lo, b.digits)} to ${fmt(hi, b.digits)} ${b.unit}` }, s("polyline", { points: pts.join(" ") }));
}

// Five groups with about the same number of countries each.
function steps() {
  const v = Object.values(m().countries).map(c => c.value).sort((a, b) => a - b), round = x => +x.toFixed(m().digits);
  return v.length < 5 ? [] : [...new Set([.2, .4, .6, .8].map(q => round(v[Math.floor(q * v.length)])))];
}

function drawMap() {
  const cuts = steps(), countries = m().countries, values = {};
  for (const [cc, c] of Object.entries(countries)) values[cc] = { step: cuts.length ? cuts.filter(x => +c.value.toFixed(m().digits) >= x).length + (4 - cuts.length) : 2, text: fmt(c.value) };
  map = new WorldMap($("#price-map"), { tip, label: `${m().name} by country`, onMark: () => {}, onVehicle: () => {}, onCountry: cc => { if (countries[cc]) choose(cc); },
    about: cc => [ctx.place(cc) ?? cc, countries[cc] ? `${fmt(countries[cc].value)} ${m().unit}, ${when(cc, countries[cc].ts)}` : "No free source"] });
  map.names = ctx.meta.countries;
  map.view("europe");
  map.paint({ values, names: ctx.meta.countries, selected: country });
  const label = i => i === 0 ? `under ${fmt(cuts[0])}` : i === cuts.length ? `${fmt(cuts.at(-1))} and more` : `${fmt(cuts[i - 1])} to ${fmt(cuts[i])}`;
  $("#price-legend").replaceChildren(h("span", {}, h("b", {}, m().unit)), ...(cuts.length ? [...cuts, 0].map((_, i) => h("span", {}, h("i", { className: "swatch v" + (i + 4 - cuts.length) }), label(i))) : []), h("span", {}, h("i", { className: "swatch none" }), "No free source"));
}

function choose(cc) { country = cc; remember("energyCountry", cc); drawCountry(); drawTable(); for (const [k, p] of Object.entries(map.shapes)) p.classList.toggle("on", k === cc); }

async function drawCountry() {
  const box = $("#price-country"), known = Object.keys(m().countries).sort((a, b) => ctx.place(a).localeCompare(ctx.place(b)));
  if (!known.length) return box.replaceChildren(h("p", { className: "quiet" }, metric === "power_spot" ? "The first prices arrive within a few minutes. The service allows two requests a minute, so all countries take about 20 minutes." : metric === "gas_storage" ? "Nothing yet. This needs a free key from AGSI, see Settings, Other sources. With a key it takes about a minute." : "No prices yet. They arrive within a few minutes after the start."));
  const cc = m().countries[country] ? country : known[0], c = m().countries[cc], asked = metric + cc;
  const pick = h("select", { ariaLabel: "Country", onchange: e => choose(e.target.value) }, known.map(k => h("option", { value: k }, ctx.place(k)))); pick.value = cc;
  const chart = h("div", { className: "chartbox" });
  box.replaceChildren(pick, h("p", { className: "price" }, fmt(c.value), h("span", { className: "unit" }, " " + m().unit)),
    h("p", { className: "small quiet" }, [when(cc, c.ts), c.before != null ? `${change(c.value, c.before)}${metric === "power_spot" ? " €/MWh" : metric === "gas_storage" ? " points" : ""} compared with ${m().compare === "average of the 7 days before" ? "the average of the 7 days before" : m().compare}` : ""].filter(Boolean).join(". ") + "."),
    c.low != null ? h("p", { className: "small quiet" }, `Cheapest hour ${fmt(c.low)}, most expensive ${fmt(c.high)}.`, c.next != null ? ` Tomorrow ${fmt(c.next)} on average.` : "") : "",
    h("p", { className: "means" }, c.state ? h("b", {}, c.state === "high" ? "Unusually high. " : "Unusually low. ") : "", c.means),
    chart, h("p", { className: "small quiet" }, m().about), origin(metric, metric.endsWith("_home") || metric === "power_spot" ? null : c.ts, metric.endsWith("_home") ? `Published for the ${when(cc, c.ts)}` : metric === "power_spot" ? `Prices for ${day(c.ts)}` : ""));
  try {
    const past = await api(`energy/${metric}/${cc}`);
    if (metric + cc === asked && chart.isConnected) chart.replaceChildren(...lineChart(past, ctx.place(cc), cc));
  } catch (e) { chart.replaceChildren(h("p", { className: "small err" }, e.message)); }
}

function lineChart({ points, median }, name, cc) {
  if (points.length < 2) return [h("p", { className: "small quiet" }, "The history grows from here on.")];
  const W = 360, H = 190, L = 38, B = 22, T = 8, first = points[0][0], last = points.at(-1)[0];
  median = median.filter(p => p[0] >= first && p[0] <= last);
  const band = points.filter(p => p[2] != null), vals = [...points.map(p => p[1]), ...median.map(p => p[1]), ...band.flatMap(p => [p[2], p[3]])];
  let lo = Math.min(...vals), hi = Math.max(...vals);
  if (band.length) { const sorted = band.map(p => p[3]).sort((a, b) => a - b); hi = Math.max(sorted[Math.floor(.95 * sorted.length)], ...points.map(p => p[1])); lo = Math.min(0, ...points.map(p => p[1]), Math.max(lo, -.25 * hi)); }
  const raw = (hi - lo || 1) / 4, mag = 10 ** Math.floor(Math.log10(raw)), step = [1, 2, 2.5, 5, 10].map(x => x * mag).find(x => x >= raw);
  lo = Math.floor(lo / step) * step; hi = Math.ceil(hi / step) * step;
  const x = ts => L + (ts - first) / (last - first) * (W - L - 8), y = v => T + (1 - (Math.min(hi, Math.max(lo, v)) - lo) / (hi - lo)) * (H - T - B), digits = Math.max(0, -Math.floor(Math.log10(step) + 1e-9));
  const svg = s("svg", { class: "line", viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": `${m().name} in ${name}, ${when(cc, first)} to ${when(cc, last)}` });
  for (let v = lo; v <= hi + step / 2; v += step) svg.append(s("line", { x1: L, x2: W - 8, y1: y(v), y2: y(v), class: Math.abs(v) < 1e-9 ? "zero" : null }), s("text", { x: L - 6, y: y(v) + 4, "text-anchor": "end" }, v.toFixed(Math.min(2, digits))));
  const line = (p, c) => s("polyline", { class: c, points: p.map(q => `${x(q[0]).toFixed(1)},${y(q[1]).toFixed(1)}`).join(" ") });
  if (band.length) svg.append(s("polygon", { points: [...band.map(p => [p[0], p[3]]), ...band.map(p => [p[0], p[2]]).reverse()].map(q => `${x(q[0]).toFixed(1)},${y(q[1]).toFixed(1)}`).join(" ") }));
  if (median.length > 1) svg.append(line(median, "median"));
  svg.append(line(points, "main"), s("text", { x: L, y: H - 5 }, when(cc, first)), s("text", { x: W - 8, y: H - 5, "text-anchor": "end" }, when(cc, last)));
  if (points.length < 20) for (const p of points) svg.append(s("circle", { cx: x(p[0]), cy: y(p[1]), r: 3.5 }));
  const cross = s("line", { class: "cross", y1: T, y2: H - B }), dot = s("circle", { r: 4.5 }), hit = s("rect", { class: "hit", x: L, y: 0, width: W - L, height: H });
  cross.style.display = dot.style.display = "none";
  hit.addEventListener("pointermove", e => {
    const r = svg.getBoundingClientRect(), at = (e.clientX - r.left) / r.width * W, p = points.reduce((a, b) => Math.abs(x(b[0]) - at) < Math.abs(x(a[0]) - at) ? b : a), mid = median.find(q => q[0] === p[0]);
    cross.setAttribute("x1", x(p[0])); cross.setAttribute("x2", x(p[0])); dot.setAttribute("cx", x(p[0])); dot.setAttribute("cy", y(p[1]));
    cross.style.display = dot.style.display = "";
    tip(e, [`${fmt(p[1])} ${m().unit}`, [when(cc, p[0]), p[2] != null ? `cheapest hour ${fmt(p[2])}, dearest ${fmt(p[3])}` : "", mid ? `all countries ${fmt(mid[1])}` : ""].filter(Boolean).join(", ")]);
  });
  hit.addEventListener("pointerleave", () => { cross.style.display = dot.style.display = "none"; tip(); });
  svg.append(cross, dot, hit);
  return [svg, h("p", { className: "small keysline" }, h("span", {}, h("i", { className: "stroke main" }), name), median.length > 1 ? h("span", {}, h("i", { className: "stroke median" }), "Middle of all countries") : "", band.length ? h("span", {}, h("i", { className: "stroke band" }), "Cheapest to dearest hour") : "")];
}

function drawTable() {
  const rows = Object.entries(m().countries).sort((a, b) => b[1].value - a[1].value), spot = metric === "power_spot", shown = all ? rows : rows.slice(0, 12);
  if (!rows.length) return $("#price-table").replaceChildren();
  const mine = rows.findIndex(([cc]) => cc === country);
  if (!all && mine >= 12) shown.push(rows[mine]);
  $("#price-table").replaceChildren(h("div", { className: "head" }, h("h2", {}, `${m().name}, ${plural(rows.length, "country", "countries")}`), h("span", { className: "small quiet" }, metric === "gas_storage" ? "Fullest first" : "Most expensive first")),
    h("div", { className: "wrap" }, h("table", { className: "tight prices" }, h("thead", {}, h("tr", {}, h("th", { className: "num" }, ""), h("th", {}, "Country"), h("th", { className: "num" }, m().unit), h("th", { className: "num" }, `Against ${m().compare.replace("average of the ", "")}`), spot ? [h("th", { className: "num hide-s" }, "Cheapest hour"), h("th", { className: "num hide-s" }, "Dearest hour"), h("th", { className: "num" }, "Tomorrow")] : h("th", { className: "num" }, "Published for"))),
      h("tbody", {}, shown.map(([cc, c]) => h("tr", { className: cc === country ? "mine" : "" }, h("td", { className: "num quiet" }, rows.findIndex(r => r[0] === cc) + 1), h("td", {}, h("button", { className: "link story-link", onclick: () => { choose(cc); } }, ctx.place(cc))), h("td", { className: "num" }, c.state ? h("span", { className: "tag " + c.state }, c.state === "high" ? "high " : "low ") : "", h("b", {}, fmt(c.value))), h("td", { className: "num" }, change(c.value, c.before)),
        spot ? [h("td", { className: "num quiet hide-s" }, c.low != null ? fmt(c.low) : ""), h("td", { className: "num quiet hide-s" }, c.high != null ? fmt(c.high) : ""), h("td", { className: "num" }, c.next != null ? fmt(c.next) : "")] : h("td", { className: "num quiet" }, when(cc, c.ts))))))),
    rows.length > 12 ? h("p", { className: "actions" }, h("button", { className: "btn", onclick: () => { all = !all; drawTable(); } }, all ? "Show fewer" : `Show all ${rows.length}`)) : "");
}

async function drawNews() {
  const box = $("#energy-news");
  let found = [];
  try { found = (await ctx.overview()).stories.filter(x => WORDS.test(x.title) || THEMES.some(t => Object.values(x.stocks).includes(t))).slice(0, 8); } catch { return; }
  if (!box.isConnected) return;
  box.replaceChildren(h("h2", {}, "Energy in the news"), found.length ? h("ul", { className: "stories plain" }, found.map(x => h("li", {}, h("button", { className: "link story-link", onclick: () => ctx.openStory(x.id) }, x.title), h("p", { className: "small quiet" }, [ctx.place(x.country), plural(x.outlets, "outlet"), ago(x.last)].filter(Boolean).join(", "))))) : h("p", { className: "quiet" }, "No energy story in the current time window."));
}
