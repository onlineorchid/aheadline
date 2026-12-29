// Correcting Aheadline, and measuring how often it is right.
import { $, h, plural, day, api, toast, outside, link } from "./kit.js";

// The questions about one story. drawn: chosen by chance, so the answer counts for the accuracy.
export function checkForm(ctx, st, { drawn = false, done }) {
  const wrong = {}, never = new Set(), meta = ctx.meta;
  const countries = Object.entries(meta.countries).sort((a, b) => a[1].n.localeCompare(b[1].n));
  const pick = (value, options, act) => { const s = h("select", { onchange: e => act(e.target.value) }, options.map(([v, n]) => h("option", { value: v }, n))); s.value = value; return s; };
  const line = (text, control) => h("div", { className: "ask" }, h("p", {}, text), control);
  const things = [...Object.entries(st.stocks).filter(([, why]) => !why).map(([t]) => [t, st.names?.[t] ?? t]), ...st.vehicles.map(v => [v.id, v.name])];
  const themes = [...new Set(Object.values(st.stocks).filter(Boolean))];
  const send = async (ok) => {
    const w = ok ? {} : { ...wrong, ...(never.size ? { not: [...never] } : {}) };
    if (!ok && !Object.keys(w).length) return toast("Nothing is changed. Choose what is wrong first.");
    try { await api("check", { story: st.id, drawn, wrong: w }); dispatchEvent(new Event("corrected")); done(w); } catch (e) { toast(e.message); }
  };
  return h("div", { className: "check" },
    line("It happens in", pick(st.country ?? "", [["", "No single country"], ...countries.map(([cc, c]) => [cc, c.n])], v => { if (v === (st.country ?? "")) delete wrong.country; else wrong.country = v; })),
    line("It is about", pick(st.topic, Object.entries(meta.topics), v => { if (v === st.topic) delete wrong.topic; else wrong.topic = v; })),
    things.length ? line("It really names (untick what is wrong)", h("div", { className: "ticks" }, things.map(([k, n]) => h("label", { className: "row" }, h("input", { type: "checkbox", checked: true, onchange: e => never[e.target.checked ? "delete" : "add"](k) }), n)))) : "",
    themes.length ? line("It touches (untick what is wrong)", h("div", { className: "ticks" }, themes.map(t => h("label", { className: "row" }, h("input", { type: "checkbox", checked: true, onchange: e => { for (const [k, why] of Object.entries(st.stocks)) if (why === t) never[e.target.checked ? "delete" : "add"](k); } }), t)))) : "",
    line("The headlines", pick("", [["", "are all about the same thing"], ["mixed", "mix several stories"]], v => { if (v) wrong.mixed = true; else delete wrong.mixed; })),
    h("div", { className: "actions" }, drawn ? h("button", { className: "btn main", onclick: () => send(true) }, "All right") : "", h("button", { className: drawn ? "btn" : "btn main", onclick: () => send(false) }, "Save what I changed")));
}

// The block on the System page: figures, and a few stories by chance to look at.
export async function drawAccuracy(ctx, box) {
  let a;
  try { a = await api("accuracy"); } catch { return; }
  if (!box.isConnected) return;
  const share = p => p.n ? `${Math.round(100 * p.right / p.n)}%` : "–";
  box.replaceChildren(h("h2", {}, "How often is Aheadline right?"),
    h("p", { className: "lead" }, a.n ? `Measured with ${plural(a.n, "story", "stories")} drawn by chance that you have looked at.` : "Nobody can tell from the outside. Look at a few stories drawn by chance, and you know it for your own sources. Ten take about two minutes.", a.fixed ? ` ${plural(a.fixed, "correction")} of yours ${a.fixed === 1 ? "is" : "are"} in use.` : ""),
    a.n ? h("dl", { className: "facts" }, Object.values(a.parts).map(p => h("div", {}, h("dt", {}, p.name), h("dd", {}, share(p), h("small", {}, `${p.right} of ${p.n}. The true share is most likely between ${p.span[0]}% and ${p.span[1]}%.`))))) : "",
    a.n && a.n < 50 ? h("p", { className: "small quiet" }, "From about 50 stories on, the figures mean something.") : "",
    h("p", { className: "actions" }, h("button", { className: "btn main", onclick: () => next(ctx, box, 0) }, "Check a few stories")));
}

async function next(ctx, box, n) {
  let st;
  try { ({ story: st } = await api("check")); } catch (e) { return toast(e.message); }
  if (!box.isConnected) return;
  if (!st) { box.replaceChildren(h("h2", {}, "How often is Aheadline right?"), h("p", {}, "You have looked at every story of the last three days."), h("button", { className: "btn", onclick: () => drawAccuracy(ctx, box) }, "Show the result")); return; }
  box.replaceChildren(h("div", { className: "head" }, h("h2", {}, `Story ${n + 1}`), h("button", { className: "btn", onclick: () => drawAccuracy(ctx, box) }, "Finish")),
    h("div", { className: "review" }, h("div", {}, h("h3", {}, st.title), h("ul", { className: "articles" }, st.listed.slice(0, 8).map(x => h("li", {}, link(x.url, x.title), h("p", { className: "small quiet" }, `${x.outlet}, ${day(x.ts)}`))))),
      checkForm(ctx, st, { drawn: true, done: () => next(ctx, box, n + 1) })));
}
