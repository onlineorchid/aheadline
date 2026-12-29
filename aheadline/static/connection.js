// Settings, Connection: an optional WireGuard tunnel for the sources, and how much Aheadline asks for.
import { $, h, plural, ago, day, clock, size, toast, api, job, title } from "./kit.js";

const STATE = { up: ["Connected", "ok"], starting: ["Connecting", "quiet"], down: ["Not connected", "err"], error: ["Cannot start", "err"], off: ["Off", "quiet"] };
const copy = async (text, what) => {
  try {
    if (navigator.clipboard && isSecureContext) await navigator.clipboard.writeText(text);
    else { const t = h("textarea", { value: text }); document.body.append(t); t.select(); const ok = document.execCommand("copy"); t.remove(); if (!ok) throw new Error(); }
    toast(`${what} copied`);
  } catch { toast("Copying did not work here. Select the text and copy it by hand."); }
};
let paste = false, whole = false, timer;

export async function partConnection(set, reload, nice) {
  const t = await api("tunnel"), act = async (data, done) => { try { await api("tunnel", data); if (done) toast(done); reload(); } catch (e) { toast(e.message); } };
  const save = async (values, done) => { try { await api("settings", { op: "wireguard", values }); toast(done); setTimeout(reload, 800); } catch (e) { toast(e.message); reload(); } };
  const step = (n, name, ok, ...body) => h("li", { className: ok ? "done" : "" }, h("h2", {}, name, ok ? h("span", { className: "ok small" }, " ✓") : ""), ...body);

  // 1. the helper program
  const install = step(1, "Helper program", t.installed, t.installed ? h("p", { className: "small quiet" }, `wireproxy ${t.version} is installed.`) : [
    h("p", {}, "WireGuard normally needs admin rights and changes the network of the whole Pi. The small open source program wireproxy does without. It is downloaded from GitHub (4 MB) and checked against a known fingerprint. ", h("a", { href: t.page, target: "_blank", rel: "noopener noreferrer" }, "What it is")),
    t.chip ? h("button", { className: "btn main", onclick: async e => { e.target.disabled = true; e.target.textContent = "Downloading"; try { await job("tunnel", { op: "install" }); toast("Installed"); } catch (x) { toast(x.message); } reload(); } }, "Install") : h("p", { className: "err" }, "There is no version for this processor.")]);

  // 2. the address and the key
  const peer = `[Peer]\n# Aheadline\nPublicKey = ${t.key}\nAllowedIPs = ${t.address || "10.8.0.2/32"}`, mine = h("input", { type: "text", value: t.address, placeholder: "10.8.0.2/32", ariaLabel: "Address of this Pi in the tunnel", autocomplete: "off", spellcheck: false, required: true });
  const address = h("form", { className: "row addressline", onsubmit: e => { e.preventDefault(); act({ op: "address", address: mine.value }, "Address saved"); } }, h("label", {}, "Address of this Pi in the tunnel", h("span", {}, "Any free address of your WireGuard network. The server must allow the same one for this peer"), mine), h("button", { className: "btn" + (t.address ? "" : " main") }, t.address ? "Change" : "Save"));
  const text = h("textarea", { rows: 12, spellcheck: false, value: "", placeholder: "[Interface]\nPrivateKey = …\nAddress = 10.8.0.2/32\nDNS = 10.8.0.1\n\n[Peer]\nPublicKey = …\nEndpoint = vpn.example.com:51820\nAllowedIPs = 0.0.0.0/0", ariaLabel: "WireGuard configuration" });
  const keys = step(2, "Address and key", !!t.key && !!t.address, paste ? "" : address, t.key && !paste ? [
    h("p", { className: "small quiet" }, "Add this on your server as a peer:"),
    h("pre", { className: "code" }, peer),
    h("div", { className: "actions" }, h("button", { className: "btn", onclick: () => copy(t.key, "Public key") }, "Copy public key"), h("button", { className: "btn", onclick: () => copy(peer, "Peer") }, "Copy all four lines"), h("button", { className: "btn", onclick: () => confirm("Make a new key? Your server must then get the new one.") && act({ op: "key" }, "New key made") }, "New key"), h("button", { className: "btn", onclick: () => { paste = true; reload(); } }, "Paste a configuration"))] : paste ? [
    h("p", {}, "The whole text that your server or its app gives you for a new peer. It is stored on the Pi only and never shown again."), text,
    h("div", { className: "actions gap" }, h("button", { className: "btn main", onclick: async () => { if (text.value.trim()) { try { await api("tunnel", { op: "server", text: text.value }); paste = false; toast("Saved"); reload(); } catch (e) { toast(e.message); } } } }, "Save"), h("button", { className: "btn", onclick: () => { paste = false; reload(); } }, "Cancel"))] : [
    h("p", {}, "Best is a new key made here: the private part then never leaves the Pi, and you only add the public part on your server. If you already have a finished configuration, paste it."),
    h("div", { className: "actions" }, h("button", { className: "btn main", onclick: () => act({ op: "key" }, "Key made") }, "Make a key"), h("button", { className: "btn", onclick: () => { paste = true; reload(); } }, "Paste a configuration"))]);

  // 3. the server
  const field = (key, label, hint, more = {}) => h("label", {}, label, hint ? h("span", {}, hint) : "", h("input", { type: "text", name: key, value: t[key] ?? "", autocomplete: "off", spellcheck: false, ...more }));
  const server = step(3, "Server", t.complete, h("form", { className: "form", onsubmit: e => { e.preventDefault(); const v = Object.fromEntries(new FormData(e.target)); act({ op: "server", ...v, no_preshared: v.none === "on" }, "Saved"); } },
    field("server_key", "Public key of the server", "On the server: wg show, the line “public key”", { required: true }), h("div", { className: "two" }, field("endpoint", "Address of the server", "Name or IP, and the port", { placeholder: "vpn.example.com:51820", required: true }), field("dns", "DNS in the tunnel", "Empty means 1.1.1.1")),
    h("div", { className: "two" }, field("mtu", "MTU", "Empty is right in most cases", { inputMode: "numeric" }), h("label", {}, "Preshared key", h("span", {}, t.preshared ? "Saved. Leave empty to keep it" : "Only if your server uses one"), h("input", { type: "password", name: "preshared_key", autocomplete: "off" }))),
    t.preshared ? h("label", { className: "row" }, h("input", { type: "checkbox", name: "none" }), "Remove the preshared key") : "",
    h("p", { className: "small quiet" }, "The server must pass traffic on to the internet: IP forwarding and masquerading, as for any phone or laptop that surfs through it."),
    h("div", { className: "actions" }, h("button", { className: "btn main", disabled: !t.key || !t.address }, "Save"), t.key && t.address ? "" : h("span", { className: "small quiet" }, "Finish step 2 first"))),
    t.key ? h("details", { className: "gap", open: whole, ontoggle: e => { whole = e.target.open; } }, h("summary", {}, "Edit the whole client configuration as text"), editor()) : "");
  // Everything in one text, as WireGuard itself writes it. Secrets are shown as a note and stay as they are unless you replace them.
  function editor() {
    const box = h("textarea", { rows: 13, spellcheck: false, value: t.text_, ariaLabel: "Client configuration" });
    return h("div", { className: "form" }, h("p", { className: "small quiet" }, "Lines with “(kept secret)” keep the saved value. To replace one, write the new value there."), box, h("div", { className: "actions" }, h("button", { className: "btn main", onclick: async () => { try { await api("tunnel", { op: "server", text: box.value }); toast("Configuration saved"); reload(); } catch (e) { toast(e.message); } } }, "Check and save"), h("button", { className: "btn", onclick: () => { box.value = t.text_; } }, "Undo my changes")));
  }

  // 4. use it
  const [word, tone] = STATE[t.state], out = h("div", { ariaLive: "polite" }), way = r => !r ? "" : r.error ? h("span", { className: "err" }, r.error) : `${r.ip} (${r.country})`;
  const direct = new Set(t.direct), sites = t.direct.filter(x => !t.sources.map(s => s.toLowerCase()).includes(x)), ready = t.installed && t.complete;
  const use = step(4, "Use it", t.enabled && t.state === "up",
    h("label", { className: "row" }, h("input", { type: "checkbox", className: "switch", checked: t.enabled, disabled: !ready && !t.enabled, onchange: e => save({ enabled: e.target.checked }, e.target.checked ? "The sources use the tunnel" : "The sources use your home connection") }), h("b", {}, "Send the sources through the tunnel")),
    ready ? "" : h("p", { className: "small quiet" }, "Finish the steps above first."),
    t.enabled ? h("p", {}, h("b", { className: tone }, `${word}. `), t.state === "up" ? `Since ${day(t.since)}, ${clock(t.since)}. Last contact with the server ${ago(t.handshake)}. ${t.received < 1e6 ? "Less than 1 MB" : size(t.received)} received.` : t.text) : "",
    h("div", { className: "actions" }, h("button", { className: "btn", disabled: !t.enabled, onclick: async () => { out.replaceChildren(h("p", { className: "quiet" }, "Asking Cloudflare which address it sees")); try { const r = await job("tunnel/test", {}); out.replaceChildren(h("table", { className: "tight" }, h("tbody", {}, h("tr", {}, h("td", {}, "From home"), h("td", {}, way(r.home))), h("tr", {}, h("td", {}, "Through the tunnel"), h("td", {}, way(r.tunnel)))))); } catch (e) { out.replaceChildren(h("p", { className: "err" }, e.message)); } } }, "Which address do sites see?"),
      h("button", { className: "btn", disabled: t.state !== "up", onclick: compare }, "Compare all sources")), out,
    h("fieldset", { className: "gap" }, h("legend", {}, "If the tunnel is down"), [["pause", "Wait until it is back, so that your home address is not used"], ["direct", "Use the home connection meanwhile"]].map(([v, n]) => h("label", { className: "row" }, h("input", { type: "radio", name: "down", checked: t.when_down === v, onchange: () => save({ when_down: v }, "Saved") }), n))),
    h("details", { className: "gap" }, h("summary", {}, `Always from home (${plural(t.direct.length, "exception")})`), h("p", { className: "small quiet" }, "Sources that work better, or only, from your home address."),
      h("div", { className: "ticks" }, t.sources.map(s => h("label", { className: "row" }, h("input", { type: "checkbox", checked: direct.has(s.toLowerCase()), onchange: e => { direct[e.target.checked ? "add" : "delete"](s.toLowerCase()); save({ direct: [...direct] }, "Saved"); } }), nice(s)))),
      sites.length ? h("p", { className: "small" }, "Single sites: ", sites.map((s, i) => [i ? ", " : "", s, " ", h("button", { className: "link small", onclick: () => { direct.delete(s); save({ direct: [...direct] }, `${s} uses the tunnel again`); } }, "remove")])) : ""));
  async function compare() {
    out.replaceChildren(h("p", { className: "quiet" }, "Trying every source both ways. This takes two or three minutes."));
    try {
      const r = await job("tunnel/compare", {}), sitesOf = [...new Set(r.only_home.map(x => x.part ? x.site : x.source.toLowerCase()).filter(Boolean))];
      out.replaceChildren(h("p", {}, `${r.both} of ${r.tried} work both ways, ${r.neither} neither way. `, r.only_tunnel.length ? `${r.only_tunnel.length} work only through the tunnel.` : ""),
        r.only_home.length ? [h("p", {}, h("b", {}, `${plural(r.only_home.length, "source")} ${r.only_home.length === 1 ? "works" : "work"} only from home:`)), h("ul", { className: "small" }, r.only_home.map(x => h("li", {}, x.part || nice(x.source), h("span", { className: "quiet" }, `, ${x.tunnel}`)))), h("button", { className: "btn main", onclick: () => save({ direct: [...new Set([...t.direct, ...sitesOf])] }, "These use the home connection from now on") }, "Read these from home")] : h("p", { className: "ok" }, "Nothing is lost through the tunnel."));
    } catch (e) { out.replaceChildren(h("p", { className: "err" }, e.message)); }
  }

  clearTimeout(timer);
  if (t.enabled && t.state === "starting") timer = setTimeout(() => { if ($(".tunnel") && !$(".tunnel").contains(document.activeElement)) reload(); }, 3000);
  const q = t.requests;
  const mail = h("input", { type: "text", value: set.contact, autocomplete: "off", ariaLabel: "Contact", placeholder: "email or web address" });
  return [title("Connection", "How Aheadline reaches the sites it reads."),
    h("h2", {}, "How it introduces itself"), h("form", { className: "row addressline", onsubmit: async e => { e.preventDefault(); try { await api("settings", { op: "contact", email: mail.value.trim() }); toast("Saved"); setTimeout(reload, 800); } catch (x) { toast(x.message); } } }, h("label", {}, "Contact", h("span", {}, "An email or web address. Every site sees it in the log, so it can write to you instead of blocking you. It is stored only in your settings and may be empty, but Wikipedia, Wikidata and the SEC ask for one"), mail), h("button", { className: "btn" }, "Save")),
    h("h2", { className: "group" }, "How much it asks"), h("p", {}, q.requests ? `${plural(q.requests, "request")} to ${plural(q.sites, "site")} since midnight or the last start, ${q.refused ? `${q.refused} refused` : "none refused"}.` : "No request yet.", " Aheadline says who it is, leaves pauses, asks quiet feeds less often, and waits when a site says no or asks for a break. That is what keeps your address welcome."),
    q.most.length ? h("details", {}, h("summary", {}, "The sites asked most"), h("table", { className: "tight small" }, h("tbody", {}, q.most.map(x => h("tr", {}, h("td", {}, x.site), h("td", { className: "num" }, x.asked), h("td", { className: "num quiet" }, x.refused ? `${x.refused} refused` : "")))))) : "",
    h("h2", { className: "group" }, "Through your own WireGuard server"), h("p", {}, "Optional. The sites then see the address of your server instead of your home. Only the sources of Aheadline use it. This page, SSH, the language model and messages to your phone stay as they are."),
    h("p", { className: "note" }, "Worth knowing: many news sites trust the address of a cloud server less than a home address, so some sources may refuse. “Compare all sources” finds them, and you can read those from home. If a site refuses automated readers, Aheadline accepts that and does not try another address."),
    h("ol", { className: "tunnel" }, install, keys, server, use),
    t.key || t.server_key ? h("p", { className: "actions" }, h("button", { className: "link small", onclick: () => confirm("Delete the keys and the server from this Pi? The tunnel is switched off.") && act({ op: "forget" }, "Everything about the tunnel is deleted") }, "Delete keys and server from this Pi")) : ""];
}
