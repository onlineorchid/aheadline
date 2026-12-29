// The board of the view Cyber & Tech: which big services work, which security holes attackers use, whom the gangs name.
import { h, plural, ago, day, clock, link, lab, outside, quote } from "./kit.js";

const STATE = { 0: ["No problem reported", "fine"], 1: ["Minor problem", "minor"], 2: ["Disruption", "major"], 3: ["Large outage", "major"] };
const since = ts => !ts ? "" : Date.now() / 1000 - ts < 72000 ? `since ${clock(ts)}` : `since ${day(ts)}`;

function service(x) {
  const [word, cls] = x.level == null ? ["No answer", "none"] : STATE[x.level], open = x.open.filter(o => o.level), old = x.open.filter(o => o.old);
  const lasting = !open.length && old.length;
  return h("li", { className: "service " + (lasting ? "lasting" : cls) }, h("a", { ...outside(x.url), title: `${x.name}: ${lasting ? "lasting limitation" : word}` }, h("i", { "aria-hidden": "true" }), h("b", {}, x.name)),
    open.length ? h("p", {}, open[0].title, h("span", { className: "quiet" }, ` ${[open[0].where, since(open[0].since)].filter(Boolean).join(", ")}${open.length > 1 ? `, and ${open.length - 1} more` : ""}`)) : lasting ? h("p", { className: "quiet" }, `${old[0].title}${old[0].where ? `, ${old[0].where}` : ""}, ${since(old[0].since)}`) : x.level == null ? h("p", { className: "quiet" }, "No answer from its status page") : "",
    x.news ? signsOf(x.news) : "");
}

// What speaks for an outage: a measurement, headlines, searches. Two that agree say much more than one.
let ctx_;
const signsOf = x => [
  x.measured ? h("p", {}, `About ${x.measured.depth}% of the network out of reach, `, h("span", { className: "quiet" }, `${x.measured.until ? `${clock(x.measured.since)} to ${clock(x.measured.until)}, now back` : since(x.measured.since)}. ${x.measured.sensors.length > 1 ? "Two kinds of measurement agree" : "Only one kind of measurement sees it"}`)) : "",
  x.stories.map(s => h("p", {}, h("button", { className: "link story-link", onclick: () => ctx_.openStory(s.id) }, s.title), h("span", { className: "quiet" }, ` ${plural(s.outlets, "outlet")}, ${ago(s.first)}${s.over ? ", reported as over" : ""}`))),
  x.searches ? h("p", { className: "quiet" }, `People search for “${x.searches.term}”${x.searches.n ? `, ${x.searches.n.toLocaleString("en")} or more` : ""}`) : ""];
const watched = x => h("li", { className: "service " + STATE[x.level][1] }, h("span", {}, h("i", { "aria-hidden": "true" }), h("b", {}, x.name), h("span", { className: "small quiet" }, ` ${[x.country ? ctx_.place(x.country) : "", x.group].filter(Boolean).join(", ")}`)), signsOf(x));

export function outages(ctx, c) {
  ctx_ = ctx;
  const troubled = x => x.level || x.news?.level || x.open.some(o => o.old), bad = c.services.filter(troubled), fine = c.services.filter(x => !troubled(x)), sure = c.loud.filter(x => x.level), over = c.loud.filter(x => !x.level);
  const groups = [...new Set(["Cloud", "Security", "Work", "Shops and payments", "Developers", "AI", "Social, media, games", "Telecom", ...Object.keys(c.calm)])];
  const all = [...bad.map(x => [Math.max(x.level ?? 0, x.news?.level ?? 0), service(x)]), ...sure.map(x => [x.level, watched(x)])].sort((a, b) => b[0] - a[0]).map(x => x[1]);
  const quiet = g => [...fine.filter(x => x.group === g).map(x => [x.name, x.level != null, x.url]), ...(c.calm[g] ?? []).map(([name, cc, seen]) => [g === "Telecom" && cc && !name.includes(ctx.place(cc) ?? "?") ? `${name}, ${ctx.place(cc)}` : name, seen, ""])];
  if (!c.services.length && !c.loud.length) return h("p", { className: "quiet small" }, "The first answers come a few minutes after the start.");
  return [all.length ? h("ul", { className: "services big" }, all) : h("p", {}, "No sign of a large outage."),
    over.length ? h("p", { className: "small quiet" }, "Over again: ", over.slice(0, 6).map((x, i) => [i ? ", " : "", x.name])) : "",
    groups.map(g => [g, quiet(g)]).filter(([, l]) => l.length).map(([g, l]) => h("details", { className: "calm" }, h("summary", {}, g, h("span", { className: "quiet" }, ` ${l.length} without a sign of trouble`)), h("p", { className: "small" }, l.sort((a, b) => a[0].localeCompare(b[0])).map(([name, seen, url], i) => [i ? ", " : "", url ? h("a", outside(url), name) : h("span", { className: seen ? "" : "quiet", title: seen ? "" : "Watched only through headlines and searches" }, name)])))),
    h("p", { className: "origin" }, lab("reported"), " Status pages and headlines. ", lab("measured"), " Networks of operators, seen from outside by ", h("a", outside("https://ioda.inetintel.cc.gatech.edu"), "IODA, Georgia Tech"), ". Many companies admit a problem late; names in grey are watched only through headlines and searches.")];
}

export function cyberBoard(ctx, c) {
  const r = c.ransom;
  return h("div", { className: "cyber" },
    h("div", { className: "outages" }, h("h3", {}, "Outages"), outages(ctx, c)),
    h("div", {}, h("h3", {}, "Security holes that attackers use"), c.holes.length ? [h("ul", { className: "holes" }, c.holes.slice(0, 7).map(x => h("li", {}, h("div", {}, link(x.url, `${x.maker} ${x.product}`), x.ransom ? h("span", { className: "flag" }, "used for ransomware") : "", h("p", { className: "small quiet" }, x.text.length > 130 ? x.text.slice(0, x.text.lastIndexOf(" ", 130)) + "…" : x.text)), h("span", { className: "small quiet nowrap" }, day(x.ts))))),
      h("p", { className: "origin" }, lab("reported"), ` CISA, the US cyber agency. ${plural(c.holes.length, "new entry", "new entries")} in three weeks. If you use one of these, update it.`)] : h("p", { className: "quiet small" }, "No new entry in the last three weeks, or the list has not been read yet.")),
    h("div", {}, h("h3", {}, "Claims by ransomware gangs"), r ? [h("p", {}, h("b", {}, plural(r.week, "organisation")), ` named in seven days${r.usual ? `, usual are ${r.usual}` : ""}.`),
      r.sectors.length ? h("ul", { className: "bars-list" }, r.sectors.slice(0, 5).map(x => { const b = h("i", {}); b.style.width = `${Math.max(3, 100 * x.n / r.sectors[0].n)}%`; return h("li", {}, h("span", {}, x.name), h("span", { className: "track" }, b), h("span", { className: "num" }, x.n)); })) : "",
      r.victims.length ? [h("p", { className: "small quiet gap" }, "Known companies and retail among them:"), h("ul", { className: "plainlist small" }, r.victims.slice(0, 7).map(v => h("li", {}, link(v.url, v.company || v.name), v.ticker ? [" ", h("a", { className: "chip", ...outside(quote(v.ticker)) }, v.ticker)] : "", h("span", { className: "quiet" }, ` ${[ctx.place(v.country), v.sector, `by ${v.gang}`, ago(v.ts)].filter(Boolean).join(", ")}`))))] : "",
      h("p", { className: "origin" }, lab("reported"), " Claims of criminals, not confirmed. Source: ", h("a", outside("https://www.ransomware.live"), "Ransomware.live"))] : h("p", { className: "quiet small" }, "Not read yet.")));
}
