// The page Vital signs: ships, planes, trains, roads, water and weather, always beside their usual value.
import { WorldMap, ROLES, s, symbol } from "./map.js";
import { $, h, plural, day, clock, ago, link, tip, api, lab, certainty, quick } from "./kit.js";

const WORD = ["As usual", "Noticeable", "Unusual", "Very unusual"];
const TAB_WAYS = { sea: ["lanes"], land: ["rails", "roads"], air: [], water: [], weather: [], trade: [], all: ["lanes"] };
const LEAD = { all: "What is furthest from normal right now, in every field.", sea: "Ships in straits and ports are counted by satellite and appear about a week late. The Baltic Sea is live.", air: "Planes in the air in 31 areas, GPS interference, military flights that show themselves, and delays at US airports.",
  land: "Disruptions in Switzerland and Belgium, closures and long jams on Germany's motorways. Other countries offer nothing free without a key, there the news has to do.", water: "Reservoirs, rivers that carry freight, and the rain of the last months in 165 places.", trade: "What people buy, what the EU buys abroad, and what the currencies there are worth. Much of it stands in for sales that companies publish months later.", weather: "Temperature against the usual of these weeks, and storms in the forecast. 165 places." };
let data, ctx, map, tab = "all", chosen = null, ways = {}, full = new Set();

// --- pieces that other pages use too ---
export const num = v => v == null ? "–" : Math.abs(v) >= 100 || Number.isInteger(v) ? Math.round(v).toLocaleString("en") : (+v.toFixed(1)).toString();
export const share = g => g.usual ? Math.round(100 * (g.value / g.usual - 1)) : null;
// Percent against a year before and degrees can be below zero, so they are compared by difference and not by share.
const apart = g => g.group === "weather" || g.group === "demand" && /^[%°]/.test(g.unit ?? "");
const off = g => { if (g.group === "demand" && apart(g)) return ""; const p = share(g); return p == null || g.group === "weather" || Math.max(g.value, g.usual) < 5 ? "" : p > 300 ? `${(g.value / g.usual).toFixed(0)} times the usual` : p ? `${p > 0 ? "+" : "−"}${Math.abs(p)}%` : "exactly as usual"; };
const rate = v => v >= 1000 ? Math.round(v).toLocaleString("en") : v.toPrecision(4).replace(/(\.\d*?)0+$/, "$1").replace(/\.$/, "");        // 1.068 dollars, but 27,635 dong
export const reading = g => g.group === "weather" ? `${num(g.value)} °C, usual ${g.usual == null ? "not known yet" : `${num(g.usual)} °C`}` : g.group === "currency" ? `${rate(g.value)} ${g.unit}${g.usual != null ? `, usual ${rate(g.usual)}` : ""}` : `${num(g.value).replace("-", "−")}${g.unit?.[0] === "%" && g.group === "demand" ? "" : " "}${g.unit ?? ""}${g.usual != null && g.group !== "airport" ? `, usual ${num(g.usual).replace("-", "−")}` : ""}`;
export const short = g => ({ sea: () => g.usual ? `${num(g.value)} of ${num(g.usual)}` : num(g.value), air: () => g.usual ? `${num(g.value)} of ${num(g.usual)}` : num(g.value), port: () => `${g.name} ${g.usual ? Math.round(100 * g.value / g.usual) + "%" : ""}`, gps: () => `GPS ${g.value}%`, military: () => `${g.value} military`, airport: () => `${g.name.replace(/.*\(|\)/g, "")} ${g.value} min`,
  rail: () => `${g.value}`, road: () => `${num(g.value)}`, water: () => `${g.value}%`, river: () => g.unit === "cm" ? `${g.value} cm` : g.usual ? `${Math.round(100 * g.value / g.usual)}%` : `${num(g.value)} m³/s`, rain: () => g.usual ? `${Math.round(100 * g.value / g.usual)}% rain` : "", weather: () => `${Math.round(g.now ?? g.value)}°`, storm: () => `${g.value} ${g.unit}` }[g.group] ?? (() => ""))();
export const spark = (values, usual, unit = "") => {
  if (!values || values.length < 3) return "";
  const v = values.filter(x => x != null), lo = Math.min(...v, usual ?? Infinity), hi = Math.max(...v, usual ?? -Infinity), y = x => (26 - (x - lo) / (hi - lo || 1) * 22).toFixed(1), at = i => (i / (v.length - 1) * 118 + 1).toFixed(1);
  return s("svg", { class: "spark", viewBox: "0 0 120 30", role: "img", "aria-label": `From ${num(v[0])} to ${num(v.at(-1))} ${unit}` }, ...(usual != null ? [s("line", { class: "usual", x1: 0, x2: 120, y1: y(usual), y2: y(usual) })] : []), s("polyline", { points: v.map((x, i) => `${at(i)},${y(x)}`).join(" ") }), s("circle", { cx: at(v.length - 1), cy: y(v.at(-1)), r: 2.4 }));
};
export const meter = g => {                          // the reading as a bar, the usual value as a line across it
  if (apart(g)) { const wide = g.unit?.[0] === "%" ? 6 : 15, d = Math.max(-1, Math.min(1, g.usual == null ? 0 : (g.value - g.usual) / wide)) * 15; return s("svg", { class: "meter temp l" + g.level, viewBox: "0 0 100 10", preserveAspectRatio: "none", "aria-hidden": "true" }, s("rect", { class: "track", width: 100, height: 10 }), s("rect", { class: d > 0 ? "warm" : "cold", x: d > 0 ? 50 : 50 + d * 3.3, width: Math.abs(d) * 3.3, height: 10 }), s("rect", { class: "mark", x: 49.5, width: 1, height: 10 })); }
  const top = Math.max(g.value, g.usual ?? 0, 1) * 1.08;
  return s("svg", { class: `meter l${g.level}`, viewBox: "0 0 100 10", preserveAspectRatio: "none", "aria-hidden": "true" }, s("rect", { class: "track", width: 100, height: 10 }), s("rect", { class: "bar", width: 100 * g.value / top, height: 10 }), ...(g.usual ? [s("rect", { class: "mark", x: 100 * g.usual / top - .5, width: 1, height: 10 })] : []));
};
const learning = g => `Learning what is usual: ${g.group === "weather" || g.group === "rain" ? `${g.days ?? 0} of ${g.need} earlier years loaded` : `day ${Math.min((g.days ?? 0) + 1, g.need ?? 4)} of ${g.need ?? 4}`}`;
// mixed: a list with different fields, so the name alone would not say what was measured.
export const gaugeItem = (g, act, mixed) => h("li", { className: `reading l${g.level}` }, h("button", { onclick: act }, h("span", { className: "rh" }, h("span", {}, h("b", {}, g.name), mixed ? h("span", { className: "small quiet" }, ` ${g.field}`) : ""), h("span", { className: "small " + (g.level > 1 ? "err" : g.level ? "warn" : "quiet") }, g.learning ? "" : g.level ? WORD[g.level] : "")), meter(g),
  h("span", { className: "small" }, reading(g), h("span", { className: "quiet" }, g.learning ? `. ${learning(g)}` : off(g) ? ` (${off(g)})` : ""))));

export function gaugeDetail(g, place) {
  const SKY = [[0, "clear"], [3, "cloudy"], [48, "fog"], [57, "drizzle"], [67, "rain"], [77, "snow"], [82, "showers"], [86, "snow showers"], [99, "thunderstorm"]];
  return h("div", { className: "gdetail" }, h("h2", {}, g.name), h("p", { className: "scores" }, h("span", { className: "severity s" + g.level }, WORD[g.level]), certainty({ score: g.certainty })), meter(g), h("p", {}, h("b", {}, reading(g)), off(g) && !g.learning ? `, ${off(g)}` : ""),
    g.now != null ? h("p", { className: "small" }, `Now ${num(g.now)} °C${g.sky != null ? `, ${(SKY.find(([n]) => g.sky <= n) ?? SKY.at(-1))[1]}` : ""}.`) : "", g.goods != null ? h("p", { className: "small" }, `Goods loaded and unloaded: ${Math.round(g.goods * 100)}% of the usual weight.`) : "", g.short ? h("p", { className: "small" }, `Last 30 days: ${g.short[0]} mm${g.short[1] != null ? `, usual ${g.short[1]}` : ""}.`) : "",
    h("p", { className: "small" }, g.level || !g.about ? g.text : `${g.about}.`), g.learning ? h("p", { className: "note small" }, learning(g) + ". Until then nothing here is called unusual.") : "",
    g.trend?.length > 2 ? h("div", {}, spark(g.trend, g.usual, g.unit), h("p", { className: "small quiet" }, g.trend_unit === "years" ? "The same week in earlier years. " : g.ahead ? `The last ${g.trend.length - g.ahead - 1} days and the forecast for ${g.ahead}. ` : g.group === "rain" ? "Rain by week. " : "", g.usual != null ? "The dashed line is the usual value." : "")) : "",
    g.items?.length ? h("ul", { className: "refs small" }, g.items.slice(0, 12).map(x => h("li", {}, x.url ? link(x.url, x.title) : x.title, h("span", { className: "quiet" }, [x.text, x.minutes ? ` ${x.minutes} min` : "", x.ts ? ` ${ago(x.ts)}` : ""].filter(Boolean).join(" "))))) : "",
    h("p", { className: "origin" }, lab(g.kind ?? "measured"), ` ${g.source_name ?? ""} ${["sea", "port"].includes(g.group) && !g.live ? `Average of the 7 days up to ${day(g.ts)}` : `${day(g.ts)}, ${clock(g.ts)}`}. `, g.url ? link(g.url, "Source") : "", place ? `. ${place}` : ""));
}

export const forceDetail = (p, place) => h("div", {}, h("h1", {}, p.name), h("p", {}, [ROLES[p.role], p.type, place ? `registered in ${place}` : ""].filter(Boolean).join(", ")), h("p", { className: "small" }, [p.height === "ground" ? "On the ground" : p.height ? `${Math.round(p.height * .3048 / 100) / 10} km high` : "", p.speed ? (p.role === "warship" ? `${p.speed} knots` : `${Math.round(p.speed * 1.852)} km/h`) : "", clock(p.ts)].filter(Boolean).join(", ")),
  p.hex ? h("p", { className: "small" }, link(`https://globe.adsb.fi/?icao=${p.hex}`, "Follow it on adsb.fi")) : "", h("p", { className: "origin" }, lab("measured"), p.role === "warship" ? " Position sent by the ship, Digitraffic." : " Position sent by the aircraft, received by volunteers of adsb.fi. Many military planes switch it off."));
export const fleetDetail = f => h("div", {}, h("h1", {}, `US Navy, ${f.place}`), h("ul", { className: "plainlist" }, f.ships.map(x => h("li", {}, h("b", {}, x.name), h("span", { className: "quiet" }, `, ${x.kind.toLowerCase()} ${x.hull}${x.port ? ", in port" : ""}`)))),
  h("p", { className: "origin gap" }, lab("reported"), ` USNI News, ${day(f.at)}. The report names the sea area, so the mark does not show the exact place.${f.old ? " It is older than twelve days, so ships may have moved on." : ""} `, link(f.url, "Read the report")));

export async function loadWays(kinds) {
  for (const k of kinds) ways[k] ??= await (await fetch(new URL(`${k}.json`, import.meta.url))).json();
  return ways;
}

// --- the page ---
export async function showVitals(context, arg) {
  ctx = context;
  if (arg && (arg === "all" || TAB_WAYS[arg])) tab = arg;
  if (!data) $("#main").replaceChildren(h("p", { className: "quiet pad" }, "Loading"));
  try { data = await quick("vitals"); } catch (e) { return ctx.failed(e, "vitals"); }
  if (ctx.page !== "vitals") return;
  const groups = tab === "all" ? null : new Set(data.tabs[tab][1]), of = data.gauges.filter(g => !groups || groups.has(g.group)), loud = of.filter(g => g.level), odd = tab === "all" ? loud.filter(g => g.group !== "rain" && g.group !== "weather" || g.level > 1) : loud;
  const bad = data.sources.filter(x => x.on && ["failing", "never"].includes(x.state)), offs = data.sources.filter(x => !x.on), first = data.sources.filter(x => x.on && x.state === "starting");
  $("#main").replaceChildren(h("div", { className: "page wide vitals" }, h("h1", {}, "Vital signs"), h("p", { className: "lead" }, LEAD[tab]),
    h("div", { className: "bar flat" }, h("div", { className: "segments wrapped", role: "group", ariaLabel: "Field" }, Object.entries({ all: ["Far from usual"], ...data.tabs }).map(([id, [name]]) => { const n = data.gauges.filter(g => g.level > 1 && (id === "all" || data.tabs[id][1].includes(g.group))).length; return h("button", { "aria-pressed": id === tab, onclick: () => { chosen = null; location.hash = "#vitals/" + id; } }, name, n && id !== "all" ? h("span", { className: "count" }, n) : ""); }))),
    bad.length ? h("p", { className: "note" }, `Not answering at the moment: ${bad.map(x => ctx.nice(x.name)).join(", ")}. The last known readings stay. The reason is on the `, h("a", { href: "#system" }, "System page"), ".") : "", offs.length ? h("p", { className: "small quiet" }, `Switched off: ${offs.map(x => ctx.nice(x.name)).join(", ")}.`) : "",
    first.length && data.gauges.length < 40 ? h("p", { className: "small quiet" }, `The first readings of ${first.map(x => ctx.nice(x.name)).join(", ")} are on their way. That can take some minutes.`) : "",
    h("div", { className: "vgrid" }, h("div", {}, h("div", { className: "map", id: "vital-map" }), h("div", { className: "legend open" }, tab === "weather" ? [h("span", {}, h("i", { className: "vkey warm" }), "Warmer than usual"), h("span", {}, h("i", { className: "vkey cold" }), "Colder than usual"), h("span", {}, h("i", { className: "vkey mild" }), "Near the usual, or not known yet")] : h("span", {}, h("i", { className: "vkey full" }), "Ring: how much of the usual"), tab === "land" ? [h("span", {}, h("i", { className: "wkey rail" }), "Main railway"), h("span", {}, h("i", { className: "wkey road" }), "Motorway")] : tab === "sea" ? h("span", {}, h("i", { className: "wkey lane" }), "Sea lane") : "", tab === "air" ? h("span", {}, symbol("force"), "Military plane") : "", tab === "weather" ? "" : [h("span", {}, h("i", { className: "vkey l1" }), "Noticeable"), h("span", {}, h("i", { className: "vkey l2" }), "Unusual"), h("span", {}, h("i", { className: "vkey l3" }), "Very unusual")], h("span", { className: "quiet" }, "Zoom in for more places, lines and names"))),
      h("aside", { id: "vital-side" })),
    h("div", { id: "vital-more" })));
  drawMap(of);
  drawSide(odd, of);
  drawMore(of);
}

async function drawMap(of) {
  const pick = g => { chosen = g.id; drawSide(null, of); $("#vital-side").scrollIntoView({ block: "nearest" }); };
  map = new WorldMap($("#vital-map"), { tip, label: "Map of readings", onMark: () => {}, onVehicle: () => {}, onSensor: () => {}, onPin: () => {}, onCable: () => {}, onCountry: () => {}, onGauge: pick, about: cc => [ctx.place(cc) ?? cc, `${data.gauges.filter(g => g.country === cc && g.level).length} unusual readings`],
    onForce: p => $("#vital-side").replaceChildren(h("button", { className: "btn", onclick: () => drawSide(null, of) }, "Back to the list"), forceDetail(p, ctx.place(p.from))), onFleet: f => $("#vital-side").replaceChildren(h("button", { className: "btn", onclick: () => drawSide(null, of) }, "Back to the list"), fleetDetail(f)) });
  const mine = map, weather = tab === "weather", marks = of.filter(g => g.lat != null && (tab !== "all" || g.level) && (g.group !== "rain" || g.level || tab === "water")).map(g => ({ ...g, label: short(g), dot: weather && g.group === "weather" ? (g.usual == null ? "mild" : g.value - g.usual > 2.5 ? "warm" : g.value - g.usual < -2.5 ? "cold" : "mild") : null }));
  const spots = tab === "land" ? of.flatMap(g => (g.items ?? []).filter(x => x.lat != null).map(x => ({ id: g.id, group: "item", name: x.title, title: `${x.title}${x.minutes ? `, ${x.minutes} minutes` : ""}`, lat: x.lat, lon: x.lon, level: g.group === "road" && x.minutes < 45 && x.minutes ? 1 : 2, value: 1, way: 1, text: x.text ?? "", label: x.road ?? "" }))) : [];
  const power = tab === "air" || tab === "sea" ? { planes: tab === "air" ? data.forces.planes.filter(p => p.role !== "warship") : data.forces.planes.filter(p => p.role === "warship"), fleet: tab === "sea" ? data.forces.fleet : [], always: true } : null;
  map.update({ stories: [], countries: {}, names: ctx.meta.countries, selected: null, gauges: [...spots, ...marks], forces: power });
  if (tab === "land") map.view("europe");
  try {
    await loadWays(TAB_WAYS[tab]);
    if (mine !== map) return;
    for (const k of TAB_WAYS[tab]) map.setWay(k, ways[k]);
    if (tab === "sea") { const r = await api("ships"); if (mine === map) map.setTraffic(r.ships); }
  } catch { /* the map works without them */ }
}

function drawSide(odd, of) {
  const box = $("#vital-side"), g = chosen && data.gauges.find(x => x.id === chosen), go = x => { chosen = x.id; if (x.lat != null) center(x); drawSide(null, of); };
  odd ??= tab === "all" ? of.filter(x => x.level && (x.group !== "rain" && x.group !== "weather" || x.level > 1)) : of.filter(x => x.level);
  if (g) return box.replaceChildren(h("button", { className: "btn", onclick: () => { chosen = null; map.view(tab === "land" ? "europe" : "all"); drawSide(null, of); } }, "Back to the list"), gaugeDetail(g, ctx.place(g.country)));
  const new_ = of.filter(x => x.learning).length;
  box.replaceChildren(h("h2", {}, odd.length ? `${plural(odd.length, "reading")} away from the usual` : "Everything as usual"), new_ ? h("p", { className: "small quiet" }, `${plural(new_, "reading")} still learn${new_ === 1 ? "s" : ""} what is usual. Weather needs a few hours for that, everything else about four days.`) : "",
    h("ul", { className: "readings" }, (odd.length ? odd : of.filter(x => !x.learning)).slice(0, tab === "all" ? 24 : 18).map(x => gaugeItem(x, () => go(x), true))), odd.length || of.length ? "" : h("p", { className: "quiet" }, "No readings yet."));
}
function center(g) {                                // bring a place into the middle
  const [x, y] = map.where(g.lat, g.lon);
  map.set(5, 500 - 5 * x, map.middle() - 5 * y);
}

function drawMore(of) {
  const box = $("#vital-more"), by = {};
  for (const g of of) (by[g.group] ??= []).push(g);
  const table = (id, list) => { const open = full.has(id), rows = [...list].sort((a, b) => b.level - a.level || (a.group === "port" ? b.value - a.value : a.name.localeCompare(b.name))).slice(0, open ? 400 : 6);
    return h("section", {}, h("div", { className: "head" }, h("h2", {}, data.groups[id]), list.length > 6 ? h("button", { className: "link small", onclick: () => { open ? full.delete(id) : full.add(id); drawMore(of); } }, open ? "Show fewer" : `Show all ${list.length}`) : ""),
      h("ul", { className: "readings" }, rows.map(g => gaugeItem(g, () => { chosen = g.id; if (g.lat != null) center(g); drawSide(null, of); scrollTo({ top: 0, behavior: "smooth" }); })))); };
  const planes = data.forces.planes.filter(p => p.role !== "warship" && p.role !== "lift" && p.role !== "fighter"), ships = data.forces.planes.filter(p => p.role === "warship");
  box.replaceChildren(h("div", { className: "vgroups" }, tab === "all" ? "" : Object.entries(by).sort(([a], [b]) => data.tabs[tab][1].indexOf(a) - data.tabs[tab][1].indexOf(b)).map(([id, list]) => table(id, list)),
    tab === "sea" ? h("section", {}, h("h2", {}, "US Navy, last report"), data.forces.fleet.length ? h("ul", { className: "plainlist" }, data.forces.fleet.map(f => h("li", {}, h("b", {}, f.place), h("span", { className: "quiet" }, `: ${f.ships.slice(0, 4).map(x => x.name.replace("USS ", "")).join(", ")}${f.ships.length > 4 ? ` and ${f.ships.length - 4} more` : ""}`)))) : h("p", { className: "quiet" }, "No report yet."), data.forces.fleet.length ? h("p", { className: "origin" }, lab("reported"), ` USNI News, ${day(data.forces.fleet[0].at)}. Sea areas, not exact places.`) : "",
      ships.length ? h("p", { className: "small" }, `Warships in the Baltic Sea that show themselves: ${ships.map(x => x.name).join(", ")}.`) : "") : "",
    tab === "air" ? h("section", {}, h("h2", {}, "Tankers, radar and reconnaissance in the air"), planes.length ? h("ul", { className: "plainlist" }, planes.slice(0, 30).map(p => h("li", {}, h("b", {}, p.name), h("span", { className: "quiet" }, `, ${ROLES[p.role].toLowerCase()}${p.type ? ` ${p.type}` : ""}${ctx.place(p.from) ? `, ${ctx.place(p.from)}` : ""}`)))) : h("p", { className: "quiet" }, "None visible right now."), h("p", { className: "origin" }, lab("measured"), " ", link("https://adsb.fi/", "adsb.fi"), ". Only aircraft that transmit their position.")) : ""),
    h("p", { className: "origin gap" }, "Sources: ", ["IMF PortWatch", "adsb.fi", "Digitraffic (CC BY 4.0)", "Open-Meteo (CC BY 4.0)", "MITECO", "NVE", "PEGELONLINE", "FAA", "SBB", "iRail", "Autobahn GmbH", "USNI News, Eurostat, Apple, currency-api (CC0)"].join(", "), ". Lines: Natural Earth; sea lanes: newzealandpaul/Shipping-Lanes (CC BY-SA 4.0)."));
}
