// Supply chains: from raw material to product. Which countries make it, what is under strain now, and whom it reaches.
import { $, h, plural, day, ago, api, lab, pct, move, quick } from "./kit.js";
import { s } from "./map.js";

let data, chosen = "", ctx;
export const tabs = (page, now, list) => h("div", { className: "segments pagetabs", role: "group", ariaLabel: "Part of this page" }, list.map(([id, name]) => h("button", { "aria-pressed": id === now, onclick: () => { location.hash = `#${page}${id ? "/" + id : ""}`; } }, name)));
export const WEB_TABS = [["", "Stories"], ["supply", "Supply chains"], ["whatif", "What if"], ["investors", "Investors"], ["places", "Your places"]];

function reach(id, way) {               // everything up or down the chain, with the number of steps
  const by = Object.fromEntries(data.things.map(t => [t.id, t])), out = new Map([[id, 0]]), queue = [id];
  while (queue.length) {
    const at = queue.shift(), next = way === "from" ? Object.keys(by[at].from) : data.things.filter(t => at in t.from).map(t => t.id);
    for (const j of next) if (!out.has(j)) { out.set(j, out.get(at) + 1); queue.push(j); }
  }
  return out;
}

export async function showChains(context, id) {
  ctx = context; chosen = id || "";
  try { data = await quick("supply"); } catch (e) { return ctx.failed(e, "web"); }
  if (ctx.page !== "web") return;
  if (!data.things.some(t => t.id === chosen)) chosen = "";
  const strained = data.things.filter(t => t.strain).sort((a, b) => b.strain.score - a.strain.score);
  $("#main").replaceChildren(h("div", { className: "page wide signals chains" }, h("div", { className: "head" }, h("h1", {}, "Supply chains"), tabs("web", "supply", WEB_TABS)),
    h("p", { className: "lead" }, "What is made from what, from raw material to product. Choose anything to see where it comes from and where it goes. Marked is what stories, ship counts or prices put under strain now."),
    strained.length ? h("p", { className: "row wrapped" }, h("b", {}, "Under strain now:"), strained.slice(0, 10).map(t => h("button", { className: "chip strain s" + t.strain.level, onclick: () => pick(t.id) }, t.name))) : h("p", { className: "note" }, "Nothing is under clear strain right now."),
    h("div", { className: "chainbox" }, h("div", { className: "flow", id: "flow" }), h("aside", { id: "thing", className: "thing" }))));
  draw();
}
const pick = id => { chosen = chosen === id ? "" : id; history.replaceState(null, "", "#web/supply" + (chosen ? "/" + chosen : "")); draw(); };

function draw() {
  const box = $("#flow"); if (!box) return;
  const up = chosen ? reach(chosen, "from") : new Map(), down = chosen ? reach(chosen, "to") : new Map(), on = id => !chosen || up.has(id) || down.has(id), kinds = Object.entries(data.kinds);
  const button = t => { const b = h("button", { className: "part" + (t.strain ? " s" + t.strain.level : t.later ? " later" : "") + (t.id === chosen ? " chosen" : "") + (on(t.id) ? "" : " off"), onclick: () => pick(t.id), "aria-pressed": t.id === chosen, title: t.strain ? "Under strain now" : t.later ? `May feel it later: ${t.later.path.join(", ")}` : "" }, t.name); b.dataset.id = t.id; return b; };
  // With something chosen, what belongs to it moves to the top, so that the lines stay short.
  const order = list => chosen ? [...list].sort((a, b) => on(b.id) - on(a.id)) : [...list].sort((a, b) => (b.strain?.score ?? 0) - (a.strain?.score ?? 0));
  box.replaceChildren(...kinds.map(([k, name]) => h("div", { className: "stagecol" }, h("h2", {}, name), order(data.things.filter(t => t.kind === k)).map(button))));
  requestAnimationFrame(() => lines(box, up, down));
  detail();
}

function lines(box, up, down) {
  box.querySelector("svg")?.remove();
  if (!chosen || innerWidth < 900) return;
  const r = box.getBoundingClientRect(), at = Object.fromEntries([...box.querySelectorAll(".part")].map(b => { const q = b.getBoundingClientRect(); return [b.dataset.id, { l: q.left - r.left, r: q.right - r.left, y: q.top - r.top + q.height / 2 }]; })), svg = s("svg", { class: "links", width: r.width, height: r.height, "aria-hidden": "true" });
  for (const t of data.things) for (const [need, weight] of Object.entries(t.from)) {
    const here = up.has(t.id) && up.has(need) || down.has(t.id) && down.has(need); if (!here) continue;
    const a = at[need], b = at[t.id], same = Math.abs(a.l - b.l) < 4, d = same ? `M${a.r},${a.y}C${a.r + 26},${a.y} ${b.r + 26},${b.y} ${b.r},${b.y}` : `M${a.r},${a.y}C${(a.r + b.l) / 2},${a.y} ${(a.r + b.l) / 2},${b.y} ${b.l},${b.y}`;
    svg.append(s("path", { d, class: up.has(t.id) && up.has(need) ? "up" : "down", "stroke-width": .6 + weight * .8 }));
  }
  box.prepend(svg);
}

function detail() {
  const t = data.things.find(x => x.id === chosen), side = $("#thing");
  if (!t) return side.replaceChildren(h("p", { className: "quiet" }, "Nothing chosen. The widest effects start on the left: a raw material that few countries make and many products need."), h("h2", { className: "group" }, "Made in one place"), h("p", { className: "small quiet" }, "Things for which one country makes more than half of the world's supply."),
    h("ul", { className: "plainlist" }, data.things.filter(x => x.made[0]?.[2] >= 55).sort((a, b) => b.made[0][2] - a.made[0][2]).map(x => h("li", {}, h("button", { className: "link", onclick: () => pick(x.id) }, x.name), h("span", { className: "quiet" }, `, ${x.made[0][1]} ${x.made[0][2]}%`)))), h("p", { className: "origin" }, lab("reported"), " US Geological Survey, Our World in Data, USDA, FAO, WTO. ", lab("estimated"), " where marked as own estimate."));
  const by = Object.fromEntries(data.things.map(x => [x.id, x])), name = id => h("button", { className: "link", onclick: () => pick(id) }, by[id].name), needs = Object.entries(t.from).sort((a, b) => b[1] - a[1]), goes = data.things.filter(x => t.id in x.from), readings = t.strain?.why.filter(w => !w.story) ?? [], now = h("section", { id: "matters" }, h("h3", {}, "What matters for it now"), h("p", { className: "quiet small" }, "Loading"));
  const top = Math.max(1, ...t.made.map(m => m[2])), join = l => l.map((x, i) => [i ? ", " : "", x]);
  side.replaceChildren(h("h2", {}, t.name), t.strain ? h("div", { className: "note strain s" + t.strain.level }, h("b", {}, ["", "Slight strain", "Under strain", "Strong strain"][t.strain.level]), readings.length ? h("ul", {}, readings.map(w => h("li", {}, h("span", { className: "small" }, w.text)))) : "") : t.later ? h("p", { className: "note" }, h("b", {}, "May feel it later. "), t.later.path.join(" → ")) : "", now,
    t.made.length ? h("section", {}, h("h3", {}, "Who makes it"), h("ul", { className: "makers" }, t.made.slice(0, 8).map(([cc, land, share]) => { const bar = h("i"); bar.style.width = share / top * 100 + "%"; return h("li", {}, h("span", {}, land), h("span", { className: "share" }, bar), h("b", {}, `${share}%`)); })), h("p", { className: "origin" }, lab(t.src.includes("estimate") ? "estimated" : "reported"), ` ${t.src}.${/^(USGS|Our)/.test(t.src) ? " Countries below 4% are left out." : ""}`)) : "",
    t.quote ? h("p", { className: "gap" }, h("b", {}, t.name_price), " ", move(t.quote.d1), h("span", { className: "quiet" }, " day, "), move(t.quote.w1), h("span", { className: "quiet" }, " week")) : "",
    needs.length ? h("section", {}, h("h3", {}, "Made from"), h("p", {}, join(needs.map(([i]) => name(i))))) : "", goes.length ? h("section", {}, h("h3", {}, "Goes into"), h("p", {}, join(goes.map(x => name(x.id))))) : "",
    t.firms.length ? h("section", {}, h("h3", {}, "Listed companies"), h("ul", { className: "plainlist" }, t.firms.map(f => h("li", {}, h("a", { href: `#stocks/${f.ticker}` }, f.name), h("span", { className: "small quiet" }, f.way > 0 ? ", earns more when it is scarce" : f.way < 0 ? `, pays more${f.by !== t.name ? ` (${f.by.toLowerCase()})` : ""}` : ", works with it"), f.quote ? [" ", move(f.quote.d1)] : ""))), h("p", { className: "origin" }, lab("estimated"), " What is typical, not a forecast.")) : "",
    t.routes.length ? h("section", {}, h("h3", {}, "Sea routes it needs"), h("ul", { className: "plainlist" }, t.routes.map(([way, share]) => h("li", {}, way, h("span", { className: "quiet" }, ` ${share}% of the world's trade`)))), h("p", { className: "origin" }, lab(/estimate/.test(t.routes_src) ? "estimated" : "reported"), ` ${t.routes_src}`)) : "");
  matters(t, now, name);
}

// The stories that reach this material or product, also from far up the chain, with the way they take.
async function matters(t, box, name) {
  let r;
  try { r = await quick("supply/" + t.id); } catch (e) { if (box.isConnected) box.replaceChildren(h("h3", {}, "What matters for it now"), h("p", { className: "small quiet" }, e.message)); return; }
  if (!box.isConnected || chosen !== t.id) return;
  const word = x => x >= .4 ? "strong" : x >= .18 ? "clear" : "slight";
  box.replaceChildren(h("h3", {}, "What matters for it now"), r.now.length ? h("ol", { className: "matters" }, r.now.map(x => {
    const bar = h("i"); bar.style.width = Math.min(100, x.strong * 160) + "%";
    return h("li", {}, h("span", { className: "strength " + word(x.strong), title: `${word(x.strong)} effect` }, bar), h("div", {}, h("button", { className: "link story-link small", onclick: () => ctx.openStory(x.id) }, x.title),
      x.path.length > 1 ? h("p", { className: "small way" }, x.path.slice(0, -1).map((p, i) => [i ? " → " : "through ", name(p.id)])) : "",
      h("p", { className: "small quiet" }, `${x.why}. ${x.eases ? "This would ease things. " : ""}${plural(x.outlets, "outlet")}, ${ago(x.last)}${x.more ? `, and ${x.more} more like it` : ""}`)));
  })) : h("p", { className: "small quiet" }, "No story of the last three days reaches it."), h("p", { className: "origin" }, lab("estimated"), " Strength: how much of the supply is hit, how big and certain the story is, and how many steps lie between."));
}
addEventListener("resize", () => { if ($("#flow") && data) draw(); });
