// --- small helpers ---------------------------------------------------------------------------------
// Headlines come from strangers, so text only ever goes in as text, never as HTML.
export const $ = sel => document.querySelector(sel);
export function h(tag, props = {}, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(props ?? {})) {
    if (k.startsWith("aria-") && typeof v === "boolean") { el.setAttribute(k, v); continue; }
    if (v == null || v === false) continue;
    if (k in el && k !== "list") el[k] = v; else el.setAttribute(k, v === true ? "" : v);
  }
  el.append(...kids.flat(9).filter(k => k != null && k !== false));
  return el;
}
export const plural = (n, one, many = one + "s") => `${n.toLocaleString("en")} ${n === 1 ? one : many}`;
export const clock = ts => new Date(ts * 1000).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });
export const day = ts => new Date(ts * 1000).toLocaleDateString("en-GB", { day: "numeric", month: "short" });
export function ago(ts) {
  if (!ts) return "never";
  const m = (Date.now() / 1000 - ts) / 60;
  return m < 1.5 ? "just now" : m < 60 ? `${Math.round(m)} min ago` : m < 36 * 60 ? `${Math.round(m / 60)} h ago` : day(ts);
}
export const size = n => n > 1e9 ? `${(n / 1e9).toFixed(1)} GB` : `${Math.round(n / 1e6)} MB`;
export const outside = url => /^https?:\/\//.test(url ?? "") ? { href: url, target: "_blank", rel: "noopener noreferrer" } : null;
export const link = (url, ...kids) => outside(url) ? h("a", outside(url), ...kids) : h("span", {}, ...kids);
export const quote = t => `https://finance.yahoo.com/quote/${encodeURIComponent(t)}`;

let toastTimer;
export function toast(text) {
  const t = $("#toast");
  t.textContent = text; t.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => t.hidden = true, 5000);
}
export function tip(e, lines) {
  const t = $("#tip");
  if (!lines) { t.hidden = true; return; }
  t.replaceChildren(h("b", {}, lines[0]), lines[1] ?? "");
  t.hidden = false;
  const r = t.getBoundingClientRect();
  t.style.left = Math.max(8, Math.min(innerWidth - r.width - 8, e.clientX + 14)) + "px";
  t.style.top = (e.clientY + r.height + 28 > innerHeight ? e.clientY - r.height - 12 : e.clientY + 16) + "px";
}

let version;
// What was answered last. So a page is there at once when you come back to it, and is only sent again when something has changed.
const had = new Map(), asking = new Set();
export const uses = new Set();          // what the open page shows, see quick()
export const peek = path => had.get(path)?.out;
export const speed = () => { const t = took.map(x => x[1]).sort((a, b) => a - b), at = f => t[Math.min(t.length - 1, Math.floor(t.length * f))]; return t.length ? `${t.length} answers, middle ${at(.5)} ms, 95% within ${at(.95)} ms, slowest ${[...took].sort((a, b) => b[1] - a[1]).slice(0, 5).map(([p, ms]) => `${p.replace(/\d{6,}/, "...")} ${ms} ms`).join(", ")}` : ""; };
export const took = [];                 // how long the last answers took, for the report
let waiting = 0, slow;
function wait(n) {                      // a thin line at the top, but only if something takes longer than a moment
  waiting += n;
  clearTimeout(slow);
  if (!waiting) delete document.documentElement.dataset.busy; else if (n > 0) slow = setTimeout(() => { if (waiting) document.documentElement.dataset.busy = ""; }, 250);
}

export async function api(path, data, quiet = false) {
  let r;
  const before = data === undefined ? had.get(path) : null, seen = !quiet && data === undefined;
  const start = performance.now();
  if (seen) wait(1);
  try {
    r = await fetch("/api/" + path, data === undefined ? { cache: "no-store", headers: { ...(before ? { "If-None-Match": before.mark } : {}), ...(quiet ? { "X-Quiet": "1" } : {}) } } : { method: "POST", headers: { "Content-Type": "application/json", "X-Aheadline": "1" }, body: JSON.stringify(data) });
    return await take(r, path, data, before);
  } catch (e) { if (r) throw e; throw Object.assign(new Error("The Pi does not answer. Is it on, and are you on the same network?"), { told: true }); } finally { if (seen) { wait(-1); took.push([path.split("?")[0], Math.round(performance.now() - start)]); if (took.length > 200) took.shift(); } }
}
async function take(r, path, data, before) {
  // After an update an open tab still runs the old page, which does not fit the new program.
  const now = r.headers.get("X-Aheadline-Version");
  if (now) { version ??= now; if (now !== version && !location.hash.startsWith("#settings")) location.reload(); }
  // What belongs to a page but changes without it: is a newer one on its way, is it from before a restart, does every source work?
  const told = r.headers.get("X-State"), state = told ? JSON.parse(told) : null;
  if (r.status === 304 && before) { delete before.out.saved; delete before.out.coming; return Object.assign(before.out, state); }
  const out = await r.json().catch(() => ({ error: "The answer was not readable." }));
  if (r.status === 401 && path !== "login") { had.clear(); dispatchEvent(new Event("signed-out")); throw Object.assign(new Error("Please sign in."), { signedOut: true }); }
  if (!r.ok) throw Object.assign(new Error(out.error), { told: true });
  if (state) Object.assign(out, state);
  if (data === undefined && state && r.headers.get("ETag")) { had.delete(path); had.set(path, { mark: r.headers.get("ETag"), out }); if (had.size > 48) had.delete(had.keys().next().value); }
  if (data !== undefined && /^(settings|check$|key|meaning|translate\/switch|login|logout)/.test(path)) had.clear();         // something is different now
  return out;
}

// For whole pages: what we have is shown at once. If there is something newer, "newer" is sent, and whoever shows it draws it again.
export async function quick(path) {
  uses.add(path);
  const out = peek(path);
  if (out) { follow(path, out); return out; }
  const first = await api(path);
  if (first.coming) follow(path, first, 1);
  return first;
}
async function follow(path, shown, tries = 0) {
  if (asking.has(path)) return;
  asking.add(path);
  try {
    for (; tries < 14; tries++) {
      if (tries) await new Promise(done => setTimeout(done, Math.min(8000, 1500 * 1.25 ** tries)));
      if (!uses.has(path)) return;
      const out = await api(path, undefined, tries > 0);
      if (out !== shown) { shown = out; dispatchEvent(new CustomEvent("newer", { detail: path })); } else dispatchEvent(new Event("checked"));
      if (!out.coming) return;
    }
  } catch { /* the page that is shown stays */ } finally { asking.delete(path); }
}
// Fetched in advance: the story under the mouse, the pages behind the tabs.
let hover;
export const warm = path => { clearTimeout(hover); if (!had.has(path)) hover = setTimeout(() => api(path, undefined, true).catch(() => {}), 70); };

// Some answers take minutes, because a language model thinks about them.
export async function job(path, data) {
  const { job: id } = await api(path, data);
  for (;;) {
    await new Promise(r => setTimeout(r, 1500));
    const r = await api("job/" + id);
    if (r.done) { for (const p of had.keys()) if (p.startsWith(path === "briefing" ? "briefings" : path.replace(/\/analysis.*$/, ""))) had.delete(p); return r.result; }
  }
}
export const title = (name, lead) => [h("h1", {}, name), h("p", { className: "lead" }, lead)];

// --- where a value comes from ---------------------------------------------------------------------
// Four words, the same on every page: measured, reported, derived, estimated.
export const book = { labels: {}, catalog: {} };
export const lab = kind => h("span", { className: "lab " + kind, title: book.labels[kind] }, kind);
export function origin(key, ts, more = "") {
  const c = book.catalog[key];
  if (!c) return "";
  const old = ts && c.hours && Date.now() / 1000 - ts > c.hours * 3600;
  return h("p", { className: "origin" + (old ? " old" : "") }, lab(c.label), " ", h("span", { title: c.note }, c.from), ts ? `, ${ago(ts)}` : "", old ? h("b", {}, ", out of date") : "", more ? `. ${more}` : "");
}

// --- impact and certainty -------------------------------------------------------------------------
export const pct = (v, digits = 1) => v == null ? "" : `${v > 0 ? "+" : v < 0 ? "−" : ""}${Math.abs(v).toFixed(Math.abs(v) >= 100 ? 0 : digits)}%`;
export const move = v => h("span", { className: v == null ? "quiet" : v > 0 ? "ok" : v < 0 ? "err" : "" }, v == null ? "–" : pct(v));
const VERDICT = { fits: "Markets react as one would expect.", against: "Markets move the other way.", mixed: "Markets are divided.", calm: "Markets stay calm so far." };
export const verdict = v => VERDICT[v] ?? "";
export function impact(i, long = true) {
  const n = i.score >= 75 ? 4 : i.score >= 50 ? 3 : i.score >= 25 ? 2 : 1;
  return h("span", { className: "impact", title: `Impact ${i.score} of 100` }, h("span", { className: "bars", "aria-hidden": "true" }, [1, 2, 3, 4].map(k => h("i", { className: k <= n ? "on" : "" }))), long ? `${i.word} impact` : i.word);
}
export function certainty(c) {
  const bar = h("i", {}); bar.style.width = c.score + "%";
  return h("span", { className: "certainty", title: c.why ? c.why.join(". ") + "." : `Certainty ${c.score} of 100` }, h("span", { className: "gauge", "aria-hidden": "true" }, bar), `Certainty ${c.score}`);
}
// What usually moves, and what it does since then.
export const reaction = x => h("span", { className: "react " + (x.fits === true ? "fits" : x.fits === false ? "against" : ""), title: `${x.way > 0 ? "Usually rises" : x.way < 0 ? "Usually falls" : "Direction open"}. ` + (x.move == null ? "No price since the story began." : `${pct(x.move)} since the story began. ` + (Math.abs(x.times) < 1 ? "No more than usual, compared with its market." : `${Math.abs(x.times)} times a normal swing, compared with its market.`)) },
  x.name, " ", x.move == null ? (x.way > 0 ? "↑" : x.way < 0 ? "↓" : "") : pct(x.move), x.fits === true ? " ✓" : x.fits === false ? " ✗" : "");
