// What people search for and talk about, and the field to ask the language model from any page.
import { $, h, plural, link, lab, ago, api, job, origin } from "./kit.js";

export const many = n => n >= 1e6 ? `${(n / 1e6).toFixed(n >= 1e7 ? 0 : 1).replace(".0", "")} million` : n >= 10000 ? `${Math.round(n / 1000)},000` : n.toLocaleString("en");
const WHERE = { google: n => `${many(n)}+ searches on Google`, bluesky: n => `${many(n)} posts on Bluesky`, mastodon: n => `shared by ${many(n)} on Mastodon`, wiki: (n, x) => `${many(n)} readers on Wikipedia in a day${x.wiki?.times >= 2 ? `, ${Math.round(x.wiki.times)} times as many as before` : ""}` };
export const amounts = (x, place, most = 4) => {
  const spots = (x.places ?? []).map(place).filter(Boolean);
  return Object.entries(x.from).map(([k, n]) => WHERE[k](n, x) + (k === "google" && spots.length ? ` in ${spots.slice(0, most).join(", ")}${spots.length > most ? ` and ${plural(spots.length - most, "more country", "more countries")}` : ""}` : "")).join(", ");
};

const at = ts => new Date(ts * 1000).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });
export const lookItem = (ctx, x) => h("li", { className: "seek g-" + x.group }, x.trouble || x.views?.length || x.times >= 4 || x.spread?.length > 2 ? h("p", { className: "tags" }, x.trouble ? h("span", { className: "tag early" }, x.trouble) : "", (x.views ?? []).map(v => h("span", { className: "tag" }, v)), x.times >= 4 ? h("span", { className: "tag plain", title: "Compared with a usual entry of this country's list" }, `${Math.round(x.times)} times a usual top search`) : "",
    x.spread?.length > 2 ? h("span", { className: "small quiet" }, `Spread: ${x.spread.slice(0, 4).map(([cc, ts]) => `${ctx.place(cc) ?? cc} ${at(ts)}`).join(", ")}`) : "") : "", h("p", { className: "term" }, x.terms.slice(0, 3).map((t, i) => [i ? h("span", { className: "quiet" }, ", ") : "", h("b", { dir: "auto" }, t.term), t.english ? h("span", { className: "quiet small" }, ` (${t.english})`) : ""]), x.names.length ? h("span", { className: "small quiet" }, ` ${x.names.join(", ")}`) : ""),
  h("p", { className: "small quiet" }, amounts(x, ctx.place)),
  x.story ? h("button", { className: "link story-link small", onclick: () => ctx.openStory(x.story) }, x.title) : x.heads.length ? h("p", { className: "small", dir: "auto" }, link(x.url, x.heads[0])) : "");

// --- asking from any page -------------------------------------------------------------------------
let ctx, look, talk = [], busy = false;
export function askField(context, looking) {
  ctx = context; look = looking;
  const input = h("input", { type: "search", id: "ask", placeholder: "Ask about this page", ariaLabel: "Ask the language model about this page", autocomplete: "off", maxLength: 500,
    onkeydown: e => { if (e.key === "Enter" && input.value.trim().length > 2) { e.preventDefault(); put(input.value.trim()); input.value = ""; } if (e.key === "Escape") close(); }, onfocus: () => { if (talk.length) draw(); } });
  return input;
}
export const close = () => { $("#talk").hidden = true; };
addEventListener("keydown", e => { if (e.key === "Escape") close(); });

async function put(question) {
  if (busy) return;
  const at = look(), entry = { question, about: at.words };
  talk.push(entry); busy = true; draw();
  try {
    const r = await job(`ask?hours=${at.hours ?? 24}&view=${encodeURIComponent(at.view ?? "")}`, { question, look: { ...at, history: talk.slice(0, -1).filter(t => t.answer).slice(-3).map(t => ({ question: t.question, answer: t.answer })) } });
    Object.assign(entry, r);
  } catch (e) { entry.error = e.message; }
  busy = false; draw();
}

function draw() {
  const box = $("#talk"), again = h("input", { type: "text", placeholder: "Ask further", ariaLabel: "Ask further", disabled: busy, maxLength: 500, onkeydown: e => { if (e.key === "Enter" && again.value.trim().length > 2) put(again.value.trim()); } });
  box.replaceChildren(h("div", { className: "head" }, h("h2", {}, "Questions"), h("span", { className: "row" }, talk.length > 1 && !busy ? h("button", { className: "link small", onclick: () => { talk = []; close(); } }, "Clear") : "", h("button", { className: "btn", onclick: close }, "Close"))),
    h("div", { className: "talk", ariaLive: "polite" }, talk.map(t => h("article", {}, h("p", { className: "asked" }, t.question), t.about ? h("p", { className: "small quiet" }, `Looking at: ${t.about}`) : "",
      t.error ? h("p", { className: "err small" }, t.error) : !t.answer ? h("p", { className: "quiet" }, "Reading the material") : [h("p", { className: "answer" }, t.answer), t.stories.length ? h("ul", { className: "refs" }, t.stories.map(s => h("li", {}, h("button", { className: "link story-link small", onclick: () => ctx.openStory(s.id) }, s.title)))) : ""]))),
    again, h("p", { className: "origin" }, lab("estimated"), " Written by the language model from the stories and values collected here. Check the linked stories."));
  box.hidden = false;
  box.querySelector(".talk").scrollTop = 1e6;
  if (!busy) again.focus();
}
