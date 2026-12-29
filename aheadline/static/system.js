// The System page: does everything work, and if not, why. With a live log and a report to send.
import { $, h, plural, ago, day, clock, size, toast, api, job, link, lab, book, speed } from "./kit.js";
import { drawAccuracy } from "./check.js";

const NAMES = { failing: "Failing", never: "Never worked", silent: "Silent", paused: "Paused", starting: "Starting", working: "Working", off: "Off" };
const HINT = { failing: "worked before, but not now", never: "no useful answer so far", silent: "answers, but nothing new comes", paused: "waits for something", starting: "being tried right now", working: "answers and delivers", off: "switched off" };
let ctx, only = null, level = "all", last = 0, timer, find = "", openRow = null;

// Where nothing is measured, silence means nothing. This table says so.
const AMOUNT = ["none", "thin", "some", "good"];
async function coverage() {
  let c;
  try { c = await api("coverage"); } catch { return; }
  $("#coverage")?.replaceChildren(h("h2", {}, "How evenly the world is covered"), h("p", { className: "lead" }, "What delivered data for each region in the last hours. Where a field is empty, nothing is measured, so a quiet region is not necessarily a calm one."),
    h("div", { className: "wrap" }, h("table", { className: "tight coverage" }, h("thead", {}, h("tr", {}, h("th", {}, "Region"), Object.values(c.channels).map(n => h("th", {}, n)))), h("tbody", {}, c.regions.map(r => h("tr", {}, h("td", {}, h("b", {}, r.name)), Object.keys(c.channels).map(k => h("td", {}, h("span", { className: "cell l" + r.channels[k].level, title: AMOUNT[r.channels[k].level] }, r.channels[k].n || "–")))))))),
    h("p", { className: "small quiet" }, h("span", { className: "cell l0" }, "none"), " ", h("span", { className: "cell l1" }, "thin"), " ", h("span", { className: "cell l2" }, "some"), " ", h("span", { className: "cell l3" }, "good"), ". News outlets count only if their address or feed tells the country, which most .com addresses do not."));
}

export async function showSystem(context) {
  ctx = context;
  let y, f;
  try { [y, f] = await Promise.all([api("system"), api("health")]); } catch (e) { return ctx.failed(e, "system"); }
  if (ctx.page !== "system") return;
  const fact = (name, value, more) => h("div", {}, h("dt", {}, name), h("dd", {}, value, more ? h("small", {}, more) : "")), up = y.up / 3600;
  $("#main").replaceChildren(h("div", { className: "page wide", id: "system" }, h("div", { className: "head" }, h("h1", {}, "System"), h("div", { className: "actions" }, h("button", { className: "btn main", onclick: download }, "Download report"), h("button", { className: "btn", onclick: copy }, "Copy report"), h("button", { className: "btn", onclick: async () => { try { await api("reconnect", {}); toast("Reconnecting all sources"); setTimeout(health, 6000); } catch (e) { toast(e.message); } } }, "Reconnect all"))),
    h("p", { className: "lead" }, "If something does not work, download the report and send it. It holds the state of every source, the errors of the last 7 days and the last lines of the log, but no keys, password, mail address, watchlist or stocks."),
    y.tunnel.on && y.tunnel.state !== "up" ? h("p", { className: "note err" }, `The WireGuard tunnel is not connected. ${y.tunnel.text} `, h("button", { className: "link", onclick: () => dispatchEvent(new CustomEvent("open-settings", { detail: "connection" })) }, "Open the settings of the connection")) : "",
    h("div", { id: "health" }),
    h("section", { className: "group", id: "coverage" }),
    h("section", { className: "group", id: "accuracy" }),
    h("section", { className: "group" }, h("h2", {}, "What the words mean"), h("p", { className: "lead" }, "Every value says where it comes from."), h("ul", { className: "words" }, Object.entries(book.labels).map(([k, text]) => h("li", {}, lab(k), " ", text)))),
    h("div", { className: "head group" }, h("h2", {}, "Log"), h("div", { className: "row" }, h("select", { ariaLabel: "Which lines", onchange: e => { level = e.target.value; last = 0; $("#log").replaceChildren(); log(); } }, h("option", { value: "all", selected: level === "all" }, "Everything"), h("option", { value: "bad", selected: level === "bad" }, "Only problems")), h("span", { className: "small quiet" }, "live"))), h("div", { className: "log", id: "log", tabIndex: 0 }),
    h("h2", { className: "group" }, y.host), h("p", { className: "quiet" }, `${y.model}, Python ${y.python}, Aheadline ${y.version}`),
    h("dl", { className: "facts" }, y.temperature != null ? fact("Processor", `${y.temperature.toFixed(0)} °C`, y.temperature > 80 ? "Too hot, it slows down. Improve the cooling." : `${Math.round(y.load * 100)}% busy`) : fact("Processor", `${Math.round(y.load * 100)}%`, "busy"), fact("Memory free", size(y.memory.free), `of ${size(y.memory.total)}, Aheadline uses ${size(y.memory.own)}`), fact("Disk free", size(y.disk.free), `of ${size(y.disk.total)}`), fact("Database", size(y.database), "see Settings, Storage"), y.speed.n > 5 ? fact("Answers", `${y.speed.middle} ms`, `95 of 100 within ${y.speed.slow} ms`) : "", y.speed.made.length ? fact("New picture", `${y.speed.made[0].seconds} s`, "made in the background, nobody waits for it") : "", fact("Requests today", y.requests.requests.toLocaleString("en"), `to ${plural(y.requests.sites, "site")}${y.requests.refused ? `, ${y.requests.refused} refused` : ""}${y.tunnel.on ? y.tunnel.state === "up" ? ", through your tunnel" : ", the tunnel is not connected" : ""}`), fact("Running for", up < 48 ? `${up.toFixed(up < 10 ? 1 : 0)} h` : `${Math.round(up / 24)} days`))));
  coverage();
  last = 0;
  drawHealth(f); drawAccuracy(ctx, $("#accuracy")); await log();
  clearInterval(timer);
  timer = setInterval(() => { if (ctx.page !== "system") return clearInterval(timer); if (!document.hidden) { log(); if (++ticks % 4 === 0) health(); } }, 4000);
}
let ticks = 0;
async function health() { try { const f = await api("health"); if ($("#health") && !$("#health").contains(document.activeElement?.closest?.(".fix"))) drawHealth(f); } catch { /* next time */ } }

function drawHealth(f) {
  const total = f.parts.filter(p => p.state !== "off").length, bad = f.summary.failing + f.summary.never;
  only ??= bad ? "bad" : f.summary.silent + f.summary.paused ? "rest" : "all";
  const shown = f.parts.filter(p => (only === "all" || (only === "bad" ? ["failing", "never"].includes(p.state) : ["silent", "paused", "starting"].includes(p.state))) && (!find || (p.part + " " + p.source).toLowerCase().includes(find)));
  const tab = (id, name, n) => h("button", { "aria-pressed": only === id, onclick: () => { only = id; drawHealth(f); } }, `${name} (${n})`);
  const typing = document.activeElement?.id === "health-find" ? document.activeElement.selectionStart : null;
  $("#health").replaceChildren(f.offline ? h("p", { className: "note err" }, "Nothing answers at the moment, so the Pi probably has no internet. Check the network before you look at single sources.") : "",
    h("p", { className: "verdict" }, h("b", { className: bad ? "err" : "ok" }, `${f.summary.working} of ${total} work.`), " ", [["failing", "failing"], ["never", "never worked"], ["silent", "silent"], ["paused", "paused"], ["starting", "starting"]].filter(([k]) => f.summary[k]).map(([k, n]) => `${f.summary[k]} ${n}`).join(", ") || "Everything else is fine."),
    h("div", { className: "bar flat" }, h("div", { className: "segments wrapped", role: "group", ariaLabel: "Which sources" }, tab("bad", "Problems", bad), tab("rest", "Waiting or silent", f.summary.silent + f.summary.paused + f.summary.starting), tab("all", "All", f.parts.length)), h("div", { className: "finder" }, h("input", { type: "search", id: "health-find", placeholder: "Find a source", value: find, oninput: e => { find = e.target.value.toLowerCase(); drawHealth(f); } }))),
    shown.length ? h("div", { className: "wrap" }, h("table", { className: "tight health" }, h("thead", {}, h("tr", {}, h("th", {}, "Source"), h("th", {}, "State"), h("th", {}, "What it means"), h("th", { className: "hide-s" }, "Last answer"), h("th", { className: "hide-s" }, "Newest article"), h("th", { className: "num hide-s" }, "In 24 h"), h("th", {}, ""))), h("tbody", {}, shown.map(p => row(p, f))))) : h("p", { className: "quiet pad" }, only === "bad" ? "No source has a problem." : "Nothing here."));
  if (typing != null) { $("#health-find").focus(); $("#health-find").setSelectionRange(typing, typing); }
}

function row(p, f) {
  const id = p.source + "|" + p.part, title = p.part || ctx.nice(p.source), feed = p.type === "rss";
  return h("tr", { className: "st-" + p.state }, h("td", {}, h("b", {}, title), h("p", { className: "small quiet" }, p.part ? ctx.nice(p.source) : p.type)), h("td", {}, h("span", { className: "pill " + p.state, title: HINT[p.state] }, NAMES[p.state]), p.since ? h("p", { className: "small quiet" }, `since ${day(p.since)}, ${clock(p.since)}`) : ""),
    h("td", {}, p.why || "", p.error && p.state !== "working" ? h("p", { className: "small quiet raw" }, p.error) : "", openRow === id ? fixer(p) : ""),
    h("td", { className: "quiet hide-s nowrap2" }, ago(p.last_ok)), h("td", { className: "quiet hide-s nowrap2" }, p.newest ? ago(p.newest) : ""), h("td", { className: "num hide-s" }, feed || p.items ? p.items.toLocaleString("en") : ""),
    h("td", { className: "num" }, h("button", { className: "link small", onclick: () => { openRow = openRow === id ? null : id; drawHealth(f); } }, openRow === id ? "Close" : p.state === "off" ? "Switch on" : "Fix")));
}

function fixer(p) {
  const out = h("div", { className: "small", ariaLive: "polite" }), feed = p.type === "rss";
  const act = async (text, work) => { out.replaceChildren(h("p", { className: "quiet" }, text)); try { await work(); } catch (e) { out.replaceChildren(h("p", { className: "err" }, e.message)); } };
  const change = async (data, done) => { await api("settings", data); toast(done); openRow = null; setTimeout(health, 2500); };
  return h("div", { className: "fix" }, h("div", { className: "actions" },
    p.state === "off" ? h("button", { className: "btn", onclick: () => act("Switching on", () => change({ op: "switch", source: p.source, enabled: true }, `${ctx.nice(p.source)} is on`)) }, "Switch on") : [
      h("button", { className: "btn", onclick: () => act("Testing", async () => { const r = await api("test", feed ? { url: p.url } : { source: p.source }); out.replaceChildren(h("p", { className: r.ok ? "ok" : "err" }, r.ok ? `Works right now: ${r.message}` : `Does not work: ${r.message}`)); }) }, "Test now"),
      feed ? h("button", { className: "btn", onclick: () => act("Looking for feeds of this site, up to a minute", async () => {
        const found = await job("discover", { url: p.url });
        out.replaceChildren(found.length ? h("ul", { className: "found" }, found.map(x => h("li", {}, h("div", {}, h("b", {}, x.title), h("p", { className: "quiet" }, `${plural(x.items, "article")}, newest ${x.newest ? ago(x.newest) : "without a date"}`), h("p", { className: "quiet raw" }, x.url)), h("button", { className: "btn", onclick: () => act("Saving", () => change({ op: "move_feed", source: p.source, name: p.part, url: x.url }, `${p.part} has a new address`)) }, "Use this")))) : h("p", {}, "This site offers no feed that a program can read. Better remove it."));
      }) }, "Find a new address") : "",
      feed ? h("button", { className: "btn", onclick: () => confirm(`Remove ${p.part}?`) && act("Removing", () => change({ op: "drop_feeds", source: p.source, names: [p.part] }, `Removed ${p.part}`)) }, "Remove") : h("button", { className: "btn", onclick: () => act("Switching off", () => change({ op: "switch", source: p.source, enabled: false }, `${ctx.nice(p.source)} is off`)) }, "Switch off")],
    p.url ? link(p.url, "Open the address") : ""), out);
}

async function log() {
  let r;
  try { r = await api("log?after=" + last); } catch { return; }
  const box = $("#log");
  if (!box) return;
  const end = box.scrollHeight - box.scrollTop - box.clientHeight < 40 || !last;
  if (r.last < last) box.replaceChildren();                 // the program was restarted
  last = r.last;
  for (const [, l, text] of r.lines) if (level === "all" || l !== "INFO") box.append(h("div", { className: l === "INFO" ? "" : "bad" }, text));
  while (box.childElementCount > 1500) box.firstChild.remove();
  if (!box.childElementCount) box.append(h("div", { className: "quiet" }, "No problems so far."));
  if (end) box.scrollTop = box.scrollHeight;
}

function download() { const a = h("a", { href: "/api/report?browser=" + encodeURIComponent(speed()), download: "" }); document.body.append(a); a.click(); a.remove(); }
async function copy() {
  try {
    const text = await (await fetch("/api/report?browser=" + encodeURIComponent(speed()))).text();
    if (navigator.clipboard && isSecureContext) await navigator.clipboard.writeText(text);
    else { const t = h("textarea", { value: text }); document.body.append(t); t.select(); const done = document.execCommand("copy"); t.remove(); if (!done) throw new Error(); }
    toast("Report copied. You can paste it now.");
  } catch { toast("Copying did not work here. Use Download report."); }
}
