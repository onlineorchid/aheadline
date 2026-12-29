// Memory and imagination: what followed when something like this happened before, and what would follow if something dropped out.
import { $, h, plural, day, api, lab, move, pct, ago, quick } from "./kit.js";
import { s } from "./map.js";
import { tabs, WEB_TABS } from "./chains.js";

const when = date => new Date(date + "T12:00:00Z").toLocaleDateString("en-GB", { month: "short", year: "numeric" });

// One dot per case, the band shows what is ordinary for this price in the same time.
function dots(x) {
  const W = 230, most = Math.max(...x.all.map(Math.abs), 2 * x.usual) * 1.08, at = v => W / 2 + v / most * (W / 2 - 6), svg = s("svg", { viewBox: `0 0 ${W} 30`, class: "dots", role: "img", "aria-label": `${x.name}: ${x.all.map(v => pct(v)).join(", ")}` });
  svg.append(s("rect", { x: at(-x.usual), y: 5, width: at(x.usual) - at(-x.usual), height: 20, class: "band" }), s("line", { x1: W / 2, x2: W / 2, y1: 2, y2: 28, class: "zero" }));
  for (const v of x.all) svg.append(s("circle", { cx: at(v), cy: 15, r: 3.6, class: v > 0 ? "up" : "down" }));
  svg.append(s("line", { x1: at(x.median), x2: at(x.median), y1: 3, y2: 27, class: "middle" }));
  return svg;
}

const pattern = x => h("li", {}, h("p", {}, h("b", {}, x.name), ` ${x.median > 0 ? "higher" : "lower"} ${x.text} in ${Math.round(Math.max(x.up, 1 - x.up) * x.n)} of ${x.n} cases, middle value `, move(x.median)), dots(x),
  h("p", { className: "small quiet" }, `In any other ${{ d1: "day", w1: "week", m1: "month" }[x.when]} it rises ${Math.round(x.usual_up * 100)} times in 100. The band shows an ordinary move.`));

function followed(b) {
  if (b.followed.length) return [h("ul", { className: "patterns" }, b.followed.map(pattern)), h("p", { className: "origin" }, lab("measured"), " Closing prices, from the last one before each case. Famous cases became famous because they had consequences, so an ordinary one moves less. This is no advice.")];
  return h("p", { className: "small quiet" }, !b.history ? "The price history is still being loaded. It takes about an hour after the first start." : b.cases.length < b.least ? `With fewer than ${b.least} cases, prices prove nothing.` : b.tested ? `No clear pattern: none of ${plural(b.tested, "price")} moved in one direction more often than chance would explain.` : "Not enough prices from that time.");
}

const caseItem = (c, ctx) => h("li", {}, h("time", { className: "small quiet" }, when(c.date)), h("div", {}, h("span", {}, c.title), h("p", { className: "small quiet" }, [...c.why, ...c.places.slice(0, 3).map(p => ctx.place(p)).filter(Boolean)].slice(0, 4).join(", "), c.own ? ", added by you" : "")));

// In a story: has something like this happened before?
export function beforeBox(st, ctx) {
  const b = st.seen_before;
  if (!b) return "";
  return h("section", { className: "before" }, h("h2", {}, "Has this happened before?"),
    b.cases.length ? [h("ol", { className: "cases" }, b.cases.slice(0, 4).map(c => caseItem(c, ctx))), b.cases.length > 4 ? h("details", {}, h("summary", { className: "small" }, `${b.cases.length - 4} more`), h("ol", { className: "cases" }, b.cases.slice(4).map(c => caseItem(c, ctx)))) : "", h("h3", {}, "What followed"), followed(b)] : "",
    b.own.length ? [h("h3", {}, "From your own archive"), h("ul", { className: "refs" }, b.own.map(x => h("li", {}, h("button", { className: "link story-link small", onclick: () => ctx.openStory(x.id) }, x.title), h("span", { className: "small quiet" }, ` ${day(x.first)}`))))] : "");
}

// --- what if ----------------------------------------------------------------------------------------------------
let ask, asked = 0;
export async function showWhatIf(ctx, path) {
  let [kind, what, loss] = (path || "").split("/");
  loss = Math.min(100, Math.max(10, +loss || 100));
  if (!["country", "route", "thing"].includes(kind)) kind = what = "";
  try { ask ??= await quick("whatif"); } catch (e) { return ctx.failed(e, "web"); }
  if (ctx.page !== "web") return;
  const option = (k, x, more = "") => h("option", { value: `${k}/${x.id}`, selected: k === kind && x.id === what }, x.name + more), out = h("div", { id: "whatif", ariaLive: "polite" });
  const pick = h("select", { id: "drop", onchange: () => go() }, h("option", { value: "" }, "Choose what drops out"), h("optgroup", { label: "A country" }, ask.countries.map(c => option("country", c, `: ${c.makes.join(", ")}`))), h("optgroup", { label: "A sea route" }, ask.routes.map(r => option("route", r))),
    h("optgroup", { label: "A material or product" }, ask.things.map(t => option("thing", t))));
  const share = h("select", { id: "loss", onchange: () => go() }, [[100, "completely"], [50, "by half"], [25, "by a quarter"]].map(([v, n]) => h("option", { value: v, selected: v === loss }, n)));
  const go = () => { location.hash = pick.value ? `#web/whatif/${pick.value}/${share.value}` : "#web/whatif"; };
  $("#main").replaceChildren(h("div", { className: "page wide signals chains" }, h("div", { className: "head" }, h("h1", {}, "What if"), tabs("web", "whatif", WEB_TABS)),
    h("p", { className: "lead" }, "Take something out of the world economy and see who feels it, step by step. A map of dependencies, no forecast: stocks, substitutes and politics are not in it."),
    h("form", { className: "row wrapped asking", onsubmit: e => e.preventDefault() }, h("label", {}, "What if ", pick), h("label", {}, " fails ", share), h("span", {}, "?")), out));
  if (!kind || !what) return out.replaceChildren(h("p", { className: "quiet" }, "Try one of these:"), h("div", { className: "row wrapped" }, [["country/TW", "Taiwan"], ["route/6", "Strait of Hormuz"], ["thing/rare", "Rare earths"], ["country/BD", "Bangladesh"], ["route/1", "Suez Canal"]].filter(([v]) => [...pick.options].some(o => o.value === v)).map(([v, n]) => h("a", { className: "chip", href: `#web/whatif/${v}/100` }, n))));
  const mine = ++asked;
  out.replaceChildren(h("p", { className: "quiet" }, "Following the chains"));
  let r;
  try { r = await quick(`whatif?kind=${encodeURIComponent(kind)}&what=${encodeURIComponent(what)}&loss=${loss}`); } catch (e) { return ctx.failed(e, "web"); }
  if (mine !== asked || !out.isConnected) return;
  if (!r.first.length) return out.replaceChildren(h("p", { className: "quiet" }, "Nothing in our data depends on it."));
  const strength = v => { const bar = h("i"); bar.style.width = Math.round(v * 100) + "%"; return h("span", { className: "share", title: `Effect ${Math.round(v * 100)} of 100` }, bar); };
  const later = n => r.later.filter(x => n === 1 ? x.steps === 1 : x.steps > 1), step = x => h("li", { className: x.mine ? "mine" : "" }, h("a", { href: `#web/supply/${x.id}` }, x.name), strength(x.score), h("p", { className: "small quiet" }, "Through " + x.path.slice(0, -1).join(" → ") + (x.mine ? ". Matters for your views" : "")));
  out.replaceChildren(h("div", { className: "ripple" },
    h("section", {}, h("h2", {}, "At once"), h("ul", {}, r.first.map(x => h("li", {}, h("a", { href: `#web/supply/${x.id}` }, x.name), strength(x.score), h("p", { className: "small quiet" }, x.gone ? `${x.gone}% of the world's supply missing. ` : `${x.why}. `, x.others.length ? `${x.gone ? "Next largest" : "Largest makers elsewhere"}: ${x.others.join(", ")}` : x.gone && x.gone >= 50 ? "No other large maker in our data" : ""))))),
    h("section", {}, h("h2", {}, "One step later"), later(1).length ? h("ul", {}, later(1).map(step)) : h("p", { className: "quiet small" }, "Nothing notable")),
    h("section", {}, h("h2", {}, "Further down"), later(2).length ? h("ul", {}, later(2).map(step)) : h("p", { className: "quiet small" }, "Nothing notable")),
    h("section", {}, h("h2", {}, "Listed companies"), h("ul", {}, r.firms.map(f => h("li", {}, h("a", { href: `#stocks/${f.ticker}` }, f.name), h("span", { className: "small " + (f.way > 0 ? "ok" : f.way < 0 ? "err" : "quiet") }, f.way > 0 ? "sells it, may earn more" : f.way < -1 ? "sits there, hit first" : f.way < 0 ? "needs it, pays more" : "works with it"), h("p", { className: "small quiet" }, f.by, f.w1 != null ? [", this week ", move(f.w1)] : "")))))),
    h("p", { className: "origin" }, lab("estimated"), " Who makes how much is reported (US Geological Survey, Our World in Data, FAO). How much of a shortage each step passes on is an estimate, and a blocked sea route delays more than it stops."),
    h("div", { className: "halves gap" }, h("section", { className: "before" }, h("h2", {}, "When it really happened"), r.before.cases.length ? [h("ol", { className: "cases" }, r.before.cases.map(c => caseItem(c, ctx))), h("h3", {}, "What followed"), followed(r.before)] : h("p", { className: "quiet" }, "No similar case in our list.")),
      h("section", {}, h("h2", {}, "In the news now"), r.now.length ? h("ul", { className: "refs" }, r.now.map(x => h("li", {}, h("button", { className: "link story-link", onclick: () => ctx.openStory(x.id) }, x.title), h("span", { className: "small quiet" }, ` ${plural(x.outlets, "outlet")}`)))) : h("p", { className: "quiet" }, "No story of the last three days touches this."))));
}

// --- the model for meaning, in the settings ------------------------------------------------------------------------
export async function meaningBox(reload, { job, toast }) {
  const y = await api("meaning"), busy = y.progress != null, button = h("button", { className: "btn main", disabled: !y.available || busy }, y.installed ? "Switch on" : "Install and switch on, 135 MB");
  button.onclick = async () => {
    button.disabled = true; button.textContent = "Starting";
    const watch = setInterval(async () => { try { const n = await api("meaning"); if (n.progress != null) button.textContent = `Downloading, ${Math.round(n.progress * 100)}%`; } catch { /* asks again */ } }, 2500);
    try { await job("meaning", { on: true }); toast("Switched on. The first round starts within minutes."); } catch (e) { toast(e.message); } finally { clearInterval(watch); reload(); }
  };
  return h("section", { className: "group meaning" }, h("h2", {}, "Understand the meaning, in 100 languages"),
    h("p", {}, "A small language model (a transformer) that runs only here. Headlines in languages without a translation find the story they belong to, so you see how far a story has spread. It also finds similar stories in your archive, and the search understands other words for the same thing."),
    h("p", { className: "small quiet" }, "Tested on 1,048 translated headlines: where it was sure enough to join one to a story, 99 of 100 were right. It leaves the rest alone, above all from Chinese and Japanese. It needs about 350 MB of memory for some minutes in every ten."),
    y.available ? "" : h("p", { className: "note" }, "The packages for it are missing. On the Pi, run: ", h("code", {}, "cd ~/aheadline && .venv/bin/python -m pip install -r requirements-meaning.txt && sudo systemctl restart aheadline")),
    y.on && y.installed ? [h("p", {}, h("span", { className: "ok" }, "On. "), y.last ? `${plural(y.joined, "foreign headline")} of ${y.asked.toLocaleString("en")} joined a story since the start. Last round ${ago(y.last)}, it took ${Math.round(y.seconds)} seconds.` : "The first round is still to come."), y.error ? h("p", { className: "err small" }, y.error) : "",
      h("div", { className: "actions" }, h("button", { className: "btn", onclick: async () => { try { await job("meaning", { on: false }); toast("Switched off"); } catch (e) { toast(e.message); } reload(); } }, "Switch off"), h("button", { className: "btn", onclick: async () => { if (!confirm("Remove the model from the disk?")) return; try { await job("meaning", { on: false, remove: true }); toast("Removed"); } catch (e) { toast(e.message); } reload(); } }, "Remove"))]
      : h("div", { className: "actions" }, button));
}

// --- where you are signed in, and encryption ---------------------------------------------------------------------
export async function doorBox(reload, toast) {
  const y = await api("sessions");
  const secure = h("button", { className: "btn", onclick: async () => {
    if (!y.https && !confirm("The browser will warn you once, because the certificate comes from your Pi and not from a public office. Compare the fingerprint and accept it. Go on?")) return;
    try { const r = await api("settings", { op: "https", on: !y.https }); toast("One moment"); setTimeout(() => { location.href = `${y.https ? "http" : "https"}://${location.hostname}:${r.port}/`; }, 2500); } catch (e) { toast(e.message); }
  } }, y.https ? "Switch encryption off" : "Switch encryption on");
  return [h("section", { className: "group" }, h("h2", {}, "Where you are signed in"), h("ul", { className: "refs sessions" }, y.sessions.map(x => h("li", {}, h("span", {}, h("b", {}, x.device), x.mine ? ", this browser" : ""), h("span", { className: "small quiet" }, ` since ${day(x.begin)}, last seen ${ago(x.seen)} `), x.mine ? "" : h("button", { className: "link small", onclick: async () => { try { await api("sessions/end", { id: x.id }); toast("Signed out"); reload(); } catch (e) { toast(e.message); } } }, "Sign out")))),
    y.sessions.length > 1 ? h("div", { className: "actions" }, h("button", { className: "btn", onclick: async () => { try { await api("sessions/end", {}); toast("All other browsers are signed out"); reload(); } catch (e) { toast(e.message); } } }, "Sign out everywhere else")) : ""),
  h("section", { className: "group" }, h("h2", {}, "Encrypted connection"), h("p", {}, y.https ? "On. Nobody in your network can read along." : "Off. In your home network the password travels in plain text, so somebody in the same network could read it. That is common for devices at home, but it can be better."),
    y.mark ? h("p", { className: "small" }, "Fingerprint of the certificate (SHA-256): ", h("code", { className: "breaks" }, y.mark)) : "", h("div", { className: "actions" }, secure))];
}
