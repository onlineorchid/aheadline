// The Rising page: topics that gain faster than before, with the evidence for each, and the hints that are not in the headlines yet.
import { $, h, plural, clock, ago, api, impact, lab } from "./kit.js";
import { s } from "./map.js";
import { lookItem } from "./talk.js";
import { signCard } from "./web.js";
import { measured, discussed, drawRecord } from "./signals.js";

export const STAGE = { new: ["New", "Reported for only a few hours"], rising: ["Rising", "Gains faster than before"], steady: ["At its height", "Much reported, but no longer faster than before"], fading: ["Fading", "Fewer outlets join in"] };
export const stage = t => h("span", { className: "stage at-" + t.stage, title: STAGE[t.stage][1] }, STAGE[t.stage][0]);
const REGIONS = 7;
export const breadth = t => `In ${plural(t.outlets, "outlet")}, ${t.regions ? `${t.regions} of ${REGIONS} world regions` : "origin unknown"}`;

// New outlets per hour. The last three hours are what counts as "now".
export function gainBars(bars, w = 190, tall = 44) {
  const top = Math.max(4, ...bars), step = w / bars.length;
  return s("svg", { class: "gain", viewBox: `0 0 ${w} ${tall + 1}`, width: w, height: tall + 1, role: "img", "aria-label": `New outlets per hour over the last 24 hours, now ${Math.round(bars.slice(-3).reduce((a, b) => a + b, 0))} in three hours` },
    s("line", { x1: 0, x2: w, y1: tall + .5, y2: tall + .5 }), ...bars.map((n, i) => n ? s("rect", { class: i >= bars.length - 3 ? "now" : "", x: i * step + 1, width: step - 2, y: tall - Math.max(1.5, n / top * (tall - 2)), height: Math.max(1.5, n / top * (tall - 2)), rx: 1 }) : null).filter(Boolean));
}
const strength = n => h("span", { className: "dots s" + (n > .6 ? 3 : n > .3 ? 2 : 1), title: `Strength ${Math.round(n * 100)} of 100` }, [0, .3, .6].map(k => h("i", { className: n > k ? "on" : "" })));
const pace = t => t.new ? `${plural(t.new, "more outlet")} in 3 hours` + (t.times >= 1.5 && t.expected >= 1 ? `, ${t.times.toFixed(1)} times the pace of the day before` : "") : "No new outlet in 3 hours";

export const riser = (ctx, t, n) => h("li", { className: "riser g-" + t.group }, h("div", { className: "what" }, h("p", { className: "facts-line" }, stage(t), h("span", {}, [ctx.place(t.country), `since ${ago(t.first).replace(" ago", "")}`].filter(Boolean).join(", "))),
    h("h2", {}, h("button", { className: "link story-link", onclick: () => ctx.openStory(t.id) }, t.title)), h("p", { className: "small quiet" }, `${breadth(t)}. `, impact({ score: t.impact, word: "" }, false).firstChild, ` impact, certainty ${t.certainty}`),
    t.wider.length ? h("p", { className: "small" }, h("b", {}, "Just reached: "), t.wider.join(", ")) : ""),
  h("div", { className: "curve" }, gainBars(t.bars), h("p", { className: "small" }, pace(t))),
  h("ul", { className: "channels" }, t.channels.filter(c => c.kind !== "news").map(c => h("li", {}, strength(c.strong), h("b", {}, c.name), h("span", {}, c.text))), t.channels.length < 2 ? h("li", { className: "quiet" }, h("span", {}), h("span", {}), h("span", {}, t.regions > 1 ? "So far only outlets, but from several parts of the world" : "So far only outlets")) : ""));

let left = false;
function noise(ctx, list) {
  const by = new Map();
  for (const x of list) { const k = x.quiet.startsWith("On this list on") ? "On the list again and again" : x.quiet; by.has(k) ? by.get(k).push(x) : by.set(k, [x]); }
  return h("details", { className: "gap leftout", open: left, ontoggle: e => { left = e.target.open; } }, h("summary", {}, `Left out as noise: ${plural(list.length, "search", "searches")}`), h("dl", {}, [...by].sort((a, b) => b[1].length - a[1].length).map(([why, l]) => [h("dt", {}, why, h("span", { className: "quiet" }, ` ${l.length}`)),
    h("dd", { className: "small quiet", dir: "auto" }, l.slice(0, 14).map(x => x.terms[0].term + (x.terms[0].english ? ` (${x.terms[0].english})` : "")).join(", "), l.length > 14 ? " …" : "")])));
}

export function showRising(ctx) {
  const { data } = ctx;
  if (!data) return ctx.refresh(true);
  const looks = data.interest.filter(x => !x.quiet), quiet = data.interest.filter(x => x.quiet), worry = looks.filter(x => x.trouble), alone = looks.filter(x => !x.story && !x.trouble), told = looks.filter(x => x.story && !x.trouble);
  const part = (name, text, list, most) => list.length ? h("div", { className: "worries" }, h("h3", {}, name), h("p", { className: "small quiet" }, text), h("ul", { className: "looks one" }, list.slice(0, most).map(x => lookItem(ctx, x)))) : "";
  $("#main").replaceChildren(h("div", { className: "page wide signals" }, h("h1", {}, "Rising"), h("p", { className: "lead" }, "Topics that gain faster than before. An outlet counts only when it joins in, and the gain is compared with everything written in the same hours. One hint alone is not enough: other hints must agree, or many outlets from several places."),
    h("div", { className: "halves rise" },
      h("section", {}, data.rising.length ? h("ol", { className: "risers" }, data.rising.map((t, n) => riser(ctx, t, n))) : h("p", { className: "note" }, "Nothing gains clearly right now. That is an answer too: what is big has been big for a while."),
        h("p", { className: "origin" }, lab("derived"), " From the time at which each outlet first reported a topic, from searches, Wikipedia, social networks, betting odds, prices and readings.")),
      h("section", { className: "besides" }, data.converging.length ? [h("h2", {}, "Several signs, one place"), h("ul", { className: "signs one" }, data.converging.slice(0, 4).map(x => signCard(ctx, x)))] : "",
        h("h2", { className: data.converging.length ? "group" : "" }, "What people look for"), h("p", { className: "small quiet" }, "Only searches that say something: about a story, about trouble, or in several countries at once. Words like “china” or “news today” are searched everywhere, every day, and are left out."),
        part("Trouble", "People search for power cuts, outages, strikes or recalls when it happens to them, often before anybody reports it.", worry, 6),
        part("Not in your news", "Many people look for this, and none of your stories explains it.", alone, 6), part("About your stories", "What the headlines made people look up.", told, 8),
        looks.length ? "" : h("p", { className: "note" }, quiet.length ? "Nothing that stands out. Right now people look up everyday things, sport and celebrities." : "The first lists come a few minutes after the start."),
        quiet.length ? noise(ctx, quiet) : "", h("p", { className: "origin" }, lab("measured"), " Google Trends in 45 countries, Wikipedia in 17 languages, Bluesky and Mastodon. Shows curiosity, not facts."))),
    h("div", { className: "halves group" }, h("section", {}, h("h2", {}, "Measured and reported"), measured(ctx, data), h("p", { className: "origin" }, "All readings with their usual values are under ", h("a", { href: "#vitals" }, "Vital signs"), ".")),
      h("section", {}, h("h2", {}, "Suddenly discussed"), discussed(ctx, data))), h("div", { id: "record", className: "group" })));
  drawRecord();
}
