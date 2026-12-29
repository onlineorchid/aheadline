// Everything that involves a language model: the Briefing page and its settings. Answers are shown as plain text only.
import { $, h, plural, clock, day, toast, api, job, title, impact, certainty, move, lab, quick } from "./kit.js";

let ctx, chosen = null, writing = false;
const settingsLink = text => h("button", { className: "link", onclick: () => dispatchEvent(new Event("open-llm-settings")) }, text);
const CHANGE = { new: "New", grew: "Growing", confirmed: "Now well confirmed", eased: "Easing", same: "" };
const SOURCES = { cloud_status: "Cloud service", internet_outages: "Internet", cables: "Undersea cable", sea_passages: "Ship traffic", air_emergencies: "Aviation", space_weather: "Space weather" };

// Figures, areas and lists are made by rules and are always there. With a language model, sentences join them.
export async function showBriefing(context) {
  ctx = context;
  let y;
  try { y = await quick("briefings"); } catch (e) { return ctx.failed(e, "briefing"); }
  if (ctx.page !== "briefing") return;
  const pick = chosen === "live" ? null : y.briefings.find(x => x.ts === chosen) ?? (chosen === null && y.enabled ? y.briefings[0] : null), old = pick && !pick.areas, b = pick ?? y.now;
  const write = y.enabled ? h("button", { className: "btn main", disabled: writing, onclick: async () => {
    writing = true; write.disabled = true; write.textContent = "Writing, about a minute";
    try { await job("briefing", {}); chosen = null; toast("The briefing is ready"); } catch (e) { toast(e.message); }
    writing = false;
    if (ctx.page === "briefing") showBriefing(ctx);
  } }, writing ? "Writing, about a minute" : "Write a new one now") : "";
  const which = y.briefings.length ? h("select", { ariaLabel: "Briefing", onchange: e => { chosen = e.target.value === "live" ? "live" : +e.target.value; showBriefing(ctx); } }, h("option", { value: "live", selected: !pick }, "Live, without the language model"), y.briefings.map(x => h("option", { value: x.ts, selected: x === pick }, `${day(x.ts)}, ${clock(x.ts)}`))) : "";
  const last = pick ? y.briefings[y.briefings.indexOf(pick) + 1] : y.briefings[0], told = !!pick?.model;
  $("#main").replaceChildren(h("div", { className: "page wide brief" },
    h("div", { className: "head" }, h("div", {}, h("p", { className: "small quiet" }, pick ? `Briefing of ${day(pick.ts)}, ${clock(pick.ts)}` : `Right now, ${clock(y.now.ts)}`), h("h1", {}, pick ? pick.headline : b.top || "Nothing notable yet")), h("div", { className: "actions" }, which, write)),
    y.error ? h("p", { className: "note" }, `The language model did not work last time: ${y.error}. `, settingsLink("Open the settings")) : "",
    pick?.lead ? h("p", { className: "leadtext" }, pick.lead) : "",
    old ? oldBriefing(pick) : [
      b.figures.length ? h("dl", { className: "markets" }, b.figures.map(figure)) : "",
      h("div", { className: "briefgrid" },
        h("aside", {}, changes(b, told ? pick : null, last), b.alarms.length ? h("section", {}, h("h2", {}, "Instruments and status pages"), h("ul", { className: "alarms" }, b.alarms.map(x => h("li", { className: "s" + x.severity }, h("span", { className: "small quiet" }, SOURCES[x.source] ?? "Reading"), h("p", {}, x.story ? h("button", { className: "link story-link", onclick: () => ctx.openStory(x.story) }, x.title) : x.title))))) : "",
          b.soon?.length ? h("section", {}, h("div", { className: "head" }, h("h2", {}, "Next 24 hours"), h("a", { className: "small", href: "#ahead" }, "All")), h("ul", { className: "why" }, b.soon.map(x => h("li", {}, x.at ? h("b", {}, `${clock(x.at)} `) : "", x.story ? h("button", { className: "link story-link", onclick: () => ctx.openStory(x.story) }, x.text) : x.text, x.say ? h("span", { className: "small quiet" }, ` ${x.say}, ${Math.round(x.p * 100)}%`) : "")))) : "",
          pick?.watch?.length ? h("section", {}, h("h2", {}, "What to look out for"), h("ul", { className: "why" }, pick.watch.map(w => h("li", {}, w)))) : "",
          h("section", {}, h("h2", {}, "In numbers"), h("p", { className: "small" }, `${plural(b.count.topics, "topic")} worth a look, ${b.count.strong} with a strong effect. ${plural(b.count.minor, "minor story", "minor stories")} left out.`))),
        h("div", { className: "areas" }, b.areas.map(r => area(r, told)))),
      told ? h("p", { className: "origin" }, lab("estimated"), ` Sentences by ${pick.model} from the headlines collected here. Sentences with numbers or names that no headline contains are thrown away. `, lab("derived"), " Selection, certainty and changes by fixed rules. ", lab("measured"), " Prices.")
        : h("p", { className: "origin" }, lab("derived"), " Selected by fixed rules, without a language model. ", y.enabled ? (y.hours.length ? `The next written one comes at ${y.hours.map(n => n + ":00").join(" or ")}.` : "") : ["With a language model you also get sentences that connect all this. ", settingsLink("Set it up")])]));
}

const figure = x => h("div", { className: x.state ? "unusual" : "" }, h("dt", {}, x.name), h("dd", {}, x.price.toLocaleString("en", { minimumFractionDigits: x.digits, maximumFractionDigits: x.digits }), h("span", { className: "unit" }, ` ${x.unit}`)),
  h("p", { className: "small" }, move(x.d1), h("span", { className: "quiet" }, " day, "), move(x.w1), h("span", { className: "quiet" }, " week")), x.state ? h("p", { className: "small" }, x.means) : "");

function area(r, written) {
  return h("section", { className: "area" + (r.own ? " own" : "") }, h("div", { className: "head" }, h("h2", {}, r.own ? `For ${r.name}` : r.name), r.certainty != null ? h("span", { className: "small", title: "How well the topics of this part are confirmed, by weight" }, certainty({ score: r.certainty })) : ""),
    r.text ? h("p", { className: "areatext" }, r.text) : "",
    h("ul", { className: "points" }, r.topics.slice(0, r.text ? 4 : 5).map(t => h("li", { className: "g-" + t.group }, h("button", { onclick: () => ctx.openStory(t.id) }, h("span", {}, t.text || t.title, CHANGE[t.change] ? h("span", { className: "change c-" + t.change }, CHANGE[t.change]) : ""),
      h("span", { className: "facts-line small quiet" }, h("span", { className: "gauges" }, impact({ score: t.impact, word: "" }, false).firstChild, h("b", {}, t.certainty)), [ctx.place(t.country), plural(t.outlets, "outlet"), t.stories > 1 ? plural(t.stories, "story", "stories") : "", t.because?.length ? t.because.join(", ") : ""].filter(Boolean).join(", ")),
      written && t.text ? "" : h("span", { className: "small" }, t.means), t.expected?.length && !t.text ? h("span", { className: "small quiet" }, t.expected.slice(0, 2).map(x => `${x.name} ${x.move > 0 ? "+" : x.move < 0 ? "−" : ""}${Math.abs(x.move).toFixed(1)}%`).join(", ") + " since then") : "")))));
}

function changes(b, written, last) {
  const all = b.areas.flatMap(r => r.topics), open = (id, text) => h("li", {}, h("button", { className: "link story-link", onclick: () => ctx.openStory(id) }, text));
  if (written) return written.changed?.length ? h("section", {}, h("h2", {}, "What changed"), h("ul", { className: "plainlist" }, written.changed.map(c => c.stories.length ? open(c.stories[0], c.text) : h("li", {}, c.text)))) : "";
  if (b.count.new == null || !last) return "";
  const rows = [["new", "New"], ["confirmed", "Now well confirmed"], ["grew", "Growing"], ["eased", "Easing"]].map(([k, name]) => [name, all.filter(t => t.change === k).slice(0, 4)]).filter(([, l]) => l.length);
  return h("section", {}, h("h2", {}, `Changed since ${day(last.ts)}, ${clock(last.ts)}`), rows.length ? rows.map(([name, l]) => [h("h3", { className: "small gap" }, name), h("ul", { className: "plainlist" }, l.map(t => open(t.id, t.title)))]) : h("p", { className: "quiet" }, "Nothing important."), b.gone.length ? [h("h3", { className: "small gap" }, "No longer in the news"), h("ul", { className: "plainlist quiet" }, b.gone.map(g => h("li", {}, g.title)))] : "");
}

const oldBriefing = b => [b.sections.map(x => h("section", { className: "group" }, h("h2", {}, x.title), h("p", {}, x.text), h("ul", { className: "refs" }, x.stories.map(st => h("li", {}, h("button", { className: "link story-link small", onclick: () => ctx.openStory(st.id) }, st.title)))))), h("p", { className: "small quiet" }, `Written by ${b.model}, in the form of the previous version.`)];

function costText(e, model, w) {
  const euro = d => { const v = d * (e.euro ?? 1), sign = e.euro ? "€" : "$"; return v === 0 ? sign + "0" : v < .01 ? `under ${sign}0.01` : sign + v.toFixed(v < 100 ? 2 : 0); };
  const part = (x, name) => x.requests ? `${name}: ${e.price ? euro(x.dollars) : ""} (${plural(Math.round(x.requests), "request")}${x.measured ? ", from your real usage" : ""})` : "";
  const tokens = `About ${(e.tokens_a_day / 1000).toFixed(0)},000 tokens a day.`;
  if (e.local) return [h("p", { className: "price" }, "No fee"), h("p", { className: "small quiet" }, `It runs on your own computer, so you only pay for electricity. ${tokens}`)];
  if (!e.price) return [h("p", {}, model ? "No price found for this model. You can enter it below." : "Choose a model to see an estimate."), h("p", { className: "small quiet" }, tokens)];
  return [h("p", { className: "price" }, `about ${euro(e.dollars)}`, h("span", { className: "unit" }, " a month")),
    h("ul", { className: "why" }, [part(e.improve, "Analysing stories"), part(e.briefing, "Briefings"), part(e.situation, "The three lines on the World page"), part(e.links, "Analysis of links"), part(e.signs, "Several signs, one place"), part(e.story, "Closer look at stories you open"), `Each question you ask: ${euro(e.question)}`, e.spent ? `Spent this month so far: ${euro(e.spent)}` : ""].filter(Boolean).map(t => h("li", {}, t))),
    e.limited ? h("p", { className: "small err" }, "Your daily token limit is lower than what these settings need, so some of it will be skipped.") : "",
    h("p", { className: "small quiet" }, `${tokens} Your daily limit caps it at ${euro(e.most)} a month in the worst case. Calculated with $${+e.price.input.toFixed(3)} per million tokens read and $${+e.price.output.toFixed(3)} written, ${e.price.from}. Models that think before they answer can need several times more; after a few requests the estimate uses your real usage. Taxes are not included.`)];
}

export async function partLLM(reload) {
  const y = await api("llm"), c = y.settings, result = h("p", { className: "small", ariaLive: "polite" });
  const say = (text, kind = "quiet") => { result.className = "small " + kind; result.textContent = text; };
  const provider = h("select", {}, Object.entries(y.providers).map(([id, p]) => h("option", { value: id }, p.name))); provider.value = c.provider;
  const p = () => y.providers[provider.value];
  const url = h("input", { type: "url", value: c.url }), key = h("input", { type: "password", autocomplete: "off" }), model = h("input", { type: "text", value: c.model }), list = h("datalist", { id: "models" });
  model.setAttribute("list", "models");
  const number = (value, min, max) => h("input", { type: "number", value, min, max, required: true });
  const on = h("input", { type: "checkbox", className: "switch", checked: c.enabled, ariaLabel: "Use the language model" });
  const situation = h("input", { type: "checkbox", className: "switch", checked: c.situation }), analysis = h("input", { type: "checkbox", className: "switch", checked: c.analysis }), stories = h("input", { type: "checkbox", className: "switch", checked: c.stories });
  const improve = h("input", { type: "checkbox", className: "switch", checked: c.improve }), every = number(c.every_minutes, 5, 1440), tokens = number(c.daily_tokens, 0, 1e9);
  const hours = h("input", { type: "text", value: c.briefings.join(", ") }), language = h("input", { type: "text", value: c.language, required: true });
  const keyBox = h("div", {}), urlBox = h("label", {}, "Address", h("span", {}, "Ollama: the computer it runs on, such as http://192.168.1.20:11434. The README explains the two settings it needs there."), url), privacy = h("p", { className: "note" });
  const form = () => ({ provider: provider.value, url: p().own ? url.value.trim() : "", model: model.value.trim() });
  const saveKey = async value => { await api("llm/key", { provider: provider.value, key: value }); p().saved = !!value; key.value = ""; draw(); };
  const draw = () => {
    const x = p();
    urlBox.hidden = !x.own;
    url.placeholder = x.url || "https://";
    keyBox.replaceChildren(x.saved || (x.env && !x.own) ? h("div", { className: "row" }, h("span", { className: "ok" }, x.saved ? "API key saved" : `API key comes from ${x.env}`), x.saved ? h("button", { type: "button", className: "link small", onclick: () => confirm("Remove the saved key?") && saveKey("").catch(e => say(e.message, "err")) }, "Remove key") : "")
      : provider.value === "ollama" ? "" : h("label", {}, "API key", h("span", {}, `${x.key ? "" : "Only if the service needs one. "}Stored on the Pi only and never shown again.`), key));
    privacy.textContent = x.own ? "Headlines and your questions go to the address above and nowhere else from here." : `Headlines, topics people discuss and your questions are sent to ${x.name}. Usage is billed to your account there.`;
  };
  provider.addEventListener("change", () => { model.value = ""; list.replaceChildren(); say(""); draw(); });
  draw();
  setTimeout(() => estimate());
  const busy = async (e, text, act) => { e.preventDefault(); const b = e.submitter ?? e.target; b.disabled = true; say(text); try { if (key.value.trim()) await saveKey(key.value.trim()); await act(); } catch (x) { say(x.message, "err"); } b.disabled = false; };
  const own = value => h("input", { type: "number", min: 0, step: "any", value: value ?? "", placeholder: "automatic" }), pIn = own(c.price_input), pOut = own(c.price_output);
  const at = () => hours.value.split(/[\s,;]+/).filter(Boolean).map(Number), price = i => i.value === "" ? null : +i.value;
  const wishes = () => ({ ...form(), improve: improve.checked, situation: situation.checked, analysis: analysis.checked, stories: stories.checked, every_minutes: +every.value, daily_tokens: +tokens.value, briefings: at(), price_input: price(pIn), price_output: price(pOut) });
  const cost = h("div", { className: "cost", ariaLive: "polite" });
  let timer, asked = 0;
  const estimate = () => { clearTimeout(timer); timer = setTimeout(async () => {
    const mine = ++asked;
    try { const e = await api("llm/estimate", wishes()); if (mine === asked) cost.replaceChildren(...costText(e, model.value, wishes())); } catch (x) { if (mine === asked) cost.replaceChildren(h("p", { className: "small err" }, x.message)); }
  }, 350); };
  const save = async () => {
    await api("settings", { op: "llm", values: { ...wishes(), enabled: on.checked, language: language.value.trim() } });
    dispatchEvent(new Event("model-changed")); toast(on.checked ? "Saved. The language model is on." : "Saved. The language model is off."); reload();
  };
  return [title("Language model", "Optional. It analyses every story, says what matters right now, writes briefings, judges links and answers questions from every page. What it wrote carries the mark AI. It never changes a measured value or a certainty, and it can only move a story to a country that its headlines name. Everything else works the same without it."),
    y.error ? h("p", { className: "note err" }, `Last problem: ${y.error}`) : "",
    h("form", { className: "form", onsubmit: e => busy(e, "Saving", save), oninput: () => estimate(), onchange: () => estimate() },
      h("label", { className: "row" }, on, "Use a language model"),
      h("label", {}, "Provider", provider), urlBox, keyBox,
      h("div", {}, h("label", {}, "Model", h("span", {}, "Load the list, then pick one. A small, inexpensive model is enough for most of this."), model, list), h("div", { className: "actions gap" },
        h("button", { type: "button", className: "btn", onclick: e => busy(e, "Loading", async () => { const r = await api("llm/models", form()); list.replaceChildren(...r.models.map(n => h("option", { value: n }))); const shown = r.models.slice(0, 80); say(r.models.length ? `${plural(r.models.length, "model")} available. Click into the field to choose.` : "This service lists no models. Type the name yourself.", r.models.length ? "ok" : "quiet"); if (shown.length === 1) model.value = shown[0]; model.focus(); }) }, "Load models"),
        h("button", { type: "button", className: "btn", onclick: e => busy(e, "Asking the model a test question", async () => { const t = Date.now(); await job("llm/test", form()); say(`Works. It answered in ${((Date.now() - t) / 1000).toFixed(0)} seconds.`, "ok"); }) }, "Test it"))), result, privacy,
      h("h2", {}, "What it should do"),
      h("label", { className: "row" }, improve, "Analyse every story on the page: what it means, what to watch, clear titles, place and importance"),
      h("label", { className: "row" }, situation, "Say what matters right now, in three lines above the map"),
      h("label", { className: "row" }, stories, "Take a closer look at a story when you open it"),
      h("label", { className: "row" }, analysis, "Judge unexpected links, and explain places with several signs"),
      h("div", { className: "two" }, h("label", {}, "Look for new stories every (minutes)", every), h("label", {}, "Write briefings at (hours)", hours)),
      h("div", { className: "two" }, h("label", {}, "Language of its texts", language), h("label", {}, "At most this many tokens a day", tokens)),
      h("h2", {}, "What it costs"), cost,
      h("details", {}, h("summary", {}, "Enter the price of the model yourself"), h("div", { className: "two" }, h("label", {}, "Dollars per million tokens read", pIn), h("label", {}, "Dollars per million tokens written", pOut))),
      h("p", { className: "small quiet" }, `Today: ${plural(y.usage.tokens, "token")} in ${plural(y.usage.calls, "request")}. It stops at your daily limit; analysing stories stops at 70%, so the rest stays for briefings and questions. The three lines and the links are only written while you look at those pages.`),
      h("div", { className: "actions" }, h("button", { className: "btn main" }, "Save")))];
}
