// Next 24 hours: what is planned, what will probably grow or fade, and what may follow from it. Every chance is checked a day later.
import { $, h, plural, clock, day, ago, api, impact, lab, pct, quick } from "./kit.js";
import { stage } from "./rising.js";

const DOT = { economy: "Economy", launch: "Space", exchange: "Exchange", news: "Announced in the news" };
const weekday = ts => new Date(ts * 1000).toLocaleDateString("en-GB", { weekday: "short" });
const when = (ts, now) => `${new Date(ts * 1000).getDate() === new Date(now * 1000).getDate() ? "" : weekday(ts) + " "}${clock(ts)}`;
const flag = cc => cc === "EU" ? "Euro area" : null;

// --- the day as a line ------------------------------------------------------------------------------
function line(ctx, d) {
  const narrow = innerWidth <= 760, wide = Math.max(280, ($("#main")?.clientWidth ?? 1000) - (narrow ? 32 : 96)), W = Math.min(1712, wide), x = ts => Math.max(0, Math.min(W, (ts - d.now) / (d.until - d.now) * W)), rows = [];
  const put = (left, width) => { let n = rows.findIndex(end => end + 14 < left); if (n < 0) { n = rows.length; rows.push(0); } rows[n] = left + width; return n; };
  const items = d.plan.filter(p => p.kind !== "exchange" && p.at >= d.now && (p.weight >= 2 || p.kind === "launch")).map(p => {
    if (narrow) return h("div", { className: `date ${p.kind}`, "data-n": 0, "data-left": x(p.at), title: p.title }, h("i"));        // no room for names: they stand in the list below
    const text = `${clock(p.at)} ${p.name}`, width = Math.min(230, text.length * 6.9 + 16), left = x(p.at), turn = left + width > W, n = put(turn ? left - width : left, width);
    return h("div", { className: `date ${p.kind}${turn ? " turn" : ""}${p.weight === 3 ? " main" : ""}`, title: `${p.title}, ${when(p.at, d.now)}`, style: null, "data-n": n, "data-left": left }, h("i"), h("span", {}, h("b", {}, clock(p.at)), " ", p.name));
  });
  const box = h("div", { className: "dayline" }), tall = Math.max(1, narrow ? 1 : rows.length) * 26 + 8, step = W < 560 ? 6 : 3;
  for (const e of items) { e.style.left = e.dataset.left + "px"; e.style.top = e.dataset.n * 26 + "px"; e.style.setProperty("--down", tall - e.dataset.n * 26 - 8 + "px"); }
  const field = h("div", { className: "dates" }, items.length ? items : h("p", { className: "quiet small" }, "No important date is known for the next 24 hours.")), axis = h("div", { className: "axis" }), lanes = h("div", { className: "lanes" });
  field.style.height = tall + "px";
  const next = new Date(d.now * 1000); next.setMinutes(0, 0, 0); next.setHours(next.getHours() + step - next.getHours() % step);      // 00:00, 03:00, 06:00 where you are
  for (let ts = next / 1000; ts < d.until; ts += step * 3600) {
    const t = h("span", { className: new Date(ts * 1000).getHours() === 0 ? "night" : "" }, new Date(ts * 1000).getHours() === 0 ? weekday(ts) + " " + clock(ts) : clock(ts)); t.style.left = x(ts) + "px"; if (x(ts) < W - 40) axis.append(t);
  }
  for (const e of d.exchanges) {
    const from = Math.max(d.now, e.opens), row = h("div", { className: "lane" }); if (from >= d.until) continue;
    const bar = h("div", { className: "session" }, h("span", {}, e.name)); bar.title = `${e.name}: ${e.open ? "open now" : `opens ${when(e.opens, d.now)}`}, closes ${when(e.closes, d.now)}`;
    bar.style.left = x(from) + "px"; bar.style.width = Math.max(4, x(e.closes) - x(from)) + "px"; row.append(bar); lanes.append(row);
  }
  box.append(field, axis, lanes); box.style.width = W + "px";
  const named = narrow ? h("ul", { className: "plainlist small" }, d.plan.filter(p => p.kind !== "exchange" && p.at >= d.now && (p.weight >= 2 || p.kind === "launch")).map(p => h("li", {}, h("b", {}, clock(p.at)), " ", p.name))) : "";
  return h("section", { className: "gap", ariaLabel: "The next 24 hours as a line" }, box, named, h("p", { className: "small quiet keyline" }, h("span", { className: "date economy" }, h("i")), "Economy ", h("span", { className: "date launch" }, h("i")), "Rocket launch ", h("span", { className: "session mini" }), "Stock exchange open. Times are those of this device."));
}

// --- the parts ---------------------------------------------------------------------------------------
const chance = (p, title) => { const bar = h("i"); bar.style.width = p * 100 + "%"; return h("span", { className: "chance", title: title ?? "How likely, from similar cases" }, h("b", {}, `${Math.round(p * 100)}%`), h("span", { className: "gauge" }, bar)); };
const topic = (ctx, t) => h("li", { className: "expect g-" + t.group }, chance(t.shown), h("div", {}, h("p", { className: "facts-line" }, stage(t), h("span", {}, [ctx.place(t.country), t.match ? "in your view" : ""].filter(Boolean).join(", "))),
  h("h3", {}, h("button", { className: "link story-link", onclick: () => ctx.openStory(t.id) }, t.title)), h("p", {}, t.say[0].toUpperCase() + t.say.slice(1) + "."), h("p", { className: "small quiet" }, t.why.join(". ") + ".")));
const arrow = x => h("span", { className: "react" }, x.name, x.way > 0 ? " ↑" : " ↓", x.move != null ? h("span", { className: "quiet" }, ` ${pct(x.move)} so far`) : "");
const market = (ctx, m) => h("li", { className: "expect" }, chance(m.p, "How likely one of these prices moves more than on a usual day"), h("div", {}, h("h3", {}, h("button", { className: "link story-link", onclick: () => ctx.openStory(m.id) }, m.title)),
  h("p", { className: "reacts" }, m.moves.map(arrow)), h("p", { className: "small quiet" }, m.since_close ? "Arose after the last close, so prices have not answered yet." : "Has gained since the last close.")));
const reading = (ctx, r) => h("li", { className: "expect" }, r.p != null ? chance(r.p, "How likely it is still unusual in 24 hours") : h("span", { className: "by" }, r.by), h("div", {}, h("h3", {}, r.title), h("p", { className: "small quiet" }, r.p != null ? (r.p >= .6 ? "Probably still unusual a day later. " : r.p > .4 ? "Open whether it is still unusual a day later. " : "Probably back to normal a day later. ") : "", r.text)));
const knock = (ctx, k) => h("li", { className: "knock" }, h("h3", {}, h("a", { href: `#web/supply/${k.id}` }, k.name), k.level > 2 ? h("span", { className: "tag early" }, "Strong") : ""), k.why.map(w => h("p", { className: "small" }, w.story ? h("button", { className: "link story-link small", onclick: () => ctx.openStory(w.story) }, w.text) : w.text)),
  h("ol", { className: "steps-way" }, k.steps.map(x => h("li", {}, h("a", { href: `#web/supply/${x.id}` }, x.name), h("span", { className: "small quiet" }, x.when)))), k.firms.length ? h("p", { className: "small quiet" }, "Usually affected: ", k.firms.slice(0, 6).map((f, i) => [i ? ", " : "", h("a", { href: `#stocks/${f.ticker}` }, f.name), f.way > 0 && f.by === k.name ? " (sells it)" : ""])) : "");

function proof(d) {
  const share = x => `${Math.round(x * 100)}%`, any = d.checked >= 20;
  return h("section", { className: "group" }, h("h2", {}, "How good were these forecasts?"), h("p", { className: "small quiet lead2" }, "Each chance is written down and checked a day later. They start from first guesses and are corrected with what Aheadline has seen itself" + (d.learned ? `, so far ${d.learned.toLocaleString("en")} notes on how topics went on` : "") + ". If it says 60%, it should come true in about 60 of 100 cases."),
    d.checked ? h("div", { className: "wrap" }, h("table", { className: "tight proof" }, h("thead", {}, h("tr", {}, h("th", {}, "Forecast"), h("th", { className: "num" }, "Checked"), h("th", { className: "num" }, "Said"), h("th", { className: "num" }, "Came true"), h("th", {}, "Better than guessing?"))),
      h("tbody", {}, Object.values(d.skill).filter(k => k.n).map(k => h("tr", {}, h("td", {}, k.name), h("td", { className: "num" }, k.n), h("td", { className: "num" }, share(k.said)), h("td", { className: "num" }, share(k.came)), h("td", {}, k.n < 20 || k.score == null ? h("span", { className: "quiet" }, "Too few cases to tell") : k.score > .05 ? h("span", { className: "ok" }, `Yes, ${Math.round(k.score * 100)}% fewer mistakes`) : h("span", { className: "quiet" }, "Not yet"))))))) : h("p", { className: "note" }, "The first forecasts are checked 24 hours after the start of version 0.9. Until then the chances are first guesses."),
    d.last.length ? h("details", { className: "gap" }, h("summary", {}, `The last ${d.last.length} results`), h("ul", { className: "plainlist" }, d.last.map(x => h("li", { className: "small" }, h("span", { className: x.right ? "ok" : "quiet" }, x.right ? "Came true" : "Did not"), ` ${share(x.p)} ${{ stay: "stays big", grow: "grows", reading: "still unusual", market: "prices move" }[x.kind]}: ${x.title} (${day(x.made)})`)))) : "",
    h("p", { className: "origin" }, lab("estimated"), any ? "" : " Still few cases.", " No advice for buying or selling."));
}

let timer;
export async function showAhead(ctx) {
  let d;
  try { d = await quick("ahead"); } catch (e) { return ctx.failed(e, "ahead"); }
  if (ctx.page !== "ahead") return;
  const list = (name, text, rows, empty) => h("section", {}, h("h2", {}, name), h("p", { className: "small quiet" }, text), rows.length ? h("ul", { className: "expects" }, rows) : h("p", { className: "quiet gap" }, empty));
  $("#main").replaceChildren(h("div", { className: "page wide signals ahead" }, h("h1", {}, "Next 24 hours"), h("p", { className: "lead" }, `From ${weekday(d.now)} ${clock(d.now)} to ${weekday(d.until)} ${clock(d.until)}. What is planned, what will probably go on, and what may follow from it.`),
    d.ai ? h("section", { className: "aibox outlook" }, h("h2", {}, h("span", { className: "ai", title: "Written by the language model. It can be wrong." }, "AI"), "The day ahead"), h("p", {}, d.ai.text), d.ai.points.length ? h("ul", {}, d.ai.points.map(p => h("li", {}, p.topic ? h("button", { className: "link story-link", onclick: () => ctx.openStory(p.topic) }, p.text) : p.text))) : "", h("p", { className: "origin" }, lab("estimated"), ` ${d.ai.model}, ${ago(d.ai.ts)}. The chances below follow fixed rules; the model only words them.`)) : "",
    line(ctx, d),
    h("div", { className: "halves rise group" }, list("Topics", "Which stories will probably grow, stay or fade by tomorrow, and why.", d.topics.map(t => topic(ctx, t)), "Not enough stories yet."),
      h("div", {}, list("Announced for the next hours", "Dates that headlines name. The time of day is often unknown.", d.dates.map(x => h("li", { className: "expect" }, h("span", { className: "by" }, x.at <= d.now + 60 ? `Today` : weekday(x.at)), h("div", {}, h("h3", {}, h("button", { className: "link story-link", onclick: () => ctx.openStory(x.story) }, x.title)), h("p", { className: "small quiet" }, [ctx.place(x.cc), `certainty ${x.certainty}`].filter(Boolean).join(", "))))), "No headline names a date for the next hours."),
        h("div", { className: "group" }), list("What the exchanges have not seen", "Topics that arose or grew since the close, and what this kind of news usually moves. The chance is that a price moves more than on a usual day, not in which direction.", d.markets.map(m => market(ctx, m)), "Nothing important has happened since the last close that usually moves prices."))),
    h("div", { className: "halves rise group" }, list("If it goes on", "Materials under strain now, and what they usually reach later along the supply chain.", d.knock.map(k => knock(ctx, k)), "No material is under clear strain right now."),
      list("Readings and forecasts by models", "Unusual readings that may be over tomorrow, and what weather, river and electricity data already say.", d.readings.map(r => reading(ctx, r)), "Nothing unusual is expected.")),
    d.plan.length ? h("details", { className: "group" }, h("summary", {}, `All ${plural(d.plan.length, "planned date")}`), h("div", { className: "wrap" }, h("table", { className: "tight" }, h("tbody", {}, d.plan.map(p => h("tr", {}, h("td", { className: "nowrap" }, when(p.at, d.now)), h("td", {}, p.title, p.weight === 3 ? h("span", { className: "tag early" }, "Important") : ""), h("td", { className: "small quiet" }, [DOT[p.kind], flag(p.cc) ?? ctx.place(p.cc)].filter(Boolean).join(", ")), h("td", { className: "small quiet" }, p.forecast ? `expected ${p.forecast}, before ${p.previous}` : "")))))),
      h("p", { className: "origin" }, lab("reported"), " Economic calendar by Forex Factory, launches by The Space Devs.")) : "",
    proof(d)));
  clearTimeout(timer);
  if (d.asked && !d.ai) timer = setTimeout(() => ctx.page === "ahead" && !document.hidden && showAhead(ctx), 15000);
}
addEventListener("resize", () => { clearTimeout(timer); const b = $(".dayline"); if (b) timer = setTimeout(() => dispatchEvent(new Event("redraw-ahead")), 400); });
