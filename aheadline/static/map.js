// The world map: Equal Earth projection, drawn from a local file, no map service involved.
const SVG = "http://www.w3.org/2000/svg";
export const s = (tag, attrs = {}, ...kids) => {
  const el = document.createElementNS(SVG, tag);
  for (const [k, v] of Object.entries(attrs)) if (v != null) el.setAttribute(k, v);
  el.append(...kids);
  return el;
};

const A = [1.340264, -0.081106, 0.000893, 0.003796], M = Math.sqrt(3) / 2, RAD = Math.PI / 180;
let world, project;

export async function loadWorld() {
  world ??= await (await fetch(new URL("world.json", import.meta.url))).json();
  project = (lat, lon) => {
    const t = Math.asin(M * Math.sin(lat * RAD)), t2 = t * t, t6 = t2 * t2 * t2;
    const x = lon * RAD * Math.cos(t) / (M * (A[0] + 3 * A[1] * t2 + t6 * (7 * A[2] + 9 * A[3] * t2)));
    const y = t * (A[0] + A[1] * t2 + t6 * (A[2] + A[3] * t2));
    return [world.t[0] + world.k * x, world.t[1] - world.k * y];
  };
  return world;
}

const SHAPES = { plane: "M0,-10 1.6,-7 1.6,-2.5 10,2.5 10,4.6 1.6,2 1.2,7 3.6,9 3.6,10.4 0,9.4 -3.6,10.4 -3.6,9 -1.2,7 -1.6,2 -10,4.6 -10,2.5 -1.6,-2.5 -1.6,-7Z",
  sensor: "M0,-8L8,0L0,8L-8,0Z", force: "M0,-10L6.5,8L0,4.5L-6.5,8Z",
  navy: "M-10,1H10L7,7.5H-7ZM-4,-1V-5H4V-1ZM-.8,-6V-10H.8V-6Z",
  ship: "M0,-10C3.6,-6 4.4,-2 4.4,2V9H-4.4V2C-4.4,-2 -3.6,-6 0,-10Z" };
export const symbol = (kind, live = true) => s("svg", { class: "symbol" + (live ? "" : " hollow"), viewBox: "-12 -12 24 24", width: 16, height: 16, "aria-hidden": "true" }, s("path", { d: SHAPES[kind] }));

// The shortest way over the globe, cut where it crosses the edge of the map.
function route(stops) {
  const parts = [[]], v = ([lat, lon]) => [Math.cos(lat * RAD) * Math.cos(lon * RAD), Math.cos(lat * RAD) * Math.sin(lon * RAD), Math.sin(lat * RAD)];
  for (let n = 0; n + 1 < stops.length; n++) {
    const a = v(stops[n]), b = v(stops[n + 1]), w = Math.acos(Math.min(1, Math.max(-1, a[0] * b[0] + a[1] * b[1] + a[2] * b[2]))), steps = Math.max(1, Math.ceil(w / RAD / 2));
    for (let i = 0; i <= steps; i++) {
      const f = i / steps, p = w < 1e-6 ? 1 - f : Math.sin((1 - f) * w) / Math.sin(w), q = w < 1e-6 ? f : Math.sin(f * w) / Math.sin(w);
      const [x, y, z] = [0, 1, 2].map(k => p * a[k] + q * b[k]), point = [Math.atan2(z, Math.hypot(x, y)) / RAD, Math.atan2(y, x) / RAD];
      if (parts.at(-1).length && Math.abs(parts.at(-1).at(-1)[1] - point[1]) > 180) parts.push([]);
      parts.at(-1).push(point);
    }
  }
  return parts.filter(p => p.length > 1).map(path).join("");
}

// Sea cables. The route is schematic, so corners are rounded, and it is cut where it crosses the edge of the map.
function cablePath(line) {
  const parts = [[]];
  let last = null;
  for (const [x, y] of line) {
    const steps = last ? Math.max(1, Math.ceil(Math.abs(x - last[0]) / 8)) : 1;
    for (let i = 1; i <= steps; i++) {
      const lon = last ? last[0] + (x - last[0]) * i / steps : x, lat = last ? last[1] + (y - last[1]) * i / steps : y, turn = Math.floor((lon + 180) / 360), here = parts.at(-1);
      if (here.length && here.turn !== turn) { const edge = turn > here.turn ? 180 : -180, before = here.at(-1); here.push([before[0] + (lat - before[0]) / 2, edge]); parts.push([[before[0] + (lat - before[0]) / 2, -edge]]); }
      parts.at(-1).turn = turn;
      parts.at(-1).push([lat, lon - 360 * turn]);
    }
    last = [x, y];
  }
  return parts.map(p => {
    const q = p.map(z => project(...z)), f = n => n.toFixed(1), mid = (a, b) => [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2];
    if (q.length < 3) return "M" + q.map(z => z.map(f).join(",")).join("L");
    let d = "M" + q[0].map(f).join(",") + "L" + mid(q[0], q[1]).map(f).join(",");
    for (let i = 1; i + 1 < q.length; i++) d += "Q" + q[i].map(f).join(",") + " " + mid(q[i], q[i + 1]).map(f).join(",");
    return d + "L" + q.at(-1).map(f).join(",");
  }).join("");
}

// The parts of a cable that lie in [south, west, north, east].
function within(lines, [south, west, north, east]) {
  const out = [];
  for (const line of lines) {
    let run = [];
    const add = ([x, y]) => { const lon = ((x + 540) % 360) - 180; if (lon >= west && lon <= east && y >= south && y <= north) run.push([x, y]); else { if (run.length > 1) out.push(run); run = []; } };
    line.forEach((p, i) => { if (!i) return add(p); const a = line[i - 1], n = Math.max(1, Math.ceil(Math.max(Math.abs(p[0] - a[0]), Math.abs(p[1] - a[1])) / .5)); for (let k = 1; k <= n; k++) add([a[0] + (p[0] - a[0]) * k / n, a[1] + (p[1] - a[1]) * k / n]); });
    if (run.length > 1) out.push(run);
  }
  return out;
}

// Railways, motorways and sea lanes: [longitude * 100, latitude * 100, then the steps from point to point].
function wayPath(rows) {
  let d = "";
  for (const r of rows) {
    let x = 0, y = 0, last = null;
    for (let i = 0; i < r.length; i += 2) {
      x += r[i]; y += r[i + 1];
      const p = project(y / 100, x / 100), jump = last && Math.abs(x - last) > 18000;
      d += `${i && !jump ? "L" : "M"}${p[0].toFixed(2)},${p[1].toFixed(2)}`;
      last = x;
    }
  }
  return d;
}
// From how many screen pixels per map unit on a kind of way is drawn: the important ones, and the others.
const WAYS = { lanes: [0, 2.6], rails: [3.4, 11], roads: [4.4, 13] };
export const ROLES = { tanker: "Refuelling plane", watch: "Airborne radar", spy: "Reconnaissance plane", bomber: "Bomber", lift: "Military transport", fighter: "Fighter jet", warship: "Warship", other: "Military aircraft" };

const path = points => "M" + points.map(p => project(...p).map(n => n.toFixed(1)).join(",")).join("L");

// Where the sun is below the horizon right now.
function nightPath(date) {
  const day = (date - Date.UTC(date.getUTCFullYear(), 0, 0)) / 864e5, hours = date.getUTCHours() + date.getUTCMinutes() / 60;
  const tilt = -23.44 * Math.cos(RAD * 360 / 365 * (day + 10)) || 0.01, noon = (12 - hours) * 15;
  const edge = [];
  for (let lon = -180; lon <= 180; lon += 3)
    edge.push([Math.atan(-Math.cos((lon - noon) * RAD) / Math.tan(tilt * RAD)) / RAD, lon]);
  const pole = tilt > 0 ? -90 : 90, side = [];
  for (let i = 0; i <= 10; i++) side.push(i / 10);
  const from = edge.at(-1)[0], to = edge[0][0];
  return path([...edge, ...side.map(f => [from + (pole - from) * f, 180]), ...side.map(f => [pole + (to - pole) * f, -180])]) + "Z";
}

const VIEWS = { all: null, north_america: [15, -130, 62, -60], europe: [34, -12, 66, 42], china: [18, 73, 52, 135], asia_pacific: [-42, 62, 48, 178],
  middle_east: [11, 24, 43, 64], latin_america: [-55, -118, 32, -34], africa: [-35, -19, 37, 52] };

export class WorldMap {
  constructor(box, { onCountry, onMark, onVehicle, onSensor, onCable, onPin, onGauge, onForce, onFleet, onPlace, tip, about, label = "World map of current stories" }) {
    if (about) this.about = about;
    Object.assign(this, { box, onCountry, onMark, onVehicle, onSensor, onCable, onPin, onGauge, onForce, onFleet, onPlace, places: [], tip, ways: {}, gauges: [], forces: null, fishes: null, pins: [], cables: [], hurt: {}, wire: null, vehicles: [], sensors: [], values: null, k: 1, x: 0, y: 0, stories: [], countries: {}, selected: null });
    const { w, h } = world;
    this.svg = s("svg", { viewBox: `0 0 ${w} ${h}`, role: "group", "aria-label": label });
    this.land = s("g");
    for (let lat = -30; lat <= 60; lat += 30) this.land.append(s("path", { class: "grid", d: path(Array.from({ length: 61 }, (_, i) => [lat, i * 6 - 180])) }));
    for (let lon = -150; lon <= 150; lon += 30) this.land.append(s("path", { class: "grid", d: path(Array.from({ length: 30 }, (_, i) => [-58 + i * 4.9, lon])) }));
    const rim = Array.from({ length: 87 }, (_, i) => -86 + i * 2);
    this.land.append(s("path", { class: "edge", d: path([...rim.map(y => [y, 180]), ...rim.reverse().map(y => [y, -180])]) + "Z" }));
    this.shapes = {};
    for (const [cc, d] of Object.entries(world.paths)) {
      const p = this.shapes[cc] = s("path", { class: "country", d, "data-cc": cc });
      this.land.append(p);
    }
    this.night = s("path", { class: "night" });
    this.seas = s("g");
    this.marks = s("g");
    this.land.append(this.night);
    this.lines = s("g");
    this.wires = s("g", { class: "wires" });
    this.wires.style.display = "none";
    this.ground = s("g", { class: "ways" });
    this.traffic = s("g", { class: "traffic" });
    this.svg.append(this.land, this.ground, this.wires, this.lines, this.traffic, this.seas, this.marks);
    const button = (label, text, act) => Object.assign(document.createElement("button"), { textContent: text, ariaLabel: label, title: label, onclick: act });
    const zoom = Object.assign(document.createElement("div"), { className: "zoom" });
    zoom.append(button("Zoom in", "+", () => this.zoomBy(1.7)), button("Zoom out", "−", () => this.zoomBy(1 / 1.7)), button("Whole world", "⤢", () => this.view("all")));
    box.replaceChildren(this.svg, zoom);
    this.listen();
    new ResizeObserver(() => this.draw()).observe(box);
  }

  listen() {
    const { svg } = this, at = e => {
      const r = svg.getBoundingClientRect(), f = world.w / r.width;
      return [(e.clientX - r.left) * f, (e.clientY - r.top) * f];
    };
    svg.addEventListener("click", e => {
      const cc = e.target.dataset?.cc;
      if (cc && !this.moved) this.onCountry(cc);
    });
    svg.addEventListener("pointermove", e => {
      const cc = e.target.dataset?.cc, fish = e.pointerType === "mouse" && !this.fingers.size && !e.target.closest?.(".mark") && this.fishNear(e);
      if (fish) this.tip(e, [fish[4] || "Ship without a name", `${fish[3] === "t" ? "Tanker" : "Freighter"}, ${fish[6]} knots${fish[5] ? `, to ${fish[5]}` : ""}`]);
      else if (cc && e.pointerType === "mouse" && !this.fingers.size) this.tip(e, this.about(cc)); else if (!e.target.closest?.(".mark")) this.tip();
    });
    svg.addEventListener("pointerleave", () => this.tip());
    svg.addEventListener("wheel", e => {          // pinch on a trackpad, or Ctrl and wheel; plain scrolling scrolls the page
      if (!e.ctrlKey && !e.metaKey) return;
      e.preventDefault();
      this.zoomBy(Math.exp(-e.deltaY / 150), at(e));
    }, { passive: false });
    this.fingers = new Map();
    const lift = e => { this.fingers.delete(e.pointerId); };
    svg.addEventListener("pointerdown", e => { this.fingers.set(e.pointerId, at(e)); this.moved = false; });
    addEventListener("pointerup", lift);
    addEventListener("pointercancel", lift);
    svg.addEventListener("pointermove", e => {
      const before = this.fingers.get(e.pointerId);
      if (!before) return;
      const now = at(e), others = [...this.fingers].filter(([id]) => id !== e.pointerId).map(([, p]) => p);
      if (others.length) {
        const d = p => Math.hypot(p[0] - others[0][0], p[1] - others[0][1]);
        this.zoomBy(d(now) / (d(before) || 1), others[0]);
        this.moved = true;
      } else if (this.k > 1) {
        const dx = now[0] - before[0], dy = now[1] - before[1];
        if (Math.hypot(dx, dy) > 3 || this.moved) {
          this.moved = true;
          this.set(this.k, this.x + dx, this.y + dy);
        } else return;
      }
      this.fingers.set(e.pointerId, now);
    });
  }

  about(cc) {
    if (!this.names) return null;                    // the stories are still on their way
    const c = this.countries[cc], name = this.names[cc]?.n ?? cc;
    return [name, c ? `${c.stories} ${c.stories === 1 ? "story" : "stories"}, ${c.articles} articles` : "Nothing notable in this window"];
  }

  set(k, x, y) {
    this.k = Math.min(14, Math.max(1, k));
    this.x = Math.min(0, Math.max(world.w * (1 - this.k), x));
    this.y = Math.min(0, Math.max(world.h * (1 - this.k), y));
    this.draw();
  }
  where(lat, lon) { return project(lat, lon); }
  near(lat, lon, k) { const [x, y] = project(lat, lon); this.set(k, world.w / 2 - k * x, world.h / 2 - k * y); }
  middle() { return world.h / 2; }
  zoomBy(f, [px, py] = [world.w / 2, world.h / 2]) {
    const k = Math.min(14, Math.max(1, this.k * f)), r = k / this.k;
    this.set(k, px - (px - this.x) * r, py - (py - this.y) * r);
  }
  view(region) {
    const v = VIEWS[region];
    if (!v) return this.set(1, 0, 0);
    const pts = [[v[0], v[1]], [v[0], v[3]], [v[2], v[1]], [v[2], v[3]], [(v[0] + v[2]) / 2, v[1]], [(v[0] + v[2]) / 2, v[3]]].map(p => project(...p));
    const xs = pts.map(p => p[0]), ys = pts.map(p => p[1]), x0 = Math.min(...xs), x1 = Math.max(...xs), y0 = Math.min(...ys), y1 = Math.max(...ys);
    const k = Math.min(world.w / (x1 - x0), world.h / (y1 - y0)) * .96;
    this.set(k, world.w / 2 - k * (x0 + x1) / 2, world.h / 2 - k * (y0 + y1) / 2);
  }

  // Show the whole route of a ship or plane.
  fit(vehicles) {
    const pts = vehicles.flatMap(v => [...(v.info.route ?? []).map(a => [a.lat, a.lon]), ...v.track, ...(v.lat != null ? [[v.lat, v.lon]] : [])]).map(p => project(...p));
    if (!pts.length) return;
    const xs = pts.map(p => p[0]), ys = pts.map(p => p[1]), x0 = Math.min(...xs), x1 = Math.max(...xs), y0 = Math.min(...ys), y1 = Math.max(...ys);
    const k = Math.min(6, world.w / (x1 - x0 + 1), world.h / (y1 - y0 + 1)) * .6;
    this.set(k, world.w / 2 - k * (x0 + x1) / 2, world.h / 2 - k * (y0 + y1) / 2);
  }

  // Colour every country by a value: values = {DE: {step: 0-4, text: "87"}}
  paint({ values, names, selected }) {
    Object.assign(this, { values, names, selected });
    for (const [cc, p] of Object.entries(this.shapes))
      p.setAttribute("class", `country ${values[cc] ? "v" + values[cc].step : "v"}${cc === selected ? " on" : ""}`);
    this.draw();
  }

  // kind: lanes, rails or roads. rows: {1: important ones, 2: others}, or null to take them away.
  setWay(kind, rows) {
    this.ways[kind]?.forEach(p => p.remove());
    delete this.ways[kind];
    if (rows) this.ways[kind] = ["1", "2"].map(n => { const p = s("path", { class: `way ${kind} w${n}`, d: wayPath(rows[n] ?? []) }); this.ground.append(p); return p; });
    this.draw();
  }

  // Ships under way as small arrows, all in one line, so that thousands are no problem.
  setTraffic(ships) { this.fishes = ships; this.fishAt = 0; this.draw(); }
  drawTraffic(scale) {
    const on = this.fishes?.length && scale >= 7;
    this.traffic.style.display = on ? "" : "none";
    if (!on || this.fishAt === this.k) return;
    this.fishAt = this.k;
    const r = 5 / scale, d = { t: "", c: "" };
    for (const [lat, lon, cog, kind] of this.fishes) {
      const [x, y] = project(lat, lon), a = (cog ?? 0) * RAD, at = (dx, dy) => `${(x + (dx * Math.cos(a) - dy * Math.sin(a)) * r).toFixed(3)},${(y + (dx * Math.sin(a) + dy * Math.cos(a)) * r).toFixed(3)}`;
      d[kind] += `M${at(0, -1)}L${at(.55, .8)}L${at(-.55, .8)}Z`;
    }
    this.traffic.replaceChildren(s("path", { class: "fish c", d: d.c }), s("path", { class: "fish t", d: d.t }));
  }
  fishNear(e) {                                     // the ship under the pointer
    if (this.traffic.style.display === "none" || !this.fishes) return null;
    const r = this.svg.getBoundingClientRect(), f = world.w / r.width, mx = ((e.clientX - r.left) * f - this.x) / this.k, my = ((e.clientY - r.top) * f - this.y) / this.k;
    let best = null, close = 8 * f / this.k;
    for (const x of this.fishes) { const [a, b] = project(x[0], x[1]), d = Math.hypot(a - mx, b - my); if (d < close) { close = d; best = x; } }
    return best;
  }

  // list: all cables, once. After that only their state changes.
  setCables(list) {
    this.cables = list;
    this.ropes = {};
    const order = [...list].sort((a, b) => a.t.localeCompare(b.t));
    this.wires.replaceChildren(...order.map(c => {
      const d = c.l.map(cablePath).join(""), g = this.ropes[c.n] = s("g", { class: "cable " + c.t }, s("path", { class: "rope", d }), s("path", { class: "hot" }), s("path", { class: "grab", d }));
      g.addEventListener("click", e => { e.stopPropagation(); if (!this.moved) this.onCable(c.n); });
      g.addEventListener("pointermove", e => { if (e.pointerType === "mouse" && !this.fingers.size) { e.stopPropagation(); const x = this.hurt[c.n]; this.tip(e, [c.n, x ? (x.fixed ? "Reported as repaired" : x.how === "named" ? "Damage reported" : `Damage reported in this area${x.sea ? `, ${x.sea}` : ""}. This cable could be meant`) : `${c.t === "power" ? "Power cable" : "Undersea cable"}, ${c.at.length} landing points`]); } });
      return g;
    }));
  }
  markCables(show, hurt, chosen) {
    this.hurt = Object.fromEntries(hurt.map(x => [x.name, x]));
    this.wire = chosen;
    this.wires.style.display = show || chosen ? "" : "none";
    for (const [name, g] of Object.entries(this.ropes ?? {})) {
      const x = this.hurt[name], c = this.cables.find(c => c.n === name), part = x?.how === "near" && x.box && !x.fixed;      // only the area is known, so only that part lights up
      g.children[1].setAttribute("d", part ? within(c.l, x.box).map(cablePath).join("") : "");
      g.setAttribute("class", `cable ${c.t}${x && !part ? ` h${x.level}` : ""}${name === chosen ? " on" : ""}${chosen && name !== chosen ? " far" : ""}`);
      if (x || name === chosen) this.wires.append(g);        // on top of the others
    }
  }

  update({ stories, countries, names, selected, vehicles = [], sensors = [], focus = false, groups = null, pins = [], gauges = [], forces = null, places = [] }) {
    Object.assign(this, { stories, countries, names, selected, vehicles, sensors, focus, groups, pins, gauges, forces, places });
    this.lines.replaceChildren(...(forces?.planes ?? []).filter(p => p.track.length > 2).map(p => s("path", { class: "track force", d: route(p.track) })), ...vehicles.flatMap(v => [
      (v.live || focus || v.info.emergency) && v.info.route?.length > 1 && s("path", { class: "route" + (v.info.emergency ? " distress" : ""), d: route(v.info.route.map(a => [a.lat, a.lon])) }),
      v.track.length > 1 && s("path", { class: "track" + (v.info.emergency ? " distress" : ""), d: route(v.track) }),
      v.info.landed && v.track.length && s("path", { class: "track distress", d: route([v.track.at(-1), [v.info.landed.lat, v.info.landed.lon]]) })].filter(Boolean)));
    const steps = [2, 6, 15];
    for (const [cc, p] of Object.entries(this.shapes)) {
      const n = countries[cc]?.stories ?? 0;
      p.setAttribute("class", `country${n ? " l" + (steps.filter(x => n >= x).length) : ""}${cc === selected ? " on" : ""}`);
    }
    this.night.setAttribute("d", nightPath(new Date()));
    this.draw();
  }

  draw() {
    const width = this.box.clientWidth;
    if (!width || !this.names) return;
    const px = world.w / width;                   // one screen pixel in map units
    this.land.setAttribute("transform", `translate(${this.x} ${this.y}) scale(${this.k})`);
    this.lines.setAttribute("transform", `translate(${this.x} ${this.y}) scale(${this.k})`);
    this.wires.setAttribute("transform", `translate(${this.x} ${this.y}) scale(${this.k})`);
    for (const g of [this.ground, this.traffic]) g.setAttribute("transform", `translate(${this.x} ${this.y}) scale(${this.k})`);
    const scale = this.k / px;                      // screen pixels per map unit
    for (const [kind, parts] of Object.entries(this.ways)) parts.forEach((p, n) => { p.style.display = scale >= WAYS[kind][n] ? "" : "none"; });
    this.drawTraffic(scale);
    this.box.classList.toggle("zoomed", this.k > 1);
    const screen = (lat, lon) => { const [x, y] = project(lat, lon); return [x * this.k + this.x, y * this.k + this.y]; };

    if (this.values) return this.drawValues(screen, px);

    const seas = this.k < 1.6 && width > 640 ? [["Pacific Ocean", 5, -140], ["Atlantic Ocean", 24, -42], ["Indian Ocean", -22, 78], ["Southern Ocean", -54, 20]] : [];
    this.seas.replaceChildren(...seas.map(([name, lat, lon]) => {
      const [x, y] = screen(lat, lon), t = s("text", { class: "sea", x, y }, name);
      t.style.fontSize = 12 * px + "px";
      return t;
    }));

    // Stories close to each other on the screen share one mark. Zooming in separates them.
    // If only the country is known, there is no spot: those share one square badge per country.
    const spots = [], loose = {};
    for (const st of this.stories) {
      if (st.lat == null) { if (st.country && this.names[st.country]) (loose[st.country] ??= []).push(st); continue; }
      const [x, y] = screen(st.lat, st.lon);
      const near = spots.find(c => Math.hypot(c.x - x, c.y - y) < 22 * px);
      if (near) near.stories.push(st); else spots.push({ x, y, stories: [st] });
    }
    for (const c of spots) {
      const sum = c.stories.reduce((n, st) => n + st.outlets, 0);
      c.r = Math.min(30, 5 + 1.7 * Math.sqrt(sum)) * px * (width < 640 ? .75 : 1);
    }
    spots.sort((a, b) => b.r - a.r);
    const taken = spots.map(c => [c.x - c.r, c.y - c.r, c.x + c.r, c.y + c.r]);
    for (const v of this.vehicles) if (v.live) { const [x, y] = screen(v.lat, v.lon); taken.push([x - 9 * px, y - 9 * px, x + (14 + 7 * v.name.length) * px, y + 9 * px]); }
    const pins = this.placePins(screen, px);
    for (const p of pins) taken.push([p.x - 12 * px, p.y - 12 * px, p.x + 12 * px, p.y + 14 * px]);
    if (this.focus) for (const a of this.vehicles.flatMap(v => v.info.route ?? [])) { const [x, y] = screen(a.lat, a.lon); taken.push([x - 4 * px, y - 9 * px, x + 38 * px, y + 9 * px]); }
    const extra = [...this.drawGauges(screen, px, scale, taken), ...this.drawForces(screen, px, scale, taken)];        // they keep their place, badges and names go around them
    let labels = width < 640 ? 5 : 12;
    const used = new Set(), free = b => !taken.some(t => !(b[2] < t[0] || b[0] > t[2] || b[3] < t[1] || b[1] > t[3]));
    // The countries that matter most come first. The others show up when you zoom in; their colour already tells that there is news.
    const weight = l => l.reduce((n, st) => n + st.outlets, 0), room = (width < 640 ? 16 : 45) * this.k ** 1.6;
    const all = cc => Math.max(loose[cc].length, this.groups ? [...this.groups].reduce((n, g) => n + (this.countries[cc]?.loose?.[g] ?? 0), 0) : 0);
    const badges = Object.entries(loose).map(([cc, list]) => [cc, list, weight(list)]).sort((a, b) => b[2] - a[2]).filter(([cc], i) => i < room || cc === this.selected).flatMap(([cc, list]) => {
      const total = all(cc), [x0, y0] = screen(this.names[cc].lat, this.names[cc].lon), text = String(total), w = (12 + 7 * text.length) * px, t = 9 * px;
      // Beside the marks of known places, never on top of them. In a crowd the smaller countries wait until you zoom in.
      const at = [[0, 0], [0, 26], [26, 0], [-26, 0], [0, -26], [24, 24], [-24, 24], [40, 0], [0, 42]].map(([dx, dy]) => [x0 + dx * px, y0 + dy * px]).find(([x, y]) => free([x - w / 2, y - t, x + w / 2, y + t]));
      if (!at || x0 < 0 || y0 < 0 || x0 > world.w || y0 > world.h) return [];
      const [x, y] = at, name = this.names[cc].n, top = list[0];
      taken.push([x - w / 2 - 2 * px, y - t - 2 * px, x + w / 2 + 2 * px, y + t + 2 * px]);
      const label = s("text", { class: "n", y: 4 * px }, text);
      label.style.fontSize = 11 * px + "px";
      const g = s("g", { class: `mark g-${top.group}`, transform: `translate(${x} ${y})`, tabindex: 0, role: "button", "aria-label": `${name}: ${total} ${total === 1 ? "story" : "stories"} without an exact place, first: ${top.title}` });
      if (list.some(st => st.talked)) g.append(s("rect", { class: "ring", x: -w / 2 - 3.5 * px, y: -t - 3.5 * px, width: w + 7 * px, height: 2 * t + 7 * px, rx: 6 * px, "vector-effect": "non-scaling-stroke" }));
      g.append(s("rect", { class: "badge", x: -w / 2, y: -t, width: w, height: 2 * t, rx: 4 * px, "vector-effect": "non-scaling-stroke" }), label);
      const out = w / 2 + 4 * px, box = [x + out, y - 8 * px, x + out + name.length * 7 * px, y + 8 * px];
      if (labels > 0 && !used.has(name) && box[2] < world.w && free(box)) {
        labels--; used.add(name); taken.push(box);
        const n = s("text", { x: out, y: 4 * px }, name);
        n.style.fontSize = 12 * px + "px"; n.style.strokeWidth = 3.5 * px + "px";
        g.append(n);
      }
      const open = () => this.onMark(list);
      g.addEventListener("click", e => { e.stopPropagation(); if (!this.moved) open(); });
      g.addEventListener("keydown", e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); open(); } });
      g.addEventListener("pointermove", e => { if (e.pointerType === "mouse") { e.stopPropagation(); this.tip(e, [top.title, `${total > 1 ? `and ${total - 1} more ` : ""}somewhere in ${name}, the exact place is not known`]); } });
      return [g];
    });
    this.marks.replaceChildren(...this.drawPlaces(screen, px), ...badges, ...spots.map(c => {
      const top = c.stories[0], name = this.names[top.country]?.n ?? "";
      const g = s("g", { class: `mark g-${top.group}`, transform: `translate(${c.x} ${c.y})`, tabindex: 0, role: "button",
        "aria-label": `${name}: ${c.stories.length} ${c.stories.length === 1 ? "story" : "stories"}, first: ${top.title}` });
      if (c.stories.some(st => st.talked)) g.append(s("circle", { class: "ring", r: c.r + 3.5 * px, "vector-effect": "non-scaling-stroke" }));
      g.append(s("circle", { class: "dot", r: c.r, "vector-effect": "non-scaling-stroke" }));
      if (c.stories.length > 1 && c.r > 8 * px) {
        const n = s("text", { class: "n", y: 4 * px }, String(c.stories.length));
        n.style.fontSize = 11 * px + "px";
        g.append(n);
      }
      const out = c.r + (c.stories.some(st => st.talked) ? 5 * px : 0), wide = name.length * 7 * px, right = [c.x + out + 3 * px, c.y - 8 * px, c.x + out + 6 * px + wide, c.y + 8 * px];
      if (labels > 0 && name && !used.has(name) && right[2] < world.w && c.x > 0 && c.y > 0 && c.y < world.h && taken.filter(t => !(right[2] < t[0] || right[0] > t[2] || right[3] < t[1] || right[1] > t[3])).length === 0) {
        labels--; used.add(name); taken.push(right);
        const t = s("text", { x: out + 5 * px, y: 4 * px }, name);
        t.style.fontSize = 12 * px + "px"; t.style.strokeWidth = 3.5 * px + "px";
        g.append(t);
      }
      const open = () => this.onMark(c.stories);
      g.addEventListener("click", e => { e.stopPropagation(); if (!this.moved) open(); });
      g.addEventListener("keydown", e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); open(); } });
      g.addEventListener("pointermove", e => { if (e.pointerType === "mouse") { e.stopPropagation(); this.tip(e, [top.title, c.stories.length > 1 ? `and ${c.stories.length - 1} more here` : `${top.outlets} ${top.outlets === 1 ? "outlet" : "outlets"}`]); } });
      return g;
    }), ...extra, ...this.drawSensors(screen, px), ...this.drawVehicles(screen, px), ...this.drawLandings(screen, px), ...pins.map(p => this.drawPin(p, px)));
  }

  // The numbers of the lines above the map. They stand beside the place, so that its own mark stays visible.
  placePins(screen, px) {
    const out = [];
    for (const p of this.pins) {
      const c = p.lat != null ? p : this.names[p.country];
      if (!c) continue;
      const [x0, y0] = screen(c.lat, c.lon), at = [[0, -25], [21, -19], [-21, -19], [26, 0], [-26, 0], [0, 27]].map(([a, b]) => [x0 + a * px, y0 + b * px]).find(([x, y]) => !out.some(o => Math.hypot(o.x - x, o.y - y) < 25 * px)) ?? [x0, y0 - 25 * px];
      out.push({ ...p, x: at[0], y: at[1], x0, y0 });
    }
    return out;
  }
  drawPin(p, px) {
    const n = s("text", { y: 4.6 * px }, String(p.n)), g = s("g", { class: "mark pin", transform: `translate(${p.x} ${p.y})`, tabindex: 0, role: "button", "aria-label": `${p.n}: ${p.text}` },
      s("line", { x1: 0, y1: 0, x2: p.x0 - p.x, y2: p.y0 - p.y, "vector-effect": "non-scaling-stroke" }), s("circle", { r: 11.5 * px, "vector-effect": "non-scaling-stroke" }), n);
    g.dataset.n = p.n;
    n.style.fontSize = 13 * px + "px";
    const open = () => this.onPin(p);
    g.addEventListener("click", e => { e.stopPropagation(); if (!this.moved) open(); });
    g.addEventListener("keydown", e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); open(); } });
    g.addEventListener("pointermove", e => { if (e.pointerType === "mouse") { e.stopPropagation(); this.tip(e, [p.text, p.why]); } });
    return g;
  }

  // Where the chosen cable comes ashore.
  drawLandings(screen, px) {
    const c = this.wire && this.cables.find(x => x.n === this.wire);
    if (!c) return [];
    const taken = [];
    return c.at.map(([name, , lat, lon]) => {
      const [x, y] = screen(lat, lon), box = [x, y - 8 * px, x + (12 + name.length * 7) * px, y + 8 * px], g = s("g", { class: "mark port", transform: `translate(${x} ${y})` }, s("circle", { r: 3.5 * px }));
      if (!taken.some(t => !(box[2] < t[0] || box[0] > t[2] || box[3] < t[1] || box[1] > t[3]))) { taken.push(box); const t = s("text", { x: 7 * px, y: 4 * px }, name); t.style.fontSize = 12 * px + "px"; t.style.strokeWidth = 3.5 * px + "px"; g.append(t); }
      return g;
    });
  }

  // Bring a cable into the picture.
  fitCable(name) {
    const c = this.cables.find(x => x.n === name);
    if (!c) return;
    const pts = c.l.flat().map(([lon, lat]) => project(lat, ((lon + 540) % 360) - 180)), xs = pts.map(p => p[0]), ys = pts.map(p => p[1]), x0 = Math.min(...xs), x1 = Math.max(...xs), y0 = Math.min(...ys), y1 = Math.max(...ys);
    const k = Math.min(9, world.w / (x1 - x0 + 1) * .72, world.h / (y1 - y0 + 1) * .62);
    this.set(k, world.w / 2 - k * (x0 + x1) / 2, world.h / 2 - k * (y0 + y1) / 2);
  }

  _open(g, act, lines) {                            // the same behaviour for every mark
    g.addEventListener("click", e => { e.stopPropagation(); if (!this.moved) act(); });
    g.addEventListener("keydown", e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); act(); } });
    g.addEventListener("pointermove", e => { if (e.pointerType === "mouse") { e.stopPropagation(); this.tip(e, lines()); } });
    return g;
  }

  // Regions with your own places: a square as large as their number. What lies on top of each other becomes one until you zoom in.
  drawPlaces(screen, px) {
    const groups = [], big = this.places.big;
    for (const x of this.places) {
      const [cx, cy] = screen(x.lat, x.lon);
      if (cx < -10 || cy < -10 || cx > world.w + 10 || cy > world.h + 10) continue;
      const near = groups.find(g => Math.hypot(g.cx - cx, g.cy - cy) < (big ? 15 : 9) * px && (g.level > 1) === ((x.level ?? 0) > 1));
      if (near) { near.n += x.n; near.level = Math.max(near.level, x.level ?? 0); near.all.push(x); } else groups.push({ cx, cy, n: x.n, level: x.level ?? 0, all: [x] });
    }
    return groups.sort((a, b) => a.level - b.level || a.n - b.n).map(g => {
      const r = Math.min(big ? 13 : 8, (big ? 4 : 2.6) + Math.sqrt(g.n) * (big ? .95 : .5)) * px, one = g.all.length === 1, top = [...g.all].sort((a, b) => (b.level ?? 0) - (a.level ?? 0) || b.n - a.n)[0];
      const name = one ? top.name : `${top.name} and ${g.all.length - 1} more`, m = s("g", { class: `mark place l${g.level}${big ? " big" : ""}`, transform: `translate(${g.cx} ${g.cy})`, tabindex: 0, role: "button", "aria-label": `${name}: ${g.n} places` });
      m.append(s("rect", { x: -r, y: -r, width: 2 * r, height: 2 * r, rx: 2 * px, "vector-effect": "non-scaling-stroke" }));
      if (big && r > 7.5 * px) { const t = s("text", { class: "n", y: 3.6 * px }, String(g.n)); t.style.fontSize = 10 * px + "px"; m.append(t); }
      return this._open(m, () => one ? this.onPlace?.(top) : this.near(top.lat, top.lon, Math.min(40, this.k * 2.6)), () => [`${name}: ${g.n} of your places`, top.hints?.length ? top.hints[0].text : one ? "Nothing unusual there now" : "Click to zoom in"]);
    });
  }

  // Readings against their usual value: a ring that is as full as the reading, coloured when it is unusual.
  drawGauges(screen, px, scale, taken = []) {
    const out = [], wide = text => (14 + 6.7 * text.length) * px;
    for (const x of this.gauges) {
      const r = (x.level ? 9 + x.level : 7) * px;
      let [cx, cy] = screen(x.lat, x.lon);
      if (cx < -20 || cy < -20 || cx > world.w + 20 || cy > world.h + 20) continue;
      const hits = b => taken.some(t => !(b[2] < t[0] || b[0] > t[2] || b[3] < t[1] || b[1] > t[3]));
      // Beside the story there, if one is in the way. Otherwise zooming in separates them; the furthest from normal come first.
      const at = (x.level > 1 && !x.dot ? [[0, 0], [22, 0], [-22, 0], [0, 22], [0, -22], [34, 14]] : [[0, 0]]).map(([a, b]) => [cx + a * px, cy + b * px]).find(([a, b]) => !hits([a - r, b - r, a + r, b + r]));
      if (!at) continue;
      [cx, cy] = at;
      taken.push([cx - r, cy - r, cx + r, cy + r]);
      const share = x.dot ? null : x.usual ? Math.min(1, x.value / x.usual) : null, c = 2 * Math.PI * (r - 2 * px);
      const g = s("g", { class: `mark gauge l${x.level} ${x.way > 0 ? "up" : "down"}${x.learning ? " learning" : ""}${x.dot ? " " + x.dot : ""}`, transform: `translate(${cx} ${cy})`, tabindex: 0, role: "button", "aria-label": x.title }, s("circle", { class: "back", r }));
      if (share != null) { const ring = s("circle", { class: "ringfill", r: r - 2 * px, transform: "rotate(-90)", "stroke-dasharray": `${c * share} ${c}` }); ring.style.strokeWidth = 3.4 * px + "px"; g.append(ring); } else g.append(s("circle", { class: "fill", r: r - 3 * px }));
      const text = x.label ?? "", b = [cx + r + px, cy - 8 * px, cx + r + wide(text), cy + 8 * px];
      if (text && (x.level > 1 || scale > 5 || x.dot) && !hits(b)) { taken.push(b); const t = s("text", { x: r + 4 * px, y: 4 * px }, text); t.style.fontSize = 12 * px + "px"; t.style.strokeWidth = 3.5 * px + "px"; g.append(t); }
      out.push(this._open(g, () => this.onGauge?.(x), () => [x.title, x.learning ? "The usual value is still being learned" : x.text ?? ""]));
    }
    return out.reverse();                           // the important ones on top
  }

  // Military planes that transmit their position, and the sea areas where the last report places the US Navy.
  drawForces(screen, px, scale, taken = []) {
    if (!this.forces) return [];
    const near = scale >= 3.2 || this.forces.always;
    const free = b => !taken.some(t => !(b[2] < t[0] || b[0] > t[2] || b[3] < t[1] || b[1] > t[3])), label = (g, text, x, cx, cy) => {
      const b = [cx + x + px, cy - 8 * px, cx + x + 6.8 * text.length * px, cy + 8 * px];
      if (!free(b)) return;
      taken.push(b);
      const t = s("text", { x, y: 4 * px }, text); t.style.fontSize = 12 * px + "px"; t.style.strokeWidth = 3.5 * px + "px"; g.append(t);
    };
    const fleet = this.forces.fleet.map(f => {
      const [x0, y0] = screen(f.lat, f.lon), first = f.ships[0], more = f.ships.length - 1, hits = ([a, b]) => taken.some(t => !(a + 11 * px < t[0] || a - 11 * px > t[2] || b + 11 * px < t[1] || b - 11 * px > t[3]));
      const [cx, cy] = [[0, 0], [0, 24], [26, 0], [-26, 0], [0, -24], [30, 24], [-30, 24]].map(([a, b]) => [x0 + a * px, y0 + b * px]).find(p => !hits(p)) ?? [x0, y0];       // only the sea area is known, so it may move a little
      taken.push([cx - 12 * px, cy - 12 * px, cx + 12 * px, cy + 12 * px]);
      const g = s("g", { class: "mark fleet" + (f.old ? " old" : ""), transform: `translate(${cx} ${cy})`, tabindex: 0, role: "button", "aria-label": `US Navy, ${f.place}: ${f.ships.length} ships` }, s("circle", { r: 12 * px }), s("path", { d: SHAPES.navy, transform: `scale(${.8 * px})` }));
      if (near || first.kind === "Aircraft carrier") label(g, `${first.name.replace(/^USS /, "")}${more ? ` +${more}` : ""}`, 15 * px, cx, cy);
      return this._open(g, () => this.onFleet?.(f), () => [`${f.place}: ${f.ships.length} US Navy ${f.ships.length === 1 ? "ship" : "ships"}`, `${f.ships.slice(0, 5).map(x => x.name).join(", ")}${more > 4 ? " …" : ""}. Reported area, not the exact place`]);
    });
    if (!near) return fleet;
    return [...fleet, ...this.forces.planes.flatMap(p => {
      const [cx, cy] = screen(p.lat, p.lon), ship = p.role === "warship";
      if (cx < 0 || cy < 0 || cx > world.w || cy > world.h) return [];
      const g = s("g", { class: `mark force ${p.role}`, transform: `translate(${cx} ${cy})`, tabindex: 0, role: "button", "aria-label": `${ROLES[p.role]} ${p.name}` }, s("circle", { r: 9 * px }), s("path", { d: SHAPES[ship ? "ship" : "force"], transform: `scale(${.62 * px}) rotate(${p.heading ?? 0})` }));
      if (scale > 6) label(g, p.name, 11 * px, cx, cy);
      return [this._open(g, () => this.onForce?.(p), () => [`${p.name}, ${ROLES[p.role].toLowerCase()}`, [this.names[p.from]?.n, p.type, p.height && p.height !== "ground" ? `${Math.round(p.height * .3048 / 100) / 10} km high` : ""].filter(Boolean).join(", ")])];
    })];
  }

  drawSensors(screen, px) {
    const at = {};
    return this.sensors.flatMap(x => {
      const c = x.lat != null ? x : this.names[x.country];
      if (!c) return [];
      let [px0, py0] = screen(c.lat, c.lon);
      if (x.lat == null && x.source === "attention") return [];        // counted articles are no reading at a place; they are on the Signals page
      if (x.lat == null) { const n = at[x.country] = (at[x.country] ?? -1) + 1; px0 -= (13 + 13 * n) * px; py0 += 13 * px; }        // beside the mark of the stories there
      const g = s("g", { class: `mark sensor s${x.severity}`, transform: `translate(${px0} ${py0})`, tabindex: 0, role: "button", "aria-label": `Measured: ${x.title}` },
        s("circle", { r: 11 * px }), s("path", { d: SHAPES.sensor, transform: `scale(${(.62 + .16 * x.severity) * px})` }));
      const open = () => this.onSensor(x);
      g.addEventListener("click", e => { e.stopPropagation(); if (!this.moved) open(); });
      g.addEventListener("keydown", e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); open(); } });
      g.addEventListener("pointermove", e => { if (e.pointerType === "mouse") { e.stopPropagation(); this.tip(e, [x.title, x.means]); } });
      return [g];
    });
  }

  drawVehicles(screen, px) {
    const items = this.vehicles.filter(v => v.lat != null).slice(0, 60);
    const ports = this.focus ? this.vehicles.flatMap(v => v.info.route ?? []).map(a => {
      const [x, y] = screen(a.lat, a.lon), t = s("text", { x: 6 * px, y: 4 * px }, a.code);
      t.style.fontSize = 12 * px + "px"; t.style.strokeWidth = 3.5 * px + "px";
      return s("g", { class: "mark port", transform: `translate(${x} ${y})` }, s("circle", { r: 3 * px }), t);
    }) : [];
    return [...ports, ...items.map(v => {
      let [x, y] = screen(v.lat, v.lon);
      const g = s("g", { class: "mark vehicle" + (v.info.emergency ? " distress" : ""), transform: `translate(${x} ${y})`, tabindex: 0, role: "button", "aria-label": `${v.kind === "ship" ? "Ship" : "Flight"} ${v.name}${v.story ? ", open the story" : ""}` });
      g.append(s("circle", { r: 11 * px }), s("path", { d: SHAPES[v.kind], transform: `scale(${.8 * px}) rotate(${v.live ? v.info.heading ?? 0 : 0})` }));
      if (v.live || v.info.emergency) {
        const t = s("text", { x: 12 * px, y: 4 * px }, v.info.landed ? `${v.name}, landed in ${v.info.landed.name}` : v.name);
        t.style.fontSize = 12 * px + "px"; t.style.strokeWidth = 3.5 * px + "px";
        g.append(t);
      }
      const open = () => this.onVehicle(v);
      g.addEventListener("click", e => { e.stopPropagation(); if (!this.moved) open(); });
      g.addEventListener("keydown", e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); open(); } });
      g.addEventListener("pointermove", e => { if (e.pointerType === "mouse") { e.stopPropagation(); this.tip(e, [v.name + (v.live && v.info.route?.length > 1 ? `, ${v.info.route.map(a => a.code).join(" to ")}` : ""), v.title || (v.info.emergency ? `Emergency code ${v.info.emergency.code}. No story about it yet` : "")]); } });
      return g;
    })];
  }

  drawValues(screen, px) {
    const taken = [];
    this.marks.replaceChildren(...Object.entries(this.values).flatMap(([cc, v]) => {
      const c = this.names[cc];
      if (!c) return [];
      const [x, y] = screen(c.lat, c.lon), w = v.text.length * 4 * px + 2 * px, box = [x - w, y - 7 * px, x + w, y + 7 * px];
      if (x < 0 || y < 0 || x > world.w || y > world.h || taken.some(t => !(box[2] < t[0] || box[0] > t[2] || box[3] < t[1] || box[1] > t[3]))) return [];
      taken.push(box);
      const t = s("text", { class: "value v" + v.step, x, y: y + 4 * px }, v.text);
      t.style.fontSize = 12 * px + "px"; t.style.strokeWidth = 4 * px + "px";
      return [t];
    }));
  }
}
