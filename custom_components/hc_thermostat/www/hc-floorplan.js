// hc-floorplan.js — 0.97.0: the home's floor plan (HC setup → the home → 4. Floor plan) drawn as a plan from above
// and as a dollhouse (isometric, back walls full height, front walls cut low), coloured by each room's temperature.
// One room model in metres: rooms [{ key, name, state: "heated"|"unheated", h (ceiling, m), rects: [[x, y, w, d]],
// floor: { id, name, level } | null, temp (°C | null), wired (has a thermometer) }]. Pure functions, no DOM: the HC info
// panel and the setup panel put the returned SVG into their own pages (FP_CSS has the styles).

const { esc } = await import(new URL(`./hc-common.js${new URL(import.meta.url).search}`, import.meta.url).href);  // 0.106.0: shared (hc-common.js)
const isNum = (v) => typeof v === "number" && Number.isFinite(v);
const fmt = (v, lang, d = 1) => (isNum(v) ? v.toFixed(d).replace(".", lang === "hu" ? "," : ".") : "–");

export const FP_TXT = {
  hu: { unheated: "fűtetlen", nowire: "nincs hőmérő", noread: "nincs adat", outdoor: "Kint", now: "most" },
  en: { unheated: "unheated", nowire: "no thermometer", noread: "no reading", outdoor: "Outdoor", now: "now" },
};

// 17 °C blue → 21 °C neutral → 25 °C red; the same scale on every home, so a colour always means the same temperature
const STOPS = [[17, [61, 127, 192]], [19.4, [127, 178, 217]], [21, [232, 226, 210]], [23, [231, 154, 108]], [25, [201, 71, 47]]];
export function heat(t) {
  if (!isNum(t)) return null;
  if (t <= STOPS[0][0]) return `rgb(${STOPS[0][1]})`;
  for (let i = 1; i < STOPS.length; i++) {
    if (t <= STOPS[i][0]) {
      const [t0, c0] = STOPS[i - 1], [t1, c1] = STOPS[i], u = (t - t0) / (t1 - t0);
      return `rgb(${c0.map((c, k) => Math.round(c + (c1[k] - c) * u)).join(",")})`;
    }
  }
  return `rgb(${STOPS[STOPS.length - 1][1]})`;
}
const darkInk = (t) => isNum(t) && t >= 18.6 && t <= 24.2;

export function roomArea(r) { return (r.rects || []).reduce((s, q) => s + q[2] * q[3], 0); }
const biggest = (r) => r.rects.reduce((a, q) => (q[2] * q[3] > a[2] * a[3] ? q : a));

/** The floors of the plan, lowest first: [{ id, name, level, rooms }]. Rooms without a floor go to the lowest. */
export function floorsOf(rooms) {
  const drawn = rooms.filter((r) => (r.rects || []).length);
  const map = new Map();
  for (const r of drawn) { const k = r.floor?.id ?? null; if (!map.has(k)) map.set(k, { id: k, name: r.floor?.name || "", level: r.floor?.level ?? 0, rooms: [] }); map.get(k).rooms.push(r); }
  const fl = [...map.values()].sort((a, b) => a.level - b.level);
  const none = fl.findIndex((f) => f.id == null);
  if (none >= 0 && fl.length > 1) { const [n] = fl.splice(none, 1); fl[0].rooms.push(...n.rooms); }
  return fl;
}

function label(r, lang) {
  const L = FP_TXT[lang] || FP_TXT.hu;
  if (r.state === "unheated" && !isNum(r.temp)) return L.unheated;
  if (!isNum(r.temp)) return r.wired ? L.noread : L.nowire;
  return `${fmt(r.temp, lang)}°`;
}

/** Plan from above: every floor its own drawing, side by side on wide screens (stacked by the caller's CSS). */
export function renderPlan(rooms, opts = {}) {
  const lang = opts.lang || "hu", sel = opts.selected || null;
  const floors = floorsOf(rooms);
  if (!floors.length) return "";
  const parts = [];
  let ox = 0, maxH = 0;
  const S = 56, pad = 28, gap = 46;
  floors.forEach((f, fi) => {
    const keys = new Set(f.rooms.map((r) => r.key));
    // 0.102.0: the heat sources on this floor (one with no room – an outdoor unit – goes with the lowest floor)
    const items = (opts.items || []).filter((m) => (m.room ? keys.has(m.room) : fi === 0));
    let mx = 0, my = 0, nx = 0, ny = 0;
    for (const r of f.rooms) for (const q of r.rects) { mx = Math.max(mx, q[0] + q[2]); my = Math.max(my, q[1] + q[3]); }
    for (const m of items) { nx = Math.min(nx, m.x - 0.4); ny = Math.min(ny, m.y - 0.4); mx = Math.max(mx, m.x + 0.4); my = Math.max(my, m.y + 0.4); }
    const top = f.name ? 26 : 0, X = (v) => ox + pad + (v - nx) * S, Y = (v) => pad + top + (v - ny) * S;
    if (f.name) parts.push(`<text x="${ox + pad}" y="${pad + 12}" class="fp-floor">${esc(f.name)}</text>`);
    for (const r of f.rooms) {
      const fill = r.state === "unheated" ? "url(#fphat)" : heat(r.temp) || "var(--fp-nodata)";
      const on = sel && sel === r.key;
      const g = r.rects.map((q) => `<rect x="${X(q[0])}" y="${Y(q[1])}" width="${q[2] * S}" height="${q[3] * S}" fill="${fill}" class="fp-room${on ? " sel" : ""}"/>`).join("");
      const q0 = biggest(r), cx = X(q0[0] + q0[2] / 2), cy = Y(q0[1] + q0[3] / 2);
      const small = q0[2] * S < 92 || q0[3] * S < 70, dark = darkInk(r.temp) && r.state !== "unheated";
      const txt = `<text x="${cx}" y="${cy - (small ? 3 : 7)}" class="fp-name${dark ? " dk" : ""}${small ? " sm" : ""}">${esc(r.name)}</text>`
        + `<text x="${cx}" y="${cy + (small ? 11 : 15)}" class="fp-t${dark ? " dk" : ""}${small ? " sm" : ""}">${esc(label(r, lang))}</text>`;
      parts.push(`<g class="fp-hit" data-key="room:${esc(r.key)}" role="button" tabindex="0"><title>${esc(r.name)}: ${esc(label(r, lang))}</title>${g}${txt}</g>`);
    }
    // 0.101.0: the doors and windows of this floor's rooms
    for (const op of opts.openings || []) if (keys.has(op.room)) parts.push(openingSvg(op, X, Y, S, opts.wall || 0));
    for (const m of items) parts.push(itemSvg(m, X(m.x), Y(m.y), 11));
    const w = (mx - nx) * S + pad * 2, h = (my - ny) * S + pad * 2 + top;
    ox += w + gap; maxH = Math.max(maxH, h);
  });
  const W = Math.max(ox - gap, 200), H = Math.max(maxH, 120) + (opts.caption ? 22 : 0);
  const cap = opts.caption ? `<text x="${pad}" y="${H - 6}" class="fp-cap">${esc(opts.caption)}</text>` : "";
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${W.toFixed(0)} ${H.toFixed(0)}" class="fp" role="img">${DEFS}${parts.join("")}${cap}</svg>`;
}

/** 0.102.0: a heat source (or a device) as a small round sign: { id, ic, col, title, sel }. */
export function itemSvg(m, x, y, R = 11) {
  const r = m.sel ? R + 3 : R, fs = String(m.ic || "").length > 1 ? R * 0.95 : R * 1.15;
  return `<g class="fp-item${m.sel ? " sel" : ""}" data-mk="${esc(m.id)}" transform="translate(${x.toFixed(1)},${y.toFixed(1)})"><title>${esc(m.title || m.id)}</title>`
    + `<circle r="${r}" fill="${esc(m.col || "#5b6770")}"/><text style="font-size:${fs.toFixed(1)}px">${esc(m.ic || "•")}</text></g>`;
}

/** 0.102.0: the kinds of heat sources that can be put on the plan; `wall`: hangs on a wall of its room; `out`: stands
 * outdoors (may be outside the house). Letters as the picture's markers show them. */
export const ITEM_KINDS = {
  rad: { wall: true, ic: { hu: "R", en: "R" } }, stove: { ic: { hu: "C", en: "S" } }, boiler: { wall: true, ic: { hu: "Kz", en: "B" } },
  acin: { wall: true, ic: { hu: "Kl", en: "AC" } }, acout: { out: true, ic: { hu: "Kü", en: "AO" } }, hp: { out: true, ic: { hu: "Hp", en: "HP" } },
};
/** The kind of a marker id (rad, stove, boiler, acin, acout, hp, dev) and the room in it (rad, stove). */
export function itemKind(id) {
  const [k, a] = String(id).split(":");
  return { kind: k, room: k === "rad" || k === "stove" ? a : null };
}
/** The room whose part holds point (x, y), or null. */
export function roomAt(rooms, x, y) {
  for (const r of rooms) for (const q of r.rects || []) if (x >= q[0] && x <= q[0] + q[2] && y >= q[1] && y <= q[1] + q[3]) return r.key;
  return null;
}

/** The dollhouse: isometric, rooms back to front, each floor raised by the one below it. rot: 0–3 (90° steps). */
export function renderIso(rooms, opts = {}) {
  const lang = opts.lang || "hu", rot = ((opts.rot || 0) % 4 + 4) % 4, sel = opts.selected || null;
  const floors = floorsOf(rooms);
  if (!floors.length) return "";
  let BW = 0, BH = 0;
  for (const f of floors) for (const r of f.rooms) for (const q of r.rects) { BW = Math.max(BW, q[0] + q[2]); BH = Math.max(BH, q[1] + q[3]); }
  const rp = (x, y) => (rot === 1 ? [BH - y, x] : rot === 2 ? [BW - x, BH - y] : rot === 3 ? [y, BW - x] : [x, y]);
  const k = 34, c = Math.cos(Math.PI / 6), s = Math.sin(Math.PI / 6);
  const P = (x, y, z) => { const r = rp(x, y); return [(r[0] - r[1]) * c * k, (r[0] + r[1]) * s * k - z * k]; };
  const depth = (x, y) => { const r = rp(x, y); return r[0] + r[1]; };
  const polys = [], labels = [], ops = opts.openings || [], gapW = opts.wall || 0;
  let z0 = 0;
  for (const f of floors) {
    const items = [];
    for (const r of f.rooms) for (const q of r.rects) items.push({ r, q, d: depth(q[0] + q[2] / 2, q[1] + q[3] / 2) });
    items.sort((a, b) => a.d - b.d);
    let fh = 0;
    for (const it of items) {
      const { r, q } = it, x0 = q[0], y0 = q[1], x1 = q[0] + q[2], y1 = q[1] + q[3], h = r.h || 2.6, cd = depth((x0 + x1) / 2, (y0 + y1) / 2);
      fh = Math.max(fh, h);
      const cs = [[x0, y0], [x1, y0], [x1, y1], [x0, y1]], walls = [];
      for (let e = 0; e < 4; e++) { const a = cs[e], b = cs[(e + 1) % 4]; walls.push({ a, b, back: depth((a[0] + b[0]) / 2, (a[1] + b[1]) / 2) < cd }); }
      const fill = r.state === "unheated" ? "url(#fphat)" : heat(r.temp) || "var(--fp-nodata)";
      const pts = (arr) => arr.map((p) => `${p[0].toFixed(1)},${p[1].toFixed(1)}`).join(" ");
      const on = sel && sel === r.key;
      let g = "";
      // 0.101.0: a door or a window on this wall (either room's side of it), clipped to the wall's drawn height
      const holes = (w, top) => {
        let out = "";
        const hz = w.a[1] === w.b[1], c = hz ? w.a[1] : w.a[0], lo = Math.min(hz ? w.a[0] : w.a[1], hz ? w.b[0] : w.b[1]), hi = Math.max(hz ? w.a[0] : w.a[1], hz ? w.b[0] : w.b[1]);
        for (const op of ops) {
          if ((op.ori === "h") !== hz) continue;
          const oc = op.ori === "h" ? op.y : op.x, m = op.ori === "h" ? op.x : op.y;
          if (Math.abs(oc - c) > 0.03 && Math.abs(oc - op.dir * gapW - c) > 0.03) continue;
          const u = Math.max(lo, m - op.w / 2), v = Math.min(hi, m + op.w / 2), z1 = op.kind === "door" ? 0 : op.sill, z2 = Math.min(top, z1 + op.h);
          if (v - u < 0.05 || z2 - z1 < 0.03) continue;
          const A = (t, z) => (hz ? P(t, c, z0 + z) : P(c, t, z0 + z));
          out += `<polygon points="${pts([A(u, z1), A(v, z1), A(v, z2), A(u, z2)])}" class="${op.kind === "door" ? "fp-dw" : "fp-ww"}"/>`;
        }
        return out;
      };
      for (const w of walls.filter((x) => x.back)) g += `<polygon points="${pts([P(w.a[0], w.a[1], z0), P(w.b[0], w.b[1], z0), P(w.b[0], w.b[1], z0 + h), P(w.a[0], w.a[1], z0 + h)])}" class="fp-wb"/>` + holes(w, h);
      g += `<polygon points="${pts(cs.map((p) => P(p[0], p[1], z0)))}" fill="${fill}" class="fp-fl${on ? " sel" : ""}"/>`;
      for (const w of walls.filter((x) => !x.back)) g += `<polygon points="${pts([P(w.a[0], w.a[1], z0), P(w.b[0], w.b[1], z0), P(w.b[0], w.b[1], z0 + 0.35), P(w.a[0], w.a[1], z0 + 0.35)])}" class="fp-wf"/>` + holes(w, 0.35);
      polys.push(`<g class="fp-hit" data-key="room:${esc(r.key)}" role="button" tabindex="0"><title>${esc(r.name)}: ${esc(label(r, lang))}</title>${g}</g>`);
      if (q === biggest(r)) {
        const p = P(x0 + q[2] / 2, y0 + q[3] / 2, z0), tiny = q[2] * q[3] < 2;
        const lab = tiny ? label(r, lang) : `${r.name} · ${label(r, lang)}`, w = lab.length * 6.4 + 14;
        labels.push(`<g class="fp-lab" pointer-events="none"><rect x="${(p[0] - w / 2).toFixed(1)}" y="${(p[1] - 11).toFixed(1)}" width="${w.toFixed(1)}" height="19" rx="9.5"/><text x="${p[0].toFixed(1)}" y="${(p[1] + 3).toFixed(1)}">${esc(lab)}</text></g>`);
      }
    }
    z0 += fh + 0.3;
  }
  // bounds from every corner the drawing can reach
  const xs = [], ys = [];
  for (const [x, y] of [[0, 0], [BW, 0], [BW, BH], [0, BH]]) for (const z of [0, z0 + 0.5]) { const p = P(x, y, z); xs.push(p[0]); ys.push(p[1]); }
  const mnx = Math.min(...xs) - 24, mny = Math.min(...ys) - 30, W = Math.max(...xs) - mnx + 24, H = Math.max(...ys) - mny + 24 + (opts.caption ? 20 : 0);
  const cap = opts.caption ? `<text x="${(mnx + 14).toFixed(1)}" y="${(mny + H - 6).toFixed(1)}" class="fp-cap">${esc(opts.caption)}</text>` : "";
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="${mnx.toFixed(1)} ${mny.toFixed(1)} ${W.toFixed(1)} ${H.toFixed(1)}" class="fp iso" role="img">${DEFS}${polys.join("")}${labels.join("")}${cap}</svg>`;
}

const DEFS = `<defs><pattern id="fphat" width="8" height="8" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><rect width="8" height="8" class="fp-h1"/><rect width="4" height="8" class="fp-h2"/></pattern></defs>`;

/** A first layout from the floor areas: two 4.4 m deep rows of the larger rooms, the small ones stacked in a column. */
export function autoLayout(rooms) {
  const D = 4.4, CW = 1.2, snap = (v) => Math.round(v / 0.05) * 0.05, out = {};
  const area = (r) => (isNum(r.m2) && r.m2 > 0 ? r.m2 : roomArea(r) || 9);
  const big = [], small = [];
  for (const r of rooms) (area(r) / D < CW ? small : big).push(r);
  big.sort((a, b) => area(b) - area(a));
  const rows = [[], []], wsum = [0, 0];
  for (const r of big) { const k = wsum[0] <= wsum[1] ? 0 : 1; rows[k].push(r); wsum[k] += snap(area(r) / D); }
  rows.forEach((row, k) => { let x = 0; for (const r of row) { const w = Math.max(0.3, snap(area(r) / D)); out[r.key] = [[snap(x), k * D, w, D]]; x += w; } });
  const k2 = wsum[0] <= wsum[1] ? 0 : 1;
  let x2 = snap(wsum[k2]), y2 = 0;
  for (const r of small) {
    const d = Math.max(0.6, snap(area(r) / CW));
    if (y2 + d > D + 0.01) { x2 = snap(x2 + CW); y2 = 0; }
    out[r.key] = [[x2, k2 * D + y2, CW, d]]; y2 = snap(y2 + d);
  }
  return out;
}

/** 0.100.0: lay out rooms whose parts have sizes but no places yet. rooms: [{ key, rects: [[x|null, y|null, w, d]] }];
 * `fixed`: rectangles already placed (nothing goes on them); gap: the wall between two rooms (m).
 * Each room's parts go side by side, top-aligned (the user then drags an L's second part into place); the rooms are
 * packed in rows of about a square house's width, `gap` apart, below what is already placed. Returns key -> rects. */
export function layoutParts(rooms, gap = 0.12, fixed = []) {
  const snap = (v) => Math.round(v / 0.05) * 0.05, r2 = (v) => Math.round(v * 100) / 100;
  const boxes = rooms.map((r) => {
    let x = 0;
    const parts = r.rects.map((q) => { const p = [x, 0, q[2], q[3]]; x += q[2]; return p; });
    return { key: r.key, parts, W: x, D: Math.max(0, ...parts.map((p) => p[3])) };
  }).filter((b) => b.parts.length);
  const area = boxes.reduce((s, b) => s + b.W * b.D, 0);
  const rowW = Math.max(...boxes.map((b) => b.W), Math.sqrt(area) * 1.6, 0);
  let y = fixed.length ? snap(Math.max(...fixed.map((q) => q[1] + q[3])) + gap + 0.5) : 0, x = 0, rowD = 0;
  const out = {};
  for (const b of [...boxes].sort((a, c) => c.D - a.D || c.W - a.W)) {
    if (x > 0 && x + b.W > rowW + 1e-6) { y = r2(y + rowD + gap); x = 0; rowD = 0; }
    out[b.key] = b.parts.map((p) => [r2(x + p[0]), r2(y + p[1]), p[2], p[3]]);
    x = r2(x + b.W + gap); rowD = Math.max(rowD, b.D);
  }
  return out;
}

/** 0.100.0: the parts of one room that touch `q` (directly or through each other) – they move together. */
export function joined(rects, j, tol = 0.011) {
  const touch = (a, b) => {
    const ox = Math.min(a[0] + a[2], b[0] + b[2]) - Math.max(a[0], b[0]), oy = Math.min(a[1] + a[3], b[1] + b[3]) - Math.max(a[1], b[1]);
    return (oy > tol && (Math.abs(a[0] + a[2] - b[0]) <= tol || Math.abs(b[0] + b[2] - a[0]) <= tol))
      || (ox > tol && (Math.abs(a[1] + a[3] - b[1]) <= tol || Math.abs(b[1] + b[3] - a[1]) <= tol)) || (ox > tol && oy > tol);
  };
  const seen = new Set([j]), todo = [j];
  while (todo.length) { const i = todo.pop(); rects.forEach((q, k) => { if (!seen.has(k) && touch(rects[i], q)) { seen.add(k); todo.push(k); } }); }
  return [...seen].sort((a, b) => a - b);
}

/** 0.100.0: where an edge at `v` snaps to: another room's edge in line (0 gap) or across the wall (`gap`); a part of
 * the same room across no wall. list: [{ q, same }]; side "lo" (left / top edge) or "hi"; ax "x" or "y". */
export function snapEdge(v, list, ax, side, gap, within = 0.25) {
  let best = v, bd = within;
  for (const { q, same } of list) {
    const lo = ax === "x" ? q[0] : q[1], hi = lo + (ax === "x" ? q[2] : q[3]), g = same ? 0 : gap;
    for (const e of side === "lo" ? [lo, hi + g] : [hi, lo - g]) { const d = Math.abs(e - v); if (d < bd) { bd = d; best = e; } }
  }
  return Math.round(best * 100) / 100;
}


// ───────────── 0.101.0: doors and windows ─────────────
// An opening: { kind: "door"|"window", room, to (the room on the other side | null: outside), ori: "h" (a wall along x,
// at y) | "v" (along y, at x), x, y (its middle, on the room's own wall), dir (+1: the room lies on the + side of the
// wall – the wall is its top / left edge; -1: bottom / right), w (width), h (height), sill (a window's, from the
// floor) } – metres. Between two rooms the wall is `gap` thick: the other room's wall is at c − dir·gap.
export const OPENING_DEF = { door: { w: 0.9, h: 2.05, sill: 0 }, window: { w: 1.2, h: 1.2, sill: 0.9 } };

/** The walls a door or a window can go on: every edge of every room's parts, without where two parts of one room
 * touch (that is no wall). [{ room, ori, dir, c, a, b }] – c the wall's line, a..b its span (m). */
export function wallSegs(rooms, tol = 0.011) {
  const out = [];
  for (const r of rooms) {
    const rs = r.rects || [];
    for (const q of rs) {
      const edges = [["h", q[1], q[0], q[0] + q[2], 1], ["h", q[1] + q[3], q[0], q[0] + q[2], -1],
        ["v", q[0], q[1], q[1] + q[3], 1], ["v", q[0] + q[2], q[1], q[1] + q[3], -1]];
      for (const [ori, c, a, b, dir] of edges) {
        let spans = [[a, b]];
        for (const p of rs) {  // a part of the same room across this edge
          if (p === q) continue;
          const pc = ori === "h" ? (dir > 0 ? p[1] + p[3] : p[1]) : (dir > 0 ? p[0] + p[2] : p[0]);
          if (Math.abs(pc - c) > tol) continue;
          const pa = ori === "h" ? p[0] : p[1], pb = pa + (ori === "h" ? p[2] : p[3]);
          spans = spans.flatMap(([u, v]) => (pb <= u || pa >= v ? [[u, v]] : [[u, pa], [pb, v]].filter(([m, n]) => n - m > tol)));
        }
        for (const [u, v] of spans) if (v - u >= 0.3) out.push({ room: r.key, ori, dir, c, a: u, b: v });
      }
    }
  }
  return out;
}

/** The wall nearest to point (x, y) – within `maxd` m – and the place of an opening `w` wide on it (kept on the wall). */
export function snapOpening(x, y, segs, w, maxd = 0.6) {
  let best = null, bd = maxd;
  for (const g of segs) {
    const along = g.ori === "h" ? x : y, across = g.ori === "h" ? y : x;
    const out = Math.max(0, g.a - along, along - g.b), d = Math.hypot(across - g.c, out);
    if (d < bd) { bd = d; best = g; }
  }
  if (!best) return null;
  const r2 = (v) => Math.round(v * 100) / 100, along = best.ori === "h" ? x : y;
  const m = best.b - best.a <= w ? (best.a + best.b) / 2 : Math.min(best.b - w / 2, Math.max(best.a + w / 2, along));
  return { room: best.room, ori: best.ori, dir: best.dir, x: r2(best.ori === "h" ? m : best.c), y: r2(best.ori === "h" ? best.c : m) };
}

/** The room on the other side of an opening's wall (null: outside). */
export function otherSide(op, rooms, gap = 0, tol = 0.05) {
  const c = (op.ori === "h" ? op.y : op.x) - op.dir * gap, m = op.ori === "h" ? op.x : op.y, u = m - op.w / 2, v = m + op.w / 2;
  for (const r of rooms) {
    if (r.key === op.room) continue;
    for (const q of r.rects || []) {
      const e = op.ori === "h" ? (op.dir > 0 ? q[1] + q[3] : q[1]) : (op.dir > 0 ? q[0] + q[2] : q[0]);
      const a = op.ori === "h" ? q[0] : q[1], b = a + (op.ori === "h" ? q[2] : q[3]);
      if (Math.abs(e - c) <= Math.max(tol, gap / 2) && Math.min(b, v) - Math.max(a, u) >= Math.min(op.w, b - a) / 2) return r.key;
    }
  }
  return null;
}

/** An opening drawn on the plan from above: a band across the wall (both rooms' walls), a door's leaf and swing.
 * X, Y: plan metres → drawing units; S: units per metre. */
export function openingSvg(op, X, Y, S, gap = 0, cls = "") {
  const t = Math.max(gap, 0) * S + 9, mid = (op.ori === "h" ? op.y : op.x) - op.dir * gap / 2, w = op.w;
  const a = (op.ori === "h" ? op.x : op.y) - w / 2;
  const P = (along, across) => (op.ori === "h" ? [X(along), Y(across)] : [X(across), Y(along)]);
  const [x1, y1] = P(a, mid), [x2, y2] = P(a + w, mid);
  const k = op.kind === "door" ? "fp-door" : "fp-win";
  let g = `<line x1="${x1.toFixed(1)}" y1="${y1.toFixed(1)}" x2="${x2.toFixed(1)}" y2="${y2.toFixed(1)}" class="${k}" stroke-width="${t.toFixed(1)}"/>`;
  if (op.kind === "window") g += `<line x1="${x1.toFixed(1)}" y1="${y1.toFixed(1)}" x2="${x2.toFixed(1)}" y2="${y2.toFixed(1)}" class="fp-winl"/>`;
  else {  // the leaf opens into the room, hinged at the start of the opening
    const c = op.ori === "h" ? op.y : op.x, [hx, hy] = P(a, c), [ex, ey] = P(a, c + op.dir * w), [sx, sy] = P(a + w, c);
    const sweep = (op.ori === "h") === (op.dir > 0) ? 0 : 1;  // a quarter circle round the hinge
    g += `<path d="M${hx.toFixed(1)},${hy.toFixed(1)} L${ex.toFixed(1)},${ey.toFixed(1)} A${(w * S).toFixed(1)},${(w * S).toFixed(1)} 0 0 ${sweep} ${sx.toFixed(1)},${sy.toFixed(1)}" class="fp-swing"/>`;
  }
  return `<g class="fp-op ${cls}">${g}</g>`;
}

export const FP_CSS = `
.fp { display:block; width:100%; height:auto; }
.fp { --fp-nodata:#59616a; --fp-line:#11161a; --fp-wb:#aeb8c1; --fp-wf:#dfe5ea; --fp-ink:#f2f4f6; --fp-dk:#1d2328; --fp-lab:#1c2124; --fp-h1:#2a3034; --fp-h2:#3a4248; }
.fp-room { stroke:var(--fp-line); stroke-width:5; }
.fp-room.sel, .fp-fl.sel { stroke:var(--primary-color, #03a9f4); stroke-width:4; }
.fp-hit { cursor:pointer; } .fp-hit:focus-visible { outline:none; } .fp-hit:focus-visible .fp-room, .fp-hit:focus-visible .fp-fl { stroke:var(--primary-color, #03a9f4); stroke-width:4; }
.fp-name { font:600 14px Roboto, "Segoe UI", sans-serif; fill:var(--fp-ink); text-anchor:middle; }
.fp-t { font:700 18px Roboto, "Segoe UI", sans-serif; fill:var(--fp-ink); text-anchor:middle; }
.fp-name.sm { font-size:11px; } .fp-t.sm { font-size:12px; }
.fp-name.dk, .fp-t.dk { fill:var(--fp-dk); }
.fp-floor { font:700 12px Roboto, sans-serif; letter-spacing:.1em; text-transform:uppercase; fill:var(--secondary-text-color, #8a949e); }
.fp-cap { font:500 12px Roboto, sans-serif; fill:var(--secondary-text-color, #8a949e); }
.fp-wb { fill:var(--fp-wb); fill-opacity:.55; stroke:var(--fp-line); stroke-width:1.2; }
.fp-wf { fill:var(--fp-wf); fill-opacity:.95; stroke:var(--fp-line); stroke-width:1.2; }
.fp-fl { stroke:var(--fp-line); stroke-width:1.2; }
.fp-lab rect { fill:var(--fp-lab); fill-opacity:.85; } .fp-lab text { font:600 11px Roboto, sans-serif; fill:#e9edf0; text-anchor:middle; }
.fp-h1 { fill:var(--fp-h1); } .fp-h2 { fill:var(--fp-h2); }
.fp-item circle { stroke:#fff; stroke-width:2; } .fp-item.sel circle { stroke:var(--primary-color, #03a9f4); stroke-width:3; }
.fp-item text { fill:#fff; font-weight:700; font-family:Roboto, sans-serif; text-anchor:middle; dominant-baseline:central; pointer-events:none; }
.fp-door { stroke:#c8955c; stroke-linecap:butt; } .fp-win { stroke:#9fd6f5; stroke-linecap:butt; } .fp-winl { stroke:#2f6f99; stroke-width:1.4; }
.fp-swing { fill:none; stroke:#c8955c; stroke-width:1.4; stroke-dasharray:3 2; }
.fp-dw { fill:#a8774a; fill-opacity:.9; stroke:var(--fp-line); stroke-width:.8; } .fp-ww { fill:#a9dcf7; fill-opacity:.9; stroke:#2f6f99; stroke-width:.8; }
.fpramp { display:inline-block; width:140px; height:9px; border-radius:5px; vertical-align:middle; background:linear-gradient(90deg, rgb(61,127,192), rgb(127,178,217) 30%, rgb(232,226,210) 50%, rgb(231,154,108) 75%, rgb(201,71,47)); }
`;

// ───────────── 0.98.0: the home's own picture ─────────────
// The plan's box (0,0)–(W,D) is tied to the picture by its four corners (back-left, back-right, front-right,
// front-left, in picture pixels); a homography then puts any plan point (metres) on the picture.
export function planBox(rooms) {
  let W = 0, D = 0;
  for (const r of rooms) for (const q of r.rects || []) { W = Math.max(W, q[0] + q[2]); D = Math.max(D, q[1] + q[3]); }
  return { W, D };
}
function solve8(A, b) {
  const n = b.length, M = A.map((r, i) => [...r, b[i]]);
  for (let c = 0; c < n; c++) {
    let p = c;
    for (let r = c + 1; r < n; r++) if (Math.abs(M[r][c]) > Math.abs(M[p][c])) p = r;
    [M[c], M[p]] = [M[p], M[c]];
    if (Math.abs(M[c][c]) < 1e-12) return null;
    for (let r = 0; r < n; r++) if (r !== c) { const f = M[r][c] / M[c][c]; for (let k = c; k <= n; k++) M[r][k] -= f * M[c][k]; }
  }
  return M.map((r, i) => r[n] / r[i]);
}
export function homography(corners, W, D) {
  const src = [[0, 0], [W, 0], [W, D], [0, D]], A = [], b = [];
  for (let i = 0; i < 4; i++) {
    const [x, y] = src[i], [u, v] = corners[i];
    A.push([x, y, 1, 0, 0, 0, -u * x, -u * y]); b.push(u);
    A.push([0, 0, 0, x, y, 1, -v * x, -v * y]); b.push(v);
  }
  const h = solve8(A, b);
  return h ? [...h, 1] : null;
}
export function project(H, x, y) { const w = H[6] * x + H[7] * y + H[8]; return [(H[0] * x + H[1] * y + H[2]) / w, (H[3] * x + H[4] * y + H[5]) / w]; }
export function unproject(H, u, v) {
  const a = H[0] - u * H[6], b = H[1] - u * H[7], c = u * H[8] - H[2], d = H[3] - v * H[6], e = H[4] - v * H[7], g = v * H[8] - H[5], det = a * e - b * d;
  return [(c * e - b * g) / det, (a * g - c * d) / det];
}
/** The picture with its overlays. pic: { url, w, h, corners (fractions) }; layers: { temps, heat, marks, outline,
 * handles }; markers: [{ id, x, y, ic, col, title, sel }]. */
export function renderPicture(rooms, pic, opts = {}) {
  const lang = opts.lang || "hu", L = opts.layers || { temps: true, marks: true };
  const iw = pic.w || 1600, ih = pic.h || 900, box = planBox(rooms);
  const C = pic.corners.map(([u, v]) => [u * iw, v * ih]);
  const H = box.W > 0 && box.D > 0 ? homography(C, box.W, box.D) : null;
  const parts = [`<image href="${esc(pic.url)}" x="0" y="0" width="${iw}" height="${ih}" preserveAspectRatio="none"/>`];
  if (H) {
    const quad = (q) => [[q[0], q[1]], [q[0] + q[2], q[1]], [q[0] + q[2], q[1] + q[3]], [q[0], q[1] + q[3]]].map(([x, y]) => project(H, x, y).map((v) => v.toFixed(1)).join(",")).join(" ");
    if (L.heat || L.outline) for (const r of rooms) for (const q of r.rects || []) {
      if (L.heat) parts.push(`<polygon points="${quad(q)}" fill="${r.state === "unheated" ? "#5a6168" : heat(r.temp) || "#8a9299"}" class="pic-tint"/>`);
      if (L.outline) parts.push(`<polygon points="${quad(q)}" class="pic-outl"/>`);
    }
    const S = iw / 1600;  // labels sized for the picture
    if (L.temps) for (const r of rooms) {
      if (!(r.rects || []).length) continue;
      const q = biggest(r), [x, y] = project(H, q[0] + q[2] / 2, q[1] + q[3] / 2), val = label(r, lang), num = isNum(r.temp);
      const w = Math.max(r.name.length * 11, val.length * (num ? 15 : 10.5)) * S + 26 * S, h = 60 * S;
      parts.push(`<g class="pic-pin fp-hit" data-key="room:${esc(r.key)}" role="button" tabindex="0" transform="translate(${x.toFixed(1)},${y.toFixed(1)})"><title>${esc(r.name)}: ${esc(val)}</title>`
        + `<rect x="${(-w / 2).toFixed(1)}" y="${(-h / 2).toFixed(1)}" width="${w.toFixed(1)}" height="${h.toFixed(1)}" rx="${12 * S}"/>`
        + `<text y="${(-7 * S).toFixed(1)}" style="font-size:${(18 * S).toFixed(1)}px">${esc(r.name)}</text>`
        + `<text y="${(21 * S).toFixed(1)}" class="${num ? "v" : ""}" style="font-size:${((num ? 25 : 16) * S).toFixed(1)}px${num && heat(r.temp) !== "rgb(232,226,210)" ? `;fill:${heat(r.temp)}` : ""}">${esc(val)}</text></g>`);
    }
    if (L.marks) for (const m of opts.markers || []) {
      const [x, y] = project(H, m.x, m.y), R = (m.sel ? 22 : 18) * S;
      parts.push(`<g class="pic-mk${m.sel ? " sel" : ""}" data-mk="${esc(m.id)}" role="button" tabindex="0" transform="translate(${x.toFixed(1)},${y.toFixed(1)})"><title>${esc(m.title || m.id)}</title>`
        + `<circle r="${R.toFixed(1)}" fill="${esc(m.col || "#5b6770")}"/><text style="font-size:${(17 * S).toFixed(1)}px">${esc(m.ic || "•")}</text></g>`);
    }
  }
  if (L.handles) C.forEach(([u, v], i) => parts.push(`<g class="pic-hdl" data-corner="${i}" role="button" tabindex="0" transform="translate(${u.toFixed(1)},${v.toFixed(1)})"><circle r="${(16 * iw / 1600).toFixed(1)}"/><text x="${(22 * iw / 1600).toFixed(1)}" y="${(-14 * iw / 1600).toFixed(1)}" style="font-size:${(18 * iw / 1600).toFixed(1)}px">${i + 1}</text></g>`));
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${iw} ${ih}" class="fp pic" role="img">${parts.join("")}</svg>`;
}

export const PIC_CSS = `
.pic { touch-action:none; }
.pic-tint { fill-opacity:.55; mix-blend-mode:multiply; }
.pic-outl { fill:none; stroke:#3bb3bf; stroke-width:2.5; stroke-dasharray:10 7; }
.pic-pin rect { fill:rgba(20,24,27,.82); stroke:rgba(255,255,255,.18); }
.pic-pin text { fill:#fff; font-weight:600; font-family:Roboto, "Segoe UI", sans-serif; text-anchor:middle; }
.pic-pin text.v { font-weight:700; }
.pic-mk { cursor:pointer; } .pic-mk circle { stroke:#fff; stroke-width:3; } .pic-mk.sel circle { stroke:var(--primary-color, #03a9f4); stroke-width:5; }
.pic-mk text { fill:#fff; font-weight:700; font-family:Roboto, sans-serif; text-anchor:middle; dominant-baseline:central; pointer-events:none; }
.pic-mk:focus-visible circle, .pic-pin:focus-visible rect { stroke:var(--primary-color, #03a9f4); stroke-width:4; }
.pic-hdl { cursor:move; } .pic-hdl circle { fill:#3bb3bf; stroke:#fff; stroke-width:3; }
.pic-hdl text { fill:#fff; font-weight:700; paint-order:stroke; stroke:#000; stroke-width:4px; }
`;

// ───────────── 0.99.0: the drawing the AI Task gets with the picture request ─────────────
// The dollhouse of one floor with walls cut at 1.1 m, no labels, neutral colours (its own <style>, so it can be drawn
// into a PNG), and where the plan box's four floor corners fall on it (0–1, the picture's corner order) – the AI keeps
// the framing, so these are the new picture's first corners.
const REF_CSS = `.fp{--fp-line:#3a3f44}.fp-fl{fill:#e8e2d6!important;stroke:#3a3f44;stroke-width:1.2}.fp-wb{fill:#ecebe6;fill-opacity:1;stroke:#3a3f44;stroke-width:1.2}.fp-wf{fill:#f4f3ef;stroke:#3a3f44;stroke-width:1.2}.fp-h1,.fp-h2{fill:#e8e2d6}`;
export function renderRef(rooms, box, openings = [], wall = 0) {
  const flat = rooms.filter((r) => (r.rects || []).length).map((r) => ({ key: r.key, name: "", state: "heated", rects: r.rects, h: 1.1, temp: null }));
  const keys = new Set(flat.map((r) => r.key));
  let svg = renderIso(flat, { lang: "en", openings: openings.filter((o) => keys.has(o.room)), wall });
  if (!svg) return null;
  svg = svg.replace(/<g class="fp-lab"[\s\S]*?<\/g>/g, "").replace(/<title>[\s\S]*?<\/title>/g, "").replace("<defs>", `<style>${REF_CSS}</style><defs>`);
  const vb = svg.match(/viewBox="([^"]+)"/)[1].split(" ").map(Number);
  const k = 34, c = Math.cos(Math.PI / 6), s = Math.sin(Math.PI / 6);  // renderIso's projection (rot 0, floor level)
  const b = box || planBox(flat);
  const corners = [[0, 0], [b.W, 0], [b.W, b.D], [0, b.D]].map(([x, y]) => [((x - y) * c * k - vb[0]) / vb[2], ((x + y) * s * k - vb[1]) / vb[3]]);
  return { svg, w: vb[2], h: vb[3], corners };
}
