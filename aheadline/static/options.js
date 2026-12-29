// Settings that came with version 5: views, translation, messages to the phone, storage, and adding a feed by its website.
import { $, h, plural, ago, day, size, toast, api, job, title } from "./kit.js";

const list = v => (v ?? []).join(", ");
const words = text => text.split(/[\n,;]/).map(x => x.trim()).filter(Boolean);

// --- views -----------------------------------------------------------------------------------------
let editing = null;
export function partViews(set, meta, reload) {
  const names = Object.keys(set.views), start = [title("Views", "A view changes what comes first and why, never what is collected. Switch between them at the top of the page."),
    names.length ? h("table", { className: "tight" }, h("tbody", {}, names.map(n => { const v = set.views[n]; return h("tr", {}, h("td", {}, h("b", {}, n), h("p", { className: "small quiet" }, [v.words.length ? plural(v.words.length, "word") : "", v.stocks.length ? plural(v.stocks.length, "stock") : "", v.places.length ? plural(v.places.length, "country", "countries") : "", v.themes.join(", ")].filter(Boolean).join(", "))),
      h("td", { className: "num" }, h("button", { className: "link small", onclick: () => { editing = editing === n ? null : n; reload(); } }, editing === n ? "Close" : "Edit"), " ", h("button", { className: "link small", onclick: async () => { if (!confirm(`Delete the view ${n}? No data is lost.`)) return; try { await api("settings", { op: "drop_view", name: n }); toast(`Deleted ${n}`); editing = null; reload(); } catch (e) { toast(e.message); } } }, "Delete"))); }))) : h("p", { className: "quiet" }, "No views yet.")];
  const was = names.includes(editing) ? editing : null, v = was ? set.views[was] : { topics: {}, words: [], stocks: [], places: [], themes: [], blocks: [] };
  if (!was && editing !== "") return [...start, h("div", { className: "actions gap" }, h("button", { className: "btn main", onclick: () => { editing = ""; reload(); } }, "Add a view"))];
  const name = h("input", { type: "text", value: was ?? "", required: true, maxLength: 40 }), area = (value, rows) => h("textarea", { className: "words", rows, value });
  const w = area(list(v.words), 4), st = area(list(v.stocks), 2), pl = area(v.places.map(c => meta.countries[c]?.n ?? c).join(", "), 2), topics = { ...v.topics };
  const themes = Object.keys(Object.fromEntries([...(set.themes.matchAll(/^([A-Z][^\n:]*):\s*$/gm))].map(m => [m[1], 1]))), tick = (all, on) => { const chosen = new Set(on); return [h("div", { className: "ticks" }, all.map(([id, label]) => h("label", { className: "row" }, h("input", { type: "checkbox", checked: chosen.has(id), onchange: e => chosen[e.target.checked ? "add" : "delete"](id) }), label))), chosen]; };
  const [themeBox, themeSet] = tick(themes.map(t => [t, t]), v.themes), [blockBox, blockSet] = tick(Object.entries(set.blocks), v.blocks.length ? v.blocks : Object.keys(set.blocks));
  const codes = Object.fromEntries(Object.entries(meta.countries).map(([c, x]) => [x.n.toLowerCase(), c]));
  return [...start, h("form", { className: "form group", onsubmit: async e => {
    e.preventDefault();
    const places = words(pl.value).map(p => codes[p.toLowerCase()] ?? p.toUpperCase());
    try { await api("settings", { op: "put_view", was, name: name.value.trim(), view: { topics, words: words(w.value), stocks: words(st.value).map(t => t.toUpperCase()), places, themes: [...themeSet], blocks: Object.keys(set.blocks).filter(b => blockSet.has(b)) } }); toast("View saved"); editing = null; dispatchEvent(new Event("views-changed")); reload(); } catch (x) { toast(x.message); }
  } }, h("h2", {}, was ? `Edit ${was}` : "New view"), h("label", {}, "Name", name), h("label", {}, "Words", h("span", {}, "Stories with one of these come first. The start of a word is enough, in English or German"), w), h("label", {}, "Stocks", h("span", {}, "Tickers, such as ZAL.DE. They also stay on top of the stock page"), st),
    h("label", {}, "Countries that matter", h("span", {}, "Names or two-letter codes, for example where your suppliers are"), pl), h("fieldset", {}, h("legend", {}, "Themes"), themeBox), h("fieldset", {}, h("legend", {}, "Blocks below the map"), blockBox),
    h("fieldset", {}, h("legend", {}, "Topics"), Object.entries(meta.topics).map(([k, label]) => { const out = h("output", { className: "num" }, (topics[k] ?? set.topics[k] ?? 1).toFixed(1)); return h("label", { className: "slide" }, label, h("input", { type: "range", min: 0, max: 2, step: .1, value: topics[k] ?? set.topics[k] ?? 1, oninput: e => { topics[k] = +e.target.value; out.textContent = topics[k].toFixed(1); } }), out); })),
    h("div", { className: "actions" }, h("button", { className: "btn main" }, "Save view"), h("button", { type: "button", className: "btn", onclick: () => { editing = null; reload(); } }, "Cancel")))];
}

// --- translation -----------------------------------------------------------------------------------
export async function partTranslate(reload) {
  const y = await api("translate"), box = h("div", {}), text = h("input", { type: "text", placeholder: "A headline in this language" }), out = h("p", { className: "answer", ariaLive: "polite" });
  const have = y.languages.filter(l => l.installed), pick = h("select", { ariaLabel: "Language" }, have.map(l => h("option", { value: l.code }, l.name)));
  const row = l => { const busy = l.progress != null; return h("tr", {}, h("td", {}, h("b", {}, l.name), h("p", { className: "small quiet" }, l.feeds.length ? l.feeds.join(", ") : l.code === "de" ? "German is understood as it is. Install this if you prefer to read English" : "No feed uses it yet")),
    h("td", { className: "small" }, busy ? h("span", {}, `Downloading, ${Math.round(l.progress * 100)}%`) : l.error ? h("span", { className: "err" }, l.error) : l.installed && l.on ? h("span", { className: "ok" }, "On", h("span", { className: "quiet" }, [l.done ? `, ${l.done} translated` : "", l.speed ? `, ${l.speed} a second` : "", l.waiting ? `, ${l.waiting} waiting` : "", l.skipped ? `, ${l.skipped} skipped` : ""].join(""))) : l.installed ? h("span", { className: "quiet" }, `Off, ${size(l.size)}`) : h("span", { className: "quiet" }, "Not installed")),
    h("td", { className: "num" }, busy ? "" : l.installed ? [h("input", { type: "checkbox", className: "switch", checked: l.on, ariaLabel: `Translate ${l.name}`, onchange: async e => { try { await api("translate/switch", { lang: l.code, on: e.target.checked }); toast(`${l.name} is ${e.target.checked ? "on" : "off"}`); } catch (x) { toast(x.message); } reload(); } }), " ", h("button", { className: "link small", onclick: async () => { if (!confirm(`Delete the package for ${l.name}?`)) return; await api("translate/switch", { lang: l.code, on: false, remove: true }); reload(); } }, "Delete")]
      : h("button", { className: "btn", disabled: !y.available, onclick: async e => { e.target.disabled = true; e.target.textContent = "Starting"; const watch = setInterval(async () => { try { const n = (await api("translate")).languages.find(x => x.code === l.code); if (n.progress != null && e.target.isConnected) e.target.textContent = `${Math.round(n.progress * 100)}%`; } catch { /* next time */ } }, 2000); try { await job("translate/install", { lang: l.code }); toast(`${l.name} is ready`); } catch (x) { toast(x.message); } clearInterval(watch); reload(); } }, "Install"))); };
  return [title("Translation", "Headlines in other languages are translated into English on this Pi, with open models. Nothing is sent anywhere. Each language needs a download of roughly 50 to 250 MB, and the feeds of a language start as soon as it is installed."),
    y.available ? "" : h("p", { className: "note" }, "The packages for translation are missing. On the Pi, run: ", h("code", {}, "cd ~/aheadline && .venv/bin/python -m pip install -r requirements-translate.txt && sudo systemctl restart aheadline")),
    h("p", { className: "small quiet" }, "Machine translation of headlines is rough, above all from Chinese, Japanese and Arabic. The story always shows the original as well. Only one language is in memory at a time."),
    h("table", { className: "tight" }, h("tbody", {}, [...y.languages].sort((a, b) => b.installed - a.installed || b.feeds.length - a.feeds.length || a.name.localeCompare(b.name)).map(row))),
    have.length ? h("form", { className: "form group", onsubmit: async e => { e.preventDefault(); out.textContent = "Translating"; try { out.textContent = await job("translate/try", { lang: pick.value, text: text.value }); } catch (x) { out.textContent = x.message; } } }, h("h2", {}, "Try it"), h("div", { className: "two" }, pick, text), h("div", { className: "actions" }, h("button", { className: "btn" }, "Translate")), out) : box];
}

// --- messages to the phone -------------------------------------------------------------------------
export function partAlerts(set, reload) {
  const a = set.alerts, number = (value, max) => h("input", { type: "number", min: 0, max, value, required: true }), on = h("input", { type: "checkbox", className: "switch", checked: a.enabled });
  const url = h("input", { type: "url", value: a.url, placeholder: "https://ntfy.sh/a-long-secret-name" }), impact = number(a.min_impact, 100), sure = number(a.min_certainty, 100), most = number(a.most_a_day, 50), from = number(a.quiet[0], 23), to = number(a.quiet[1], 23);
  const only = h("select", {}, h("option", { value: "" }, "Everything"), Object.keys(set.views).map(n => h("option", { value: n, selected: n === a.only_view }, `Only what matters for ${n}`)));
  const secret = () => { const b = crypto.getRandomValues(new Uint8Array(12)); url.value = "https://ntfy.sh/aheadline-" + [...b].map(x => x.toString(36).padStart(2, "0")).join(""); };
  return [title("Messages to your phone", "Off by default. When something important happens, Aheadline sends one short message through ntfy, a free app that needs no account."),
    h("ol", { className: "steps small" }, h("li", {}, "Install the app ntfy on your phone."), h("li", {}, "Press “Make a secret address” below, and subscribe to the last part of it in the app."), h("li", {}, "Send a test, then switch it on and save.")),
    h("p", { className: "note" }, "The headline, its impact and one sentence travel through the ntfy server. Anyone who knows the address can read them, so keep it secret. You can also run your own ntfy server and enter it here."),
    h("form", { className: "form", onsubmit: async e => { e.preventDefault(); try { await api("settings", { op: "alerts", values: { enabled: on.checked, url: url.value.trim(), min_impact: +impact.value, min_certainty: +sure.value, most_a_day: +most.value, quiet: [+from.value, +to.value], only_view: only.value } }); toast(on.checked ? "Saved. Messages are on." : "Saved. Messages are off."); reload(); } catch (x) { toast(x.message); } } },
      h("label", { className: "row" }, on, "Send messages"), h("label", {}, "Address", url), h("div", { className: "actions" }, h("button", { type: "button", className: "btn", onclick: secret }, "Make a secret address"), h("button", { type: "button", className: "btn", onclick: async () => { try { await api("alerts/test", { url: url.value.trim() }); toast("Test sent. Look at your phone."); } catch (x) { toast(x.message); } } }, "Send a test")),
      h("div", { className: "two" }, h("label", {}, "Impact at least", impact), h("label", {}, "Certainty at least", sure)), h("div", { className: "two" }, h("label", {}, "At most this many a day", most), h("label", {}, "Which stories", only)), h("div", { className: "two" }, h("label", {}, "Quiet from (hour)", from), h("label", {}, "until (hour)", to)), h("div", { className: "actions" }, h("button", { className: "btn main" }, "Save")))];
}

// --- storage ---------------------------------------------------------------------------------------
export async function partStorage(set, reload) {
  const y = await api("system"), days = h("select", {}, [[0, "Forever"], [365, "One year"], [90, "90 days"], [30, "30 days"], [14, "14 days"]].map(([v, n]) => h("option", { value: v, selected: v === set.archive_days }, n)));
  if (![0, 365, 90, 30, 14].includes(set.archive_days)) days.append(h("option", { value: set.archive_days, selected: true }, `${set.archive_days} days`));
  return [title("Storage", "Stories, their best headlines, signals and prices stay on the Pi, so you can search them later. Single raw articles are removed after 2 to 3 days."),
    h("p", {}, `The database takes ${size(y.database)}. ${size(y.disk.free)} of ${size(y.disk.total)} are free. If less than 1.5 GB remain, stories older than 30 days are removed so that the Pi keeps running.`),
    h("p", {}, y.copy.copy ? `A copy of the database is made once a week. The last one is from ${day(y.copy.copy)} and takes ${size(y.copy.size)}. It lies next to the database, in the folder data/backup: it helps after a power cut, but not if the card breaks, so copy that folder somewhere else now and then.` : "A copy of the database is made once a week, at night. There is none yet."),
    y.copy.note ? h("p", { className: "note" }, y.copy.note.text) : "",
    h("form", { className: "form group", onsubmit: async e => { e.preventDefault(); if (days.value !== "0" && !confirm("Older stories will be deleted for good within an hour. Continue?")) return; try { await api("settings", { op: "archive", days: +days.value }); toast("Saved"); reload(); } catch (x) { toast(x.message); } } }, h("label", {}, "Keep stories", days), h("div", { className: "actions" }, h("button", { className: "btn main" }, "Save")))];
}

// --- add a feed by its website ---------------------------------------------------------------------
export function finder(use) {
  const url = h("input", { type: "text", placeholder: "textilwirtschaft.de", ariaLabel: "Website" }), out = h("div", { ariaLive: "polite" });
  return h("form", { className: "form", onsubmit: async e => {
    e.preventDefault();
    if (!url.value.trim()) return;
    out.replaceChildren(h("p", { className: "small quiet" }, "Looking for feeds, up to a minute"));
    try {
      const found = await job("discover", { url: url.value.trim() });
      out.replaceChildren(found.length ? h("ul", { className: "found" }, found.map(x => h("li", {}, h("div", {}, h("b", {}, x.title), h("p", { className: "small quiet" }, `${plural(x.items, "article")}, newest ${x.newest ? ago(x.newest) : "without a date"}`), h("p", { className: "small quiet raw" }, x.url)), h("button", { type: "button", className: "btn", onclick: () => use(x.url, url.value.trim()) }, "Use this")))) : h("p", { className: "small err" }, "This site offers no feed that a program can read."));
    } catch (x) { out.replaceChildren(h("p", { className: "small err" }, x.message)); }
  } }, h("label", {}, "Website", h("span", {}, "You do not need to know the address of the feed. Enter the website, or the page that lists its feeds"), h("div", { className: "row" }, url, h("button", { className: "btn" }, "Find feeds"))), out);
}
