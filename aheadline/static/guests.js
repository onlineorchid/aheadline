// Guests, and whose work is inside Aheadline.
import { $, h, plural, day, ago, clock, title, api, toast, outside } from "./kit.js";

const WORD = { open: "good", terms: "", private: "bad", ask: "warn" };
const where = (name, url) => url ? h("a", outside(url), name) : name;

// --- sources and licences --------------------------------------------------------------------------
export async function licences(all = true, nice = t => t) {
  const d = await api("about"), rows = d.sources.filter(s => all || s.on);
  const table = list => h("table", { className: "tight small licences" }, h("tbody", {}, list.map(p => h("tr", {}, h("td", {}, p.what), h("td", {}, where(p.who, p.url)), h("td", { className: "quiet" }, p.licence)))));
  const o = d.owner;
  return [title("Sources and licences", "Whose work is inside Aheadline, and what it may be used for."),
    h("p", { className: "owner" }, `Aheadline is © ${o.since} ${o.name}. It is free for personal and other noncommercial use under the `, where(o.licence, o.url), ". Questions: ", h("a", { href: `mailto:${o.mail}` }, o.mail), " or ", where("LinkedIn", o.profile), "."),
    h("p", { className: "note" }, "Aheadline is made for one person at home. “Private use only” and “Ask first” mean: before others see it, or before money is earned with it, something has to be settled. This is a careful reading of the published terms, not legal advice."),
    h("h2", { className: "group" }, "Sources of data"), h("table", { className: "tight small licences" }, h("thead", {}, h("tr", {}, ["Source", "From", "Terms", "Use"].map(t => h("th", {}, t)))), h("tbody", {}, rows.map(s => h("tr", { className: s.on ? "" : "quiet" }, h("td", {}, nice(s.type)), h("td", {}, where(s.who, s.url)),
      h("td", {}, s.licence, s.note && s.note !== "As above." ? h("p", { className: "quiet" }, s.note) : ""), h("td", { className: "nowrap " + WORD[s.use] }, d.uses[s.use]))))),
    h("h2", { className: "group" }, "In the package"), table(d.parts), h("h2", { className: "group" }, "Loaded only if you switch it on"), table(d.models),
    h("h2", { className: "group" }, "Software"), h("p", { className: "small" }, Object.entries(d.software).map(([n, l], i) => [i ? ", " : "", n, h("span", { className: "quiet" }, ` ${l}`)])), h("p", { className: "origin" }, d.trademarks)];
}
export async function showAbout(ctx) {
  let body;
  try { body = await licences(false, ctx.nice); } catch (e) { return ctx.failed(e, "about"); }
  if (ctx.page === "about") $("#main").replaceChildren(h("div", { className: "page" }, body));
}

// --- guests ------------------------------------------------------------------------------------------
let fresh = null;           // the code is shown once, right after it was made
export async function partGuests(reload) {
  const d = await api("guests"), name = h("input", { type: "text", maxLength: 60, required: true, ariaLabel: "Name" }), days = h("select", { ariaLabel: "How long" }, [[7, "One week"], [30, "30 days"], [90, "90 days"]].map(([v, n]) => h("option", { value: v, selected: v === 30 }, n)));
  const link = code => `${location.origin}/#join/${code}`, now = Date.now() / 1000;
  const code = fresh; fresh = null;
  return [title("Guests", "Let others look, for example to test Aheadline. They can open the pages with news and data and write to you, but change nothing."),
    d.public ? h("p", {}, "This Aheadline can be reached at ", h("b", {}, `https://${d.public}`), ".") : h("p", { className: "note" }, "Only people in your own network or VPN can reach this page. Do not open a port in your router for guests. For testers elsewhere, run a second Aheadline on a small rented server; docs/guests.md in the folder shows how."),
    h("p", { className: "small quiet" }, "Guests see the pages as you see them, so also which stocks you follow and signals from your watchlist. They do not see settings, briefings, logs, keys, and what they do never starts the language model."),
    code ? h("section", { className: "note invite" }, h("p", {}, h("b", {}, "The invitation is ready."), " This link is shown only now. Whoever has it gets in, so send it to one person only."), h("p", {}, h("code", { className: "breaks" }, link(code))),
      h("button", { className: "btn", onclick: async () => { try { await navigator.clipboard.writeText(link(code)); toast("Copied"); } catch { toast("Please mark the link and copy it"); } } }, "Copy the link")) : "",
    h("form", { className: "form group", onsubmit: async e => { e.preventDefault(); try { fresh = (await api("guests", { op: "invite", name: name.value, days: +days.value })).code; reload(); } catch (x) { toast(x.message); } } }, h("label", {}, "Name", name), h("label", {}, "Valid for", days), h("div", { className: "actions" }, h("button", { className: "btn main" }, "Make an invitation"))),
    d.guests.length ? [h("h2", { className: "group" }, "Invitations"), h("ul", { className: "refs sessions" }, d.guests.map(g => h("li", {}, h("b", {}, g.name), h("span", { className: "small quiet" }, g.until < now ? ` ended ${day(g.until)} ` : ` until ${day(g.until)}, ${g.seen ? `last here ${ago(g.seen)}` : "not used yet"} `), h("button", { className: "link small", onclick: async () => { if (!confirm(`Remove ${g.name}? They are signed out at once.`)) return; try { await api("guests", { op: "remove", id: g.id }); reload(); } catch (x) { toast(x.message); } } }, "Remove"))))] : "",
    h("h2", { className: "group" }, "What they wrote"), d.feedback.length ? h("ul", { className: "refs" }, d.feedback.map(f => h("li", {}, h("p", { className: "small quiet" }, `${f.who}, ${day(f.ts)} ${clock(f.ts)}${f.page ? `, on ${f.page}` : ""}`), h("p", {}, f.text)))) : h("p", { className: "quiet" }, "Nothing yet."),
    h("h2", { className: "group" }, "What sharing means for the sources"), d.private.length ? h("p", {}, `${plural(d.private.length, "source is", "sources are")} only for private use: ${d.private.map(n => n.replaceAll("_", " ")).join(", ")}. `, d.shared || d.public ? "They are paused, because this page is shared." : "Before testers outside your household look at them, set “shared: true” under web in the settings file. They are paused then.") : h("p", {}, "None of the sources in use is restricted to private use.")];
}

// The field that guests use to write to the person who invited them.
export function feedbackButton(page) {
  const box = h("div", { className: "sheet" }), text = h("textarea", { rows: 5, maxLength: 2000, ariaLabel: "Your message", placeholder: "What works, what does not, what is missing?" });
  const menu = h("details", { className: "menu", id: "feedback" }, h("summary", {}, "Feedback"), box);
  box.append(h("form", { onsubmit: async e => { e.preventDefault(); try { await api("feedback", { text: text.value, page: page() }); text.value = ""; menu.open = false; toast("Thank you, it has arrived"); } catch (x) { toast(x.message); } } }, text, h("div", { className: "actions" }, h("button", { className: "btn main" }, "Send"))));
  return menu;
}
