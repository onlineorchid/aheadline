// The Stocks page: prices, how they changed, and what the news means for a company.
import { tabs } from "./chains.js";
import { MARKET_TABS } from "./money.js";
import { $, h, plural, day, clock, ago, outside, quote, toast, api, move, pct, origin, lab } from "./kit.js";

let ctx, onlyNamed = null, sort = null;
const SIGN = { USD: "$", EUR: "€", GBP: "£", JPY: "¥", CNY: "CN¥", HKD: "HK$", AUD: "A$", CAD: "C$", CHF: "CHF ", INR: "₹", KRW: "₩" };
export const money = q => `${SIGN[q.currency] ?? q.currency + " "}${q.price.toLocaleString("en", { minimumFractionDigits: q.price < 1000 ? 2 : 0, maximumFractionDigits: q.price < 1000 ? 2 : 0 })}`;
const TIMES = [["d1", "1 day", "Since the previous close"], ["w1", "7 days", ""], ["m1", "1 month", ""], ["m6", "6 months", ""], ["y1", "1 year", ""]];
const WIND = { for: ["Tailwind", "ok"], against: ["Headwind", "err"], open: ["Open", "quiet"] };

export function showStocks(context) {
  ctx = context;
  const { data } = ctx;
  if (!data) return ctx.refresh(true);
  onlyNamed ??= ctx.keep.get("onlyNamed", false);
  let rows = data.stocks.filter(x => x.top || !onlyNamed || x.named);
  if (sort) {
    const value = { price: x => x.quote?.price, impact: x => (x.impact.wind === "against" ? -1 : x.impact.wind === "for" ? 1 : 0) * x.impact.strength, named: x => x.named, name: x => x.name }[sort.by] ?? (x => x.quote?.[sort.by]);
    const gap = x => value(x) == null;
    rows = [...rows].sort((a, b) => gap(a) - gap(b) || (gap(a) ? 0 : sort.up * (sort.by === "name" ? value(a).localeCompare(value(b)) : value(a) - value(b))));
  }
  const head = (by, name, cls = "num", hint = "") => h("th", { className: cls, "aria-sort": sort?.by === by ? (sort.up > 0 ? "ascending" : "descending") : null }, h("button", { className: "sort", title: hint || `Sort by ${name}`, onclick: () => {
    const first = by === "name" ? 1 : -1;
    sort = sort?.by !== by ? { by, up: first } : sort.up === first ? { by, up: -first } : null;
    showStocks(ctx);
  } }, name, sort?.by === by ? (sort.up > 0 ? " ↑" : " ↓") : ""));
  const priced = data.stocks.filter(x => x.quote).map(x => x.quote.ts), source = priced.length || data.markets.length;
  $("#main").replaceChildren(h("div", { className: "page wide" }, h("div", { className: "head" }, h("h1", {}, data.view ? `Markets and stocks, ${data.view}` : "Markets and stocks"), tabs("stocks", "", MARKET_TABS),
      h("label", { className: "row small" }, h("input", { type: "checkbox", className: "switch", checked: onlyNamed, onchange: e => { onlyNamed = e.target.checked; ctx.keep.set("onlyNamed", onlyNamed); showStocks(ctx); } }), "Only companies named in a story")),
    data.markets.length ? h("dl", { className: "markets" }, data.markets.map(market)) : "",
    h("p", { className: "lead" }, "Companies named in current stories, or touched by a theme such as oil supply. Tailwind and headwind say what this kind of news usually does to a company. That is no forecast and no recommendation.",
      source ? "" : " Prices arrive a few minutes after the start."),
    rows.length ? h("div", { className: "wrap" }, h("table", { className: "stocks" }, h("thead", {}, h("tr", {}, h("th", {}, h("span", { ariaLabel: "Follow" }, "")), head("name", "Company", ""), head("price", "Price"), TIMES.map(([k, n, hint]) => head(k, n, "num" + (k === "m1" || k === "m6" ? " hide-s" : ""), hint)), head("impact", "News effect", "", "Sort by news effect"), h("th", {}, "Why"))),
      h("tbody", {}, rows.map(row)))) : h("p", { className: "quiet" }, "No company found in this time window yet."),
    priced.length ? origin("quotes", Math.max(...priced), "For single stocks there is no free second source to check against, so look at your bank before you act. Tickers open Yahoo Finance") : "",
    h("p", { className: "origin" }, lab("estimated"), " News effect: what this kind of news usually does. ", lab("derived"), " Certainty: how many independent reports there are."),
    h("section", { id: "directory", className: "group" })));
  directory();
}

// Every company Aheadline knows, not only those in the news. Prices are fetched for what is on the screen.
let find = "", sector = "", home = "", at = 0, timer, asked = 0;
async function directory(quiet) {
  const box = $("#directory"), mine = ++asked;
  if (!box) return;
  if (!box.childElementCount) box.replaceChildren(h("h2", {}, "All companies"), h("p", { className: "small quiet" }, "Aheadline looks for all of these in the headlines. The table above shows only those that are in the news or that you follow."),
    h("div", { className: "row wrapped" }, h("input", { type: "search", id: "dir-find", value: find, placeholder: "Name, ticker or industry", ariaLabel: "Find a company", oninput: e => { find = e.target.value; at = 0; clearTimeout(timer); timer = setTimeout(directory, 250); } }), h("select", { id: "dir-sector", ariaLabel: "Industry", onchange: e => { sector = e.target.value; at = 0; directory(); } }), h("select", { id: "dir-home", ariaLabel: "Country", onchange: e => { home = e.target.value; at = 0; directory(); } })), h("div", { id: "dir-rows" }));
  let r;
  try { r = await api(`companies?q=${encodeURIComponent(find)}&sector=${encodeURIComponent(sector)}&country=${home}&at=${at}`); } catch (e) { return quiet ? 0 : $("#dir-rows")?.replaceChildren(h("p", { className: "err" }, e.message)); }
  if (mine !== asked || !$("#dir-rows")) return;
  if (!$("#dir-sector").childElementCount) { $("#dir-sector").replaceChildren(h("option", { value: "" }, "Every industry"), ...r.sectors.map(x => h("option", { value: x }, x))); $("#dir-home").replaceChildren(h("option", { value: "" }, "Every country"), ...r.countries.map(x => [x, ctx.place(x) ?? x]).sort((a, b) => a[1].localeCompare(b[1])).map(([x, n]) => h("option", { value: x }, n))); $("#dir-sector").value = sector; $("#dir-home").value = home; }
  const news = Object.fromEntries((ctx.data?.stocks ?? []).map(x => [x.ticker, x]));
  $("#dir-rows").replaceChildren(h("p", { className: "small quiet" }, r.total ? `${at + 1} to ${Math.min(at + 50, r.total)} of ${plural(r.total, "company", "companies")}${r.total < r.all ? `, ${r.all.toLocaleString("en")} in all` : ""}` : "Nothing found. You can add companies in Settings files, under stocks: extra."),
    r.rows.length ? h("div", { className: "wrap" }, h("table", { className: "stocks tight" }, h("thead", {}, h("tr", {}, h("th", {}), h("th", {}, "Company"), h("th", {}, "Industry"), h("th", { className: "num" }, "Price"), ...["1 day", "7 days", "1 month", "1 year"].map((n, i) => h("th", { className: "num" + (i === 2 ? " hide-s" : "") }, n)), h("th", {}, "In the news"))),
      h("tbody", {}, r.rows.map(x => h("tr", {}, h("td", {}, h("button", { className: "star", ariaLabel: `Follow ${x.name}`, "aria-pressed": x.followed, onclick: async () => { const y = news[x.ticker] ?? { ticker: x.ticker, name: x.name, followed: x.followed, score: 0 }; await followOne(y); x.followed = y.followed; ctx.refresh(true); } }, x.followed ? "★" : "☆")), h("td", {}, h("a", { className: "firmlink", href: `#stocks/${x.ticker}`, title: "Owners, holdings, supply chain and what moves with it" }, x.name), h("p", { className: "small quiet" }, h("a", outside(quote(x.ticker)), x.ticker))),
        h("td", { className: "small quiet" }, [x.sector, ctx.place(x.country)].filter(Boolean).join(", ")), h("td", { className: "num" }, x.quote ? money(x.quote) : h("span", { className: "quiet" }, "…")), ["d1", "w1", "m1", "y1"].map((k, i) => h("td", { className: "num" + (i === 2 ? " hide-s" : "") }, x.quote ? move(x.quote[k]) : "")),
        h("td", { className: "small" }, news[x.ticker]?.stories.length ? h("button", { className: "link story-link", onclick: () => ctx.openStory(news[x.ticker].stories[0].id) }, news[x.ticker].stories[0].title) : "")))))) : "",
    r.total > 50 ? h("div", { className: "actions" }, h("button", { className: "btn", disabled: !at, onclick: () => { at = Math.max(0, at - 50); directory(); } }, "Previous"), h("button", { className: "btn", disabled: at + 50 >= r.total, onclick: () => { at += 50; directory(); } }, "Next")) : "",
    r.rows.some(x => !x.quote) ? h("p", { className: "small quiet" }, "Prices for these rows are on their way, one after the other. That takes up to two minutes.") : "");
  clearTimeout(timer);
  if (r.rows.some(x => !x.quote)) timer = setTimeout(() => $("#dir-rows") && directory(true), 12000);
}

const market = x => h("div", { className: x.state ? "unusual" : "" }, h("dt", {}, x.name), h("dd", {}, x.price.toLocaleString("en", { minimumFractionDigits: x.digits, maximumFractionDigits: x.digits }), h("span", { className: "unit" }, ` ${x.unit}`)),
  h("p", { className: "small" }, move(x.d1), h("span", { className: "quiet" }, " day, "), move(x.w1), h("span", { className: "quiet" }, " week")), h("p", { className: "small quiet" }, `${move(x.m1).textContent} month, ${move(x.m6).textContent} half a year, ${move(x.y1).textContent} year`), h("p", { className: "small " + (x.state ? "" : "quiet") }, x.state === "week" ? "Over the week: " + x.means : x.means), h("p", { className: "origin" + (x.odd ? " old" : ""), title: x.check ? `Compared with the closing prices of ${x.check.from} up to ${day(x.check.ts)}. The difference is ${x.check.off}%.` : "No free official series to compare with" }, lab("measured"), ` ${ago(x.ts)}`, x.check ? x.check.ok ? `, checked against ${x.check.from}` : `, differs from ${x.check.from} by ${x.check.off}%` : ", one source"));

function row(x) {
  const [wind, tone] = WIND[x.impact.wind], q = x.quote, i = x.impact, first = [...x.stories].sort((a, b) => !!a.why - !!b.why)[0];
  return h("tr", {}, h("td", {}, h("button", { className: "star", ariaLabel: `Follow ${x.name}`, "aria-pressed": x.followed, title: x.followed ? "Stop following" : "Keep on top", onclick: () => follow(x) }, x.followed ? "★" : "☆")),
    h("td", {}, h("a", { className: "firmlink", href: `#stocks/${x.ticker}`, title: "Owners, holdings, supply chain and what moves with it" }, x.name), h("p", { className: "small quiet" }, h("a", outside(quote(x.ticker)), x.ticker), x.sector ? `, ${x.sector}` : "")), h("td", { className: "num" }, q ? [money(q), q.odd ? h("p", { className: "small err", title: "The price jumped by a round factor. That is nearly always a stock split." }, "check: split?") : ""] : h("span", { className: "quiet" }, "–")),
    TIMES.map(([k]) => h("td", { className: "num" + (k === "m1" || k === "m6" ? " hide-s" : "") }, move(q?.[k]))),
    h("td", {}, h("span", { className: tone + " nowrap", title: `Strength ${i.strength} of 100` }, x.stories.length ? wind : ""), i.wind !== "open" && i.strength < 20 ? h("span", { className: "quiet small" }, " light") : "", i.market ? h("p", { className: "small quiet" }, i.market === "fits" ? "Price agrees" : "Price says the opposite") : ""),
    h("td", {}, first ? [h("button", { className: "link small story-link", onclick: () => ctx.openStory(i.story ?? first.id) }, (x.stories.find(s => s.id === i.story) ?? first).title), h("p", { className: "small quiet" }, [x.named ? `Named in ${x.named}` : "", Object.entries(x.themes).map(([t, n]) => `${t} (${n})`).join(", "), i.certainty ? `certainty ${i.certainty}` : ""].filter(Boolean).join(", "))] : h("span", { className: "quiet small" }, "Nothing in this window")));
}

async function followOne(x) {
  const values = ctx.data.stocks.filter(y => y.followed && y.ticker !== x.ticker).map(y => y.ticker).concat(x.followed ? [] : [x.ticker]);
  try { await api("settings", { op: "stocks", values }); x.followed = !x.followed; toast(x.followed ? `Following ${x.name}` : `No longer following ${x.name}`); } catch (e) { toast(e.message); }
}

async function follow(x) {
  const { data } = ctx, values = data.stocks.filter(y => y.followed && y !== x).map(y => y.ticker).concat(x.followed ? [] : [x.ticker]);
  try { await api("settings", { op: "stocks", values }); x.followed = !x.followed; data.stocks.sort((a, b) => b.followed - a.followed || b.score - a.score); showStocks(ctx); toast(x.followed ? `Following ${x.name}` : `No longer following ${x.name}`); } catch (e) { toast(e.message); }
}
