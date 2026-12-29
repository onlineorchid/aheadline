// Follow the money: who owns whom, who buys whom, and which stocks really move together.
import { $, h, plural, day, ago, api, lab, move, link, outside, quote, pct, quick } from "./kit.js";
import { tabs, WEB_TABS } from "./chains.js";
import { money as price } from "./stocks.js";
import { placesOf } from "./plants.js";

export const MARKET_TABS = [["", "Prices"], ["money", "Follow the money"]];
const FROM = { sec: ["reported", "SEC filing"], wikidata: ["reported", "Wikidata"], starter: ["estimated", "starter list, rounded"] };
const ONE = { "family office": "Family office", family: "Family", person: "Investor", holding: "Holding company", "private equity": "Private equity firm", "venture capital": "Venture capital firm", "hedge fund": "Hedge fund", "asset manager": "Asset manager", "sovereign fund": "State or state fund", "pension fund": "Pension fund", foundation: "Foundation" };
const HOW = { family: "family", state: "state", group: "part of the group", stake: "", parent: "part of the group" };
const go = x => x.ticker ? h("a", { href: `#stocks/${x.ticker}` }, x.name) : h("a", { href: `#stocks/money/${encodeURIComponent(x.id)}` }, x.name);
const share = x => x.share == null ? "" : `${x.share >= 10 ? Math.round(x.share) : x.share}%`;
const bar = x => { const i = h("i"); i.style.width = (x.share ?? 0) + "%"; return h("span", { className: "share" }, i); };
const row = x => h("li", {}, h("span", {}, go(x), h("span", { className: "small quiet" }, [HOW[x.kind], x.since ? `since ${x.since.slice(0, 4)}` : ""].filter(Boolean).map(t => ", " + t).join(""))), bar(x), h("b", {}, share(x)), h("span", { className: "small quiet" }, x.url ? link(x.url, FROM[x.source][1]) : FROM[x.source]?.[1]));

const deal = (ctx, d) => h("li", {}, h("p", { className: "facts-line" }, h("span", { className: "tag" + (d.open ? "" : " early") }, d.open ? "Planned or in talks" : d.sells ? "Sale" : "Reported"), h("span", {}, [d.share ? `${d.share}%` : "", d.amount, ago(d.ts)].filter(Boolean).join(", "))),
  h("h3", {}, h("a", { href: `#stocks/${d.buyer in ctx.meta.names ? d.buyer : "money/" + encodeURIComponent(d.buyer)}` }, d.buyer_name), d.sells ? " sells part of " : d.kind === "stake" ? " and a stake in " : " and ", d.target_name), h("button", { className: "link story-link small", onclick: () => ctx.openStory(d.story) }, d.title));

export async function showMoney(ctx, who) {
  let d;
  try { d = await quick("money" + (who ? "?t=" + encodeURIComponent(who) : "")); } catch (e) { return ctx.failed(e, "stocks"); }
  if (ctx.page !== "stocks") return;
  const find = h("input", { type: "search", placeholder: "Company, for example Inditex", ariaLabel: "Find a company", oninput: e => { clearTimeout(timer); timer = setTimeout(() => suggest(ctx, e.target.value), 300); } });
  const head = h("div", { className: "head" }, h("h1", {}, who ? d.name : "Follow the money"), tabs("stocks", "money", MARKET_TABS)), search = h("div", { className: "firmfind" }, find, h("ul", { id: "found", className: "plainlist" }));
  if (who) {
    const box = h("section", { id: "firm-places" });
    $("#main").replaceChildren(h("div", { className: "page wide signals money" }, head, card(ctx, d), box, search));
    return placesOf(ctx, { ticker: d.ticker, name: d.name }, box);
  }
  $("#main").replaceChildren(h("div", { className: "page wide signals money" }, head, h("p", { className: "lead" }, "Who owns whom, who buys whom, and who has just bought more than five percent of a company."), search,
    h("div", { className: "halves rise group" }, h("section", {}, h("h2", {}, "Deals in the news"), h("p", { className: "small quiet" }, "From headlines of the last 60 days that name a listed company."), d.deals.length ? h("ul", { className: "deals" }, d.deals.slice(0, 24).map(x => deal(ctx, x))) : h("p", { className: "note" }, "No headline about a purchase or a stake yet.")),
      h("section", {}, h("h2", {}, "Large stakes just reported"), h("p", { className: "small quiet" }, "Whoever holds more than 5% of a US-listed company must say so. 13D means the investor wants a say, 13G means not."),
        d.filings.length ? h("ul", { className: "deals" }, d.filings.map(f => h("li", {}, h("p", { className: "facts-line" }, h("span", { className: "tag" + (f.form === "13D" ? " early" : "") }, f.form), h("span", {}, [f.share ? `${f.share}%` : "", ago(f.at)].filter(Boolean).join(", "))), h("h3", {}, f.by, " in ", h("a", { href: `#stocks/${f.ticker}` }, ctx.meta.names[f.ticker] ?? f.ticker)), h("p", { className: "small" }, link(f.url, "Filing"))))) : h("p", { className: "note" }, "None for a company of the list yet."),
        h("h2", { className: "group" }, "Who holds several"), h("p", { className: "small" }, h("a", { href: "#web/investors" }, "All families, family offices and capital firms")), h("ul", { className: "plainlist" }, d.investors.map(x => h("li", {}, h("a", { href: `#stocks/money/${encodeURIComponent(x.id)}` }, x.name), h("span", { className: "quiet" }, `, ${plural(x.listed, "listed company", "listed companies")}`)))),
        h("p", { className: "origin" }, `${d.known.toLocaleString("en")} known stakes. `, lab("reported"), " Wikidata and SEC, renewed every two weeks. ", lab("estimated"), " A starter list of well-known owners with rounded shares fills the gaps.")))));
}

// Families, family offices and capital firms. Slow knowledge, checked once a quarter.
let kind = "", people = null;
export async function showInvestors(ctx) {
  try { people = await quick("investors"); } catch (e) { return ctx.failed(e, "web"); }
  if (ctx.page !== "web") return;
  const checked = people.rows.filter(r => r.checked).length;
  const find = h("input", { type: "search", id: "whofind", placeholder: "Name, person or company, for example Kering", ariaLabel: "Find an investor", oninput: () => list(ctx) });
  $("#main").replaceChildren(h("div", { className: "page wide signals money" }, h("div", { className: "head" }, h("h1", {}, "Investors"), tabs("web", "investors", WEB_TABS)),
    h("p", { className: "lead" }, "Who is behind the money: families, their offices, funds and states, with the large stakes they hold."),
    h("div", { className: "whofind" }, find, h("select", { ariaLabel: "Kind", onchange: e => { kind = e.target.value; list(ctx); } }, [["", "All kinds"], ...Object.entries(people.kinds)].map(([id, name]) => h("option", { value: id, selected: id === kind }, name)))),
    h("div", { id: "who" }), h("p", { className: "origin" }, checked ? `${checked} of ${people.rows.length} checked this quarter. ` : "The first check runs in the hours after the start. ", lab("reported"), " Wikidata and form 13F at the SEC, once a quarter. ", lab("estimated"), " Until then a starter list from general knowledge, rounded.")));
  list(ctx);
}
function list(ctx) {
  const text = $("#whofind").value.trim().toLowerCase(), has = r => [r.name, r.behind, r.about, ctx.place(r.country), ...r.top.map(t => t.name)].join(" ").toLowerCase().includes(text);
  const rows = people.rows.filter(r => (!kind || r.kind === kind) && (!text || has(r))).sort((a, b) => b.news - a.news || a.name.localeCompare(b.name));
  $("#who").replaceChildren(rows.length ? h("ul", { className: "whos" }, rows.map(r => h("li", {}, h("h3", {}, h("a", { href: `#stocks/money/${encodeURIComponent(r.name)}` }, r.name), r.news ? h("span", { className: "tag early" }, `In ${plural(r.news, "story", "stories")} now`) : ""),
    h("p", { className: "small quiet" }, [ONE[r.kind], ctx.place(r.country), r.behind].filter(Boolean).join(", ")), h("p", { className: "small" }, r.about, "."),
    r.top.length ? h("p", { className: "small" }, r.top.map((t, i) => [i ? ", " : "", t.ticker ? h("a", { href: `#stocks/${t.ticker}` }, t.name) : t.name, t.share ? h("span", { className: "quiet" }, ` ${share(t)}`) : ""])) : "",
    r.total ? h("p", { className: "small quiet" }, `American shares worth $${(r.total / 1e9).toFixed(1)} billion at the end of ${quarter(r.period)}`) : ""))) : h("p", { className: "note" }, "Nobody in the list fits. The list holds large owners, not every fund."));
}
const quarter = d => `${["March", "June", "September", "December"][Math.floor((+d.slice(5, 7) - 1) / 3)]} ${d.slice(0, 4)}`;

// The head of an investor's own page: who it is, and the American shares it had to report.
function about(ctx, x, named) {
  const r = x.report;
  return h("section", { className: "whois" }, h("p", { className: "lead" }, [ONE[x.kind], ctx.place(x.country)].filter(Boolean).join(", "), x.behind ? `. Behind it: ${x.behind}` : ""), h("p", {}, x.about, "."),
    h("p", { className: "small quiet" }, "Sources: ", h("a", outside(x.link), x.link.includes("wikipedia.org") ? "Wikipedia" : "its own page"), x.wikidata ? [", ", h("a", outside(x.wikidata), "Wikidata")] : "", r?.url ? [", ", h("a", outside(r.url), "SEC filing")] : "", x.checked ? `. Checked ${day(x.checked)}, next time in about three months.` : ". Not checked yet; the values below are from the starter list."),
    named?.length ? [h("h2", { className: "group" }, "In the news now"), h("ul", { className: "refs" }, named.map(s => h("li", {}, h("button", { className: "link story-link small", onclick: () => ctx.openStory(s.id) }, s.title))))] : "",
    r && !r.none ? [h("h2", { className: "group" }, "Largest American shares"), h("p", { className: "small quiet" }, `${plural(r.count, "company", "companies")} worth $${(r.total / 1e9).toFixed(1)} billion at the end of ${quarter(r.period)}. The list shows only shares traded in the USA, and nothing about bets on falling prices.`),
      h("ul", { className: "stakes" }, r.top.slice(0, 15).map(t => { const i = h("i"); i.style.width = Math.min(100, t.weight * 2.5) + "%"; return h("li", {}, h("span", {}, t.ticker ? h("a", { href: `#stocks/${t.ticker}` }, t.name) : t.name), h("span", { className: "share" }, i), h("b", {}, `${t.weight}%`),
        h("span", { className: "small quiet" }, t.change === "new" ? "new" : t.change == null || Math.abs(t.change) < 1 ? "" : t.change > 0 ? `${t.change}% more shares` : `${-t.change}% fewer shares`)); })), r.gone.length ? h("p", { className: "small" }, h("b", {}, "Sold completely: "), r.gone.join(", ")) : "", h("p", { className: "origin" }, lab("reported"), " Percent of this list, and the change against the quarter before. Form 13F.")] : "");
}

let timer;
async function suggest(ctx, text) {
  if (text.trim().length < 2) return $("#found")?.replaceChildren();
  try { const r = await api("companies?q=" + encodeURIComponent(text)); $("#found")?.replaceChildren(...r.rows.slice(0, 8).map(x => h("li", {}, h("a", { href: `#stocks/${x.ticker}` }, x.name), h("span", { className: "small quiet" }, `, ${[x.sector, ctx.place(x.country)].filter(Boolean).join(", ")}`)))); } catch { /* the page stays as it is */ }
}

function card(ctx, d) {
  const q = d.quote;
  return h("div", { className: "firm" }, d.investor ? about(ctx, d.investor, d.named) : "", d.investor && !d.ticker ? "" : h("p", { className: "lead" }, [d.sector, ctx.place(d.country)].filter(Boolean).join(", "), d.ticker ? [d.sector || d.country ? ", " : "", h("a", outside(quote(d.ticker)), d.ticker)] : ""),
    q ? h("p", { className: "bigprice" }, h("b", {}, price(q)), [["d1", "day"], ["w1", "week"], ["m1", "month"], ["y1", "year"]].map(([k, n]) => h("span", {}, move(q[k]), h("span", { className: "quiet" }, ` ${n}`)))) : "",
    h("div", { className: "halves rise" }, h("section", {}, d.investor && !d.ticker && !d.owners.length ? "" : h("h2", {}, "Who owns it"), d.investor && !d.ticker && !d.owners.length ? "" : d.owners.length ? h("ul", { className: "stakes" }, d.owners.map(row)) : h("p", { className: "quiet" }, "No large owner known. For most listed companies that means: many funds and private investors."),
        h("h2", { className: "group" }, "What it owns"), d.owns.length ? h("ul", { className: "stakes" }, d.owns.map(row)) : h("p", { className: "quiet" }, "No holdings known."), h("p", { className: "origin" }, "Shares can be a year or two old. The label beside each says where it comes from.")),
      h("section", {}, d.together.length ? [h("h2", {}, "Moves together with"), h("p", { className: "small quiet" }, "Measured on daily prices of the last 120 days, with the general market taken out. 100 would be in step. It shows that both react to the same things, not that one moves the other."),
          h("ul", { className: "stakes" }, d.together.map(x => { const i = h("i"); i.style.width = Math.abs(x.r) * 100 + "%"; return h("li", {}, h("span", {}, go({ ticker: x.ticker in ctx.meta.names ? x.ticker : null, id: x.ticker, name: x.name })), h("span", { className: "share" + (x.r < 0 ? " against" : "") }, i), h("b", {}, Math.round(x.r * 100)), h("span", { className: "small quiet" }, x.r < 0 ? "opposite way" : "")); })), h("p", { className: "origin" }, lab("derived"), " From closing prices.")] : d.ticker ? h("p", { className: "quiet" }, "Not enough prices yet to see which stocks move with it.") : "",
        d.chain.length ? [h("h2", { className: "group" }, "Place in the supply chain"), d.chain.map(c => h("div", { className: "gap" }, h("p", {}, h("a", { href: `#web/supply/${c.id}` }, c.name), h("span", { className: "quiet" }, c.way > 0 ? ", sells it" : ", makes or needs it")), c.needs.length ? h("ul", { className: "plainlist small" }, c.needs.map(n => h("li", {}, h("a", { href: `#web/supply/${n.id}` }, n.name), n.about ? h("span", { className: "quiet" }, `: ${n.about}`) : ""))) : ""))] : "",
        d.stories?.length ? [h("h2", { className: "group" }, "In the news"), h("ul", { className: "refs" }, d.stories.map(x => h("li", {}, h("button", { className: "link story-link small", onclick: () => ctx.openStory(x.id) }, x.title))))] : "",
        d.deals.length ? [h("h2", { className: "group" }, "Deals"), h("ul", { className: "deals" }, d.deals.map(x => deal(ctx, x)))] : "")));
}
