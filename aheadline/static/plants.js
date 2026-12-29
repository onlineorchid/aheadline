// Your own places: factories, mills, warehouses or shops that you added, what happens around them, and who stands behind them.
import { tabs, WEB_TABS } from "./chains.js";
import { WorldMap } from "./map.js";
import { $, h, plural, ago, tip, toast, api, quick, lab, move, outside } from "./kit.js";
import { num } from "./vitals.js";

let ctx, data, map, pick = { by: "", step: "", land: "", find: "" }, all = {};
const WORD = ["Quiet", "Hint", "Signal", "Strong signal"], RISK = ["low", "low to medium", "medium to high", "high", "extremely high"];
const date = iso => new Date(iso + "T12:00:00Z").toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short" });
const many = n => plural(n, "place"), people = n => n >= 1e6 ? `${(n / 1e6).toFixed(1)} million people` : `${n.toLocaleString("en")} people`;
const go = id => "#web/places" + (id ? "/" + id : "");

export async function showPlants(context, id) {
  ctx = context;
  if (id?.startsWith("region:")) return showRegion(id);
  if (id?.startsWith("by:")) pick = { by: decodeURIComponent(id.slice(3)), step: "", land: "", find: "" };
  try { data = await quick("plants"); } catch (e) { return ctx.failed(e, "web"); }
  if (ctx.page !== "web") return;
  map = null;
  const head = h("div", { className: "head" }, h("h1", {}, "Your places"), tabs("web", "places", WEB_TABS));
  if (!data.n) return $("#main").replaceChildren(h("div", { className: "page wide signals plants" }, head, invitation()));
  const chosen = (key, label, list) => h("select", { ariaLabel: label, onchange: e => { pick[key] = e.target.value; draw(); } }, h("option", { value: "" }, label), list.map(x => x.list ? h("optgroup", { label: x.label }, x.list.map(([v, t]) => h("option", { value: v, selected: v === pick[key] }, t))) : h("option", { value: x[0], selected: x[0] === pick[key] }, x[1])));
  const steps = {};
  for (const r of data.regions) for (const [k, n] of Object.entries(r.steps)) steps[k] = (steps[k] ?? 0) + n;
  $("#main").replaceChildren(h("div", { className: "page wide signals plants" }, head,
    h("p", { className: "lead" }, `${many(data.n)} in ${plural(data.regions.length, "region")} of ${plural(data.lands.length, "country", "countries")}`, data.workers ? `, where about ${people(data.workers)} work` : "", ". Signs of different kinds around them are put side by side. One is a hint, two are a signal."),
    h("div", { className: "whofind" }, chosen("by", "All companies and investors", [{ label: "Companies", list: data.firms.map(f => [f.ticker, `${f.name} (${f.n})`]) }, { label: "Investors behind them", list: data.investors.map(p => ["~" + p.name, `${p.name} (${p.n})`]) }]),
      chosen("step", "All kinds of work", Object.entries(steps).sort((a, b) => b[1] - a[1]).map(([k, n]) => [k || "-", `${data.steps[k]} (${n})`])), chosen("land", "All countries", data.lands.map(l => [l.cc, `${ctx.place(l.cc)} (${l.n})`])),
      h("input", { type: "search", placeholder: "Find a region", ariaLabel: "Find a region", value: pick.find, oninput: e => { pick.find = e.target.value; draw(); } })),
    h("p", { className: "small quiet", id: "plants-why" }), h("div", { className: "halves rise" }, h("div", {}, h("div", { className: "map", id: "plants-map" }), h("section", { id: "plants-soon", className: "gap" })), h("div", {}, h("section", { id: "plants-now" }), h("section", { id: "plants-wide" }))),
    h("section", { id: "plants-lands" }), h("section", { id: "plants-behind" }), manage()));
  map = new WorldMap($("#plants-map"), { tip, label: "Map of your places", onMark: () => {}, onVehicle: () => {}, onSensor: () => {}, onPin: () => {}, onCable: () => {}, onGauge: () => {}, onForce: () => {}, onFleet: () => {}, onPlace: r => { location.hash = go(r.id); },
    onCountry: cc => { if (!data.lands.some(l => l.cc === cc)) return; pick.land = pick.land === cc ? "" : cc; showPlants(ctx, ""); }, about: cc => { const l = data.lands.find(x => x.cc === cc); return [ctx.place(cc) ?? cc, l ? `${many(l.n)} in ${plural(l.regions, "region")}` : "None of your places"]; } });
  draw();
}

// The regions that fit what is chosen above the map.
function fitting() {
  const by = !pick.by ? null : pick.by[0] === "~" ? new Set(data.investors.find(p => p.name === pick.by.slice(1))?.via.flatMap(v => data.firms.find(f => f.ticker === v.ticker)?.regions ?? [])) : new Set(data.firms.find(f => f.ticker === pick.by)?.regions ?? []);
  const text = pick.find.trim().toLowerCase(), step = pick.step === "-" ? "" : pick.step;
  return data.regions.filter(r => (!by || by.has(r.id)) && (!pick.step || r.steps[step]) && (!pick.land || r.cc === pick.land) && (!text || `${r.name} ${ctx.place(r.cc)}`.toLowerCase().includes(text)));
}

export const hint = (x, open) => h("li", {}, h("span", { className: "tag l" + x.level }, x.kindname), h("div", {}, x.story ? h("button", { className: "link story-link", onclick: () => open(x.story) }, x.text) : h("p", {}, x.text),
  h("p", { className: "small quiet" }, lab(x.basis), [x.km != null ? ` ${x.km} km away` : "", x.ts ? ` ${ago(x.ts)}` : ""].filter(Boolean).join(","))));
const hints = (list, kinds) => h("ul", { className: "hints" }, list.map(x => hint({ ...x, kindname: kinds[x.kind] }, ctx.openStory)));

function draw() {
  const rows = fitting(), loud = rows.filter(r => r.level), who = pick.by ? pick.by[0] === "~" ? data.investors.find(p => p.name === pick.by.slice(1)) : data.firms.find(f => f.ticker === pick.by) : null;
  $("#plants-why").replaceChildren(...!who ? [] : who.via ? [h("a", { href: `#stocks/money/${encodeURIComponent(who.name)}` }, who.name), " holds ", h("span", {}, who.via.map((v, i) => [i ? ", " : "", v.share ? `${v.share}% of ` : "a part of ", data.firms.find(f => f.ticker === v.ticker)?.name ?? v.ticker])), `. Their lists name ${many(who.n)}.`]
    : [h("a", { href: `#stocks/${who.ticker}` }, who.name), who.owns ? ` owns ${who.owns} and names ${who.n} of your places.` : ` names ${who.n} of your places in its public lists of suppliers.`]);
  const marks = rows.map(r => ({ ...r })); marks.big = true;
  map.update({ stories: [], countries: {}, names: ctx.meta.countries, selected: pick.land || null, places: marks });
  if (pick.land && !map.zoomedTo) { const l = rows[0]; if (l && map.k === 1) { const n = rows.length; map.near(rows.reduce((a, r) => a + r.lat, 0) / n, rows.reduce((a, r) => a + r.lon, 0) / n, n > 25 ? 3.2 : 5); } }
  const more = all.now ? loud : loud.slice(0, 5), wide = data.lands.filter(l => l.hints && (!pick.land || l.cc === pick.land));
  $("#plants-now").replaceChildren(h("h2", {}, "What happens there now"), more.length ? h("ul", { className: "spots" }, more.map(r => h("li", {}, h("h3", {}, h("a", { href: go(r.id) }, r.name), h("span", { className: "quiet" }, ` ${ctx.place(r.cc)}, ${many(r.n)}`), h("span", { className: "tag l" + r.level }, WORD[r.level])), hints(r.hints.slice(0, 3), data.kinds))))
    : h("p", { className: "quiet" }, "Nothing unusual at the places chosen above. Weather, smog, heat, ports and stories are checked all the time."),
    loud.length > 5 ? h("button", { className: "btn", onclick: () => { all.now = !all.now; draw(); } }, all.now ? "Show fewer" : `Show all ${loud.length}`) : "");
  $("#plants-wide").replaceChildren(h("h2", { className: "group" }, "What concerns a whole country"), ...wide.length ? [h("ul", { className: "spots" }, wide.sort((a, b) => b.level - a.level || b.n - a.n).slice(0, all.wide ? 99 : 5).map(l => h("li", {}, h("h3", {}, ctx.place(l.cc), h("span", { className: "quiet" }, ` ${many(l.n)}`)), hints(l.hints.slice(0, 2), data.kinds)))), wide.length > 5 ? h("button", { className: "btn", onclick: () => { all.wide = !all.wide; draw(); } }, all.wide ? "Show fewer" : `Show all ${wide.length}`) : ""] : [h("p", { className: "quiet" }, "No story, outage, currency or travel warning concerns a whole country with many of your places.")]);
  const soon = data.closed.filter(c => !pick.land || c.cc === pick.land), long = soon.filter(c => c.long), short = soon.filter(c => !c.long);
  $("#plants-soon").replaceChildren(h("h2", {}, "When factories stand still"), long.length ? h("ul", { className: "closures" }, long.map(closure)) : h("p", { className: "quiet" }, "No long closure in the next 75 days."),
    h("p", { className: "origin" }, lab("estimated"), " Longer than the official days, because workers travel home and orders wait. Dates that follow the moon can move by a day."),
    short.length ? h("details", { className: "same" }, h("summary", {}, `${plural(short.length, "single holiday")} until then`), h("ul", { className: "closures" }, short.map(closure))) : "");
  lands(); behind();
}
const closure = c => { const n = data?.lands.find(l => l.cc === c.cc)?.n, running = c.from <= new Date().toISOString().slice(0, 10); return h("li", {}, h("b", {}, c.long ? `${date(c.from)} to ${date(c.to)}` : date(c.from)), h("div", {}, h("p", {}, ctx.place(c.cc), n ? h("span", { className: "quiet" }, ` ${many(n)}`) : "", running && c.long ? h("span", { className: "tag l2" }, "now") : ""), h("p", { className: "small quiet" }, c.name, c.moon ? ", follows the moon" : ""))); };

function lands() {
  const rows = data.lands.filter(l => !pick.land || l.cc === pick.land), shown = all.lands ? rows : rows.slice(0, 10), next = cc => data.closed.find(c => c.cc === cc && c.long) ?? data.closed.find(c => c.cc === cc);
  $("#plants-lands").replaceChildren(h("h2", { className: "group" }, "By country"), h("div", { className: "scroll" }, h("table", { className: "lands" }, h("thead", {}, h("tr", {}, ["Country", "Places", "People", "EU buys clothes there", "A kilo costs", "Currency, a month", "Next closure", "Travel warning"].map((t, i) => h("th", { className: [1, 2, 3, 4, 5].includes(i) ? "r" : "" }, t)))),
    h("tbody", {}, shown.map(l => { const m = l.imports, n = next(l.cc); return h("tr", {}, h("td", {}, h("button", { className: "link", onclick: () => { pick.land = pick.land === l.cc ? "" : l.cc; showPlants(ctx, ""); } }, ctx.place(l.cc))), h("td", { className: "r" }, l.n), h("td", { className: "r" }, l.workers ? l.workers.toLocaleString("en") : "–"),
      h("td", { className: "r" }, m ? [`€${m.value.toLocaleString("en", { maximumFractionDigits: 0 })} m `, m.was ? move((m.value / m.was - 1) * 100) : ""] : "–"), h("td", { className: "r" }, m?.kilo ? [`€${m.kilo.toFixed(2)} `, m.kilo_was ? move((m.kilo / m.kilo_was - 1) * 100) : ""] : "–"), h("td", { className: "r" }, l.money?.month != null ? move(l.money.month) : "–"),
      h("td", {}, n ? `${date(n.from)}, ${n.name}` : "–"), h("td", {}, l.advice ? h("span", { className: l.advice.level > 2 ? "err" : "warn" }, ["", "Situation", "Parts", "Whole country"][l.advice.level]) : "None")); })))),
    rows.length > 10 ? h("button", { className: "btn", onclick: () => { all.lands = !all.lands; lands(); } }, all.lands ? "Show fewer" : `Show all ${rows.length}`) : "",
    h("p", { className: "origin" }, lab("reported"), ` Eurostat${rows.find(l => l.imports) ? ` for ${new Date(rows.find(l => l.imports).imports.month + "-15").toLocaleDateString("en-GB", { month: "long", year: "numeric" })}, against the same month a year before` : ", still loading"}; German Foreign Office; rates against the euro.`));
}

const bar = (n, top) => { const i = h("i"); i.style.width = Math.max(2, 100 * n / top) + "%"; return h("span", { className: "bar" }, i); };
const firmList = (list, top) => h("ul", { className: "stakes" }, list.map(f => h("li", {}, h("span", {}, h("a", { href: `#stocks/${f.ticker}` }, f.name)), bar(f.n, top), h("a", { className: "small quiet", href: go("by:" + encodeURIComponent(f.ticker)) }, f.owns ? `owns ${f.owns}, names ${f.n}` : `names ${f.n}`))));
const peopleList = (list, top) => h("ul", { className: "stakes" }, list.map(p => h("li", {}, h("span", {}, h("a", { href: `#stocks/money/${encodeURIComponent(p.name)}` }, p.name), h("span", { className: "small quiet" }, ` ${p.via.slice(0, 2).map(v => `${v.share ? v.share + "% of " : ""}${data?.firms?.find(f => f.ticker === v.ticker)?.name ?? ctx.meta.names[v.ticker] ?? v.ticker}`).join(", ")}`)), bar(p.n, top), h("a", { className: "small quiet", href: go("by:" + encodeURIComponent("~" + p.name)) }, many(p.n)))));
function behind() {
  const f = all.firms ? data.firms : data.firms.slice(0, 10), p = all.people ? data.investors : data.investors.slice(0, 10), top = data.firms[0]?.n ?? 1;
  $("#plants-behind").replaceChildren(h("div", { className: "halves rise" }, h("section", {}, h("h2", {}, "Listed companies that name them"), f.length ? firmList(f, top) : h("p", { className: "quiet" }, "No listed company was recognised in your file."), data.firms.length > 10 ? h("button", { className: "btn", onclick: () => { all.firms = !all.firms; behind(); } }, all.firms ? "Show fewer" : `Show all ${data.firms.length}`) : ""),
    h("section", {}, h("h2", {}, "Investors behind these companies"), p.length ? peopleList(p, top) : h("p", { className: "quiet" }, "No large owner is known yet."), data.investors.length > 10 ? h("button", { className: "btn", onclick: () => { all.people = !all.people; behind(); } }, all.people ? "Show fewer" : `Show all ${data.investors.length}`) : "")),
    h("p", { className: "origin" }, lab("reported"), " A company names a place in a public list of its suppliers. That does not say how much it buys there, or whether it still does."));
}

// --- one region ---------------------------------------------------------------------------------------------
async function showRegion(id) {
  let r;
  try { [r, data] = await Promise.all([quick("plants/" + id), quick("plants")]); } catch (e) { return ctx.failed(e, "web"); }
  if (ctx.page !== "web") return;
  const share = ([n, of]) => of ? `${Math.round(100 * n / of)}% of them` : "not known", fact = (name, ...text) => h("div", {}, h("dt", {}, name), h("dd", {}, ...text)), ahead = r.weather.days?.slice(r.weather.today) ?? [];
  let find = "";
  const list = h("tbody"), rows = () => list.replaceChildren(...r.places.filter(p => !find || [p.n, p.o ?? "", ...p.b].join(" ").toLowerCase().includes(find)).slice(0, all.places ? 400 : 25).map(p => h("tr", {}, h("td", {}, /^[A-Z]{2}\d{7}[0-9A-Z]{6}$/.test(p.id) ? h("a", outside(`https://opensupplyhub.org/facilities/${p.id}`), p.n) : p.n, p.o && p.o !== p.n ? h("p", { className: "small quiet" }, p.o) : ""), h("td", {}, (p.s ?? []).map(s => r.steps_names[s]).join(", ") || h("span", { className: "quiet" }, "Not stated")),
    h("td", { className: "r" }, p.w?.toLocaleString("en") ?? "–"), h("td", {}, p.f != null ? RISK[p.f] : "–"), h("td", { className: "r" }, p.h ? `${p.h[0]} → ${p.h[2]}` : "–"), h("td", { className: "small" }, p.b.join(", "), p.more ? ` and ${p.more} more` : ""))));
  rows();
  const box = h("div", { className: "map", id: "plants-map" });
  $("#main").replaceChildren(h("div", { className: "page wide signals plants" }, h("div", { className: "head" }, h("h1", {}, r.name, h("span", { className: "quiet" }, ` ${ctx.place(r.cc)}`)), h("a", { className: "btn", href: go() }, "All your places")),
    h("p", { className: "lead" }, many(r.n), r.workers ? `, about ${people(r.workers)}${r.counted < r.n ? ` (known for ${r.counted})` : ""}` : "", ". ", h("span", { className: "tag l" + r.level }, WORD[r.level])),
    h("div", { className: "halves" }, h("section", {}, h("h2", {}, "What happens there now"), r.hints.length || r.wide.length ? hints([...r.hints, ...r.wide], r.kinds) : h("p", { className: "quiet" }, "Nothing unusual at the moment."),
        ahead.length ? [h("h2", { className: "group" }, "The next days"), h("div", { className: "scroll" }, h("table", { className: "lands" }, h("thead", {}, h("tr", {}, ["Day", "Rain", "Highest", "Wet-bulb", "Gusts"].map((t, i) => h("th", { className: i ? "r" : "" }, t)))), h("tbody", {}, ahead.map(d => h("tr", {}, h("td", {}, date(d.d)), h("td", { className: "r" }, `${num(d.rain)} mm`), h("td", { className: "r" }, `${num(d.hot)} °C`), h("td", { className: "r" }, d.wet == null ? "–" : `${num(d.wet)} °C`), h("td", { className: "r" }, `${num(d.gust)} km/h`)))))),
          h("p", { className: "origin" }, lab("derived"), " A forecast, Open-Meteo. Wet-bulb: how well sweat still cools. From 28 on, heavy work slows; above 32 it gets dangerous.", r.weather.air?.now ? ` Fine dust now ${num(r.weather.air.now)} µg/m³${r.weather.air.usual ? `, usual this month ${num(r.weather.air.usual)}` : ""}.` : "")] : ""),
      h("section", {}, box, h("dl", { className: "facts" }, h("div", { className: "whole" }, h("dt", {}, "What they do"), h("dd", {}, Object.entries(r.steps).map(([k, n]) => `${r.steps_names[k]} ${n}`).join(", "))), fact("High flood risk", share(r.flood)), fact("Water is scarce", share(r.stress)), r.hot ? fact("Days above 35 °C", `${r.hot[0]} a year now, ${r.hot[2] ?? r.hot[1]} when the world is 2 °C warmer`) : "",
        fact("Nearest port that is counted", r.port ? `${r.port.name}, ${r.port.km} km` : "none near"), r.closed[0] ? fact("Next closure", `${date(r.closed[0].from)}${r.closed[0].long ? ` to ${date(r.closed[0].to)}` : ""}, ${r.closed[0].name}`) : ""))),
    h("div", { className: "halves rise" }, h("section", {}, h("h2", {}, "Who names them"), r.firms.length ? firmList(r.firms, r.n) : "", h("p", { className: "small" }, r.brands.filter(b => !b.ticker).slice(0, 18).map((b, i) => [i ? ", " : "Not listed: ", b.name, h("span", { className: "quiet" }, ` ${b.n}`)]))), h("section", {}, h("h2", {}, "Investors behind them"), r.investors.length ? peopleList(r.investors, Math.max(...r.investors.map(p => p.n))) : h("p", { className: "quiet" }, "No large owner is known yet."))),
    h("section", {}, h("div", { className: "head" }, h("h2", {}, "The places"), h("input", { type: "search", placeholder: "Find a place, an owner or a brand", ariaLabel: "Find a place", oninput: e => { find = e.target.value.trim().toLowerCase(); rows(); } })),
      h("div", { className: "scroll" }, h("table", { className: "lands" }, h("thead", {}, h("tr", {}, ["Place", "Work", "People", "Flood risk", "Days above 35 °C, now → 2 °C", "Named by"].map((t, i) => h("th", { className: i === 2 || i === 4 ? "r" : "" }, t)))), list)), r.places.length > 25 ? h("button", { className: "btn", onclick: e => { all.places = !all.places; e.target.textContent = all.places ? "Show fewer" : `Show all ${r.places.length}`; rows(); } }, all.places ? "Show fewer" : `Show all ${r.places.length}`) : "",
      h("p", { className: "origin" }, lab("reported"), " From your file. Flood risk: WRI Aqueduct. Hot days: Probable Futures."))));
  map = new WorldMap(box, { tip, label: `Map of ${r.name}`, onMark: () => {}, onVehicle: () => {}, onSensor: () => {}, onPin: () => {}, onCable: () => {}, onGauge: () => {}, onForce: () => {}, onFleet: () => {}, onCountry: () => {}, onPlace: x => { if (x.id !== r.id && x.id?.startsWith("region:")) location.hash = go(x.id); }, about: cc => [ctx.place(cc) ?? cc, ""] });
  const marks = data.regions.map(x => ({ ...x })); marks.big = true;
  map.update({ stories: [], countries: {}, names: ctx.meta.countries, selected: r.cc, places: marks });
  map.near(r.lat, r.lon, 9);
}

// --- adding a file ------------------------------------------------------------------------------------------
async function send(file, add, box) {
  if (!file) return;
  const say = text => box.replaceChildren(h("p", { className: "small quiet", ariaLive: "polite" }, text));
  say(`Reading ${file.name}. A large file takes up to a minute.`);
  try {
    const r = await fetch(`/api/plants/file?add=${add ? 1 : 0}`, { method: "POST", headers: { "X-Aheadline": "1", "Content-Type": "text/csv" }, body: file }), d = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(d.error ?? "The file could not be read.");
    const out = Object.entries(d.skipped).filter(([k]) => k !== "twice in the file").map(([k, n]) => `${n} ${k}`).join(", ");
    toast(`${plural(d.read, "place")} read${out ? `, left out: ${out}` : ""}. You have ${d.places} in ${d.regions} regions.`);
    ctx.meta.plants = d.places;
    await api("plants").catch(() => {});
    if (ctx.page === "web") showPlants(ctx, "");
  } catch (e) { box.replaceChildren(h("p", { className: "err small", ariaLive: "polite" }, e.message)); }
}
function picker(add, text) {
  const box = h("div"), input = h("input", { type: "file", accept: ".csv,text/csv", id: "plants-file" + (add ? "-more" : ""), className: "hide", onchange: () => send(input.files[0], add, box) });
  const zone = h("div", { className: "drop", ondragover: e => { e.preventDefault(); zone.classList.add("over"); }, ondragleave: () => zone.classList.remove("over"), ondrop: e => { e.preventDefault(); zone.classList.remove("over"); send(e.dataTransfer.files[0], add, box); } }, input, h("button", { className: "btn" + (add ? "" : " main"), onclick: () => input.click() }, text), h("span", { className: "small quiet" }, "or drop it here"), box);
  return zone;
}
const invitation = () => h("section", { className: "addplaces" }, h("p", { className: "lead" }, "Add the factories, mills, warehouses or shops that matter to you. From then on, Aheadline watches the weather, the air, the ports, the networks and the news around each of them, and shows who stands behind them."),
  picker(false, "Choose a CSV file"), h("h2", { className: "group" }, "Where to get a list"), h("p", {}, "Open Supply Hub knows several hundred thousand factories. Search there for a company, a country or a kind of work, sign in for free, and choose Download, CSV. A free account may download 5,000 places."), h("p", {}, h("a", outside("https://opensupplyhub.org/facilities"), "Open Supply Hub")),
  h("p", {}, "Your own table works too. The first line has to name the columns: ", h("code", {}, "name, lat, lng, country"), ", and if you like ", h("code", {}, "workers, owner, brand, type"), "."),
  h("p", { className: "small quiet" }, "The list stays on this Pi. Contact details in the file are not read, the file itself is not kept, guests do not see your places, and the report for finding errors does not contain them. If you ask the language model on this page, it gets names of regions and numbers, never names of places."));
const manage = () => h("details", { className: "menu up manage" }, h("summary", {}, "Change the list"), h("div", { className: "sheet" }, picker(true, "Add another file"), h("p", { className: "small quiet" }, "What is in both files is replaced by the newer entry."),
  h("button", { className: "btn", onclick: async () => { if (!confirm(`Remove all ${data.n} places? Your file on the computer stays as it is.`)) return; try { await api("plants", { op: "clear" }); ctx.meta.plants = 0; toast("All places were removed."); showPlants(ctx, ""); } catch (e) { toast(e.message); } } }, "Remove all places")));

// --- for other pages ----------------------------------------------------------------------------------------
// The section "Near your places" of a story. It comes a moment later, so that the story itself never waits.
export async function nearStory(context, story, box) {
  if (!context.meta.plants) return;
  let d;
  try { d = await quick("plants"); } catch { return; }
  if (!box.isConnected) return;
  const by = Object.fromEntries(d.regions.map(r => [r.id, r])), near = (d.near[story.id] ?? []).filter(([i]) => by[i]), wide = d.lands.filter(l => l.hints?.some(x => x.story === story.id));
  if (!near.length && !wide.length) return;
  box.replaceChildren(h("h2", { className: "group" }, "Near your places"), near.length ? h("ul", { className: "plainlist" }, near.map(([i, km]) => h("li", {}, h("a", { href: go(i) }, by[i].name), h("span", { className: "quiet" }, ` ${km} km away: ${many(by[i].n)}${by[i].workers ? `, about ${people(by[i].workers)}` : ""}`)))) : h("p", {}, wide.map(l => `${many(l.n)} in ${context.place(l.cc)}`).join(", "), " could feel it."),
    near.length ? h("p", { className: "small quiet" }, "Named by ", d.firms.filter(f => near.some(([i]) => f.regions.includes(i))).slice(0, 6).map((f, n) => [n ? ", " : "", h("a", { href: `#stocks/${f.ticker}` }, f.name)])) : "");
}
// On the page of a company or an investor: what it has to do with your places.
export async function placesOf(context, who, box) {
  if (!context.meta.plants) return;
  let d;
  try { d = await quick("plants"); } catch { return; }
  const f = d.firms.find(x => x.ticker === who.ticker), p = d.investors.find(x => x.name === who.name);
  if (!box.isConnected || !f && !p) return;
  const x = f ?? p, regions = f ? f.regions : [...new Set(p.via.flatMap(v => d.firms.find(y => y.ticker === v.ticker)?.regions ?? []))], loud = d.regions.filter(r => r.level > 1 && regions.includes(r.id));
  box.replaceChildren(h("h2", { className: "group" }, "Your places"), h("p", {}, h("a", { href: go("by:" + encodeURIComponent(f ? f.ticker : "~" + p.name)) }, many(x.n)), ` in ${plural(regions.length, "region")} ${f ? f.owns ? "belong to it or are named by it" : "are named in its lists of suppliers" : "are named by companies it holds"}.`),
    loud.length ? h("p", { className: "small" }, "Something happens at ", loud.slice(0, 5).map((r, i) => [i ? ", " : "", h("a", { href: go(r.id) }, r.name)]), ".") : "");
}
// The strongest signals, for the first page.
export async function placesNow(context, box) {
  let d;
  try { d = await quick("plants"); } catch { return null; }
  if (!box?.isConnected || !d.n) return d;
  const loud = d.regions.filter(r => r.level > 1).slice(0, 6), next = d.closed.find(c => c.long);
  box.replaceChildren(h("div", { className: "head" }, h("h2", {}, "Your places"), h("a", { className: "small quiet", href: go() }, `All ${d.n}`)), loud.length ? h("ul", { className: "spots three" }, loud.map(r => h("li", {}, h("h3", {}, h("a", { href: go(r.id) }, r.name), h("span", { className: "quiet" }, ` ${context.place(r.cc)}, ${many(r.n)}`), h("span", { className: "tag l" + r.level }, WORD[r.level])), h("ul", { className: "hints" }, r.hints.slice(0, 2).map(x => hint({ ...x, kindname: d.kinds[x.kind] }, context.openStory))))))
    : h("p", { className: "quiet" }, "No signal at your places right now.", next ? ` Next long closure: ${context.place(next.cc)}, ${date(next.from)} to ${date(next.to)}.` : ""));
  return d;
}
