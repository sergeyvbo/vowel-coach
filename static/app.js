import { startLive } from "./live.js";

const $ = (id) => document.getElementById(id);
const SVG_NS = "http://www.w3.org/2000/svg";
const W = 640, H = 500, M = { l: 56, r: 20, t: 24, b: 52 };
const MAX_RECORD_SEC = 15;
const FADE_ATTEMPTS = 10; // an attempt's dots fade out over this many later attempts

const KEY = { player: "vowelCoach.playerId", speed: "vowelCoach.listenSpeed", recent: "vowelCoach.recent",
  how: "vowelCoach.howOpen", api: "vowelCoach.api" };

// The backend's address. Empty = this page's own server (uvicorn serves both). When the page is hosted
// elsewhere (GitHub Pages), open it once with ?api=https://<tunnel>; the address is remembered.
const API = (() => {
  const url = new URL(location.href);
  const given = url.searchParams.get("api");
  if (given !== null) {
    localStorage.setItem(KEY.api, given.replace(/\/+$/, ""));
    url.searchParams.delete("api");
    history.replaceState(null, "", url);
  }
  return localStorage.getItem(KEY.api) || "";
})();
const api = (path, opts) => fetch(API + path, opts);

function askForBackend() {
  const given = prompt("Can't reach the Vowel Coach server" + (API ? ` at ${API}` : "") +
    ".\nPaste its address (e.g. https://something.trycloudflare.com):", API);
  if (given === null) return;
  localStorage.setItem(KEY.api, given.trim().replace(/\/+$/, ""));
  location.reload();
}

// history: player id -> vowel id -> results, newest first (index = how many attempts ago)
// reading: analysis of the model reading (▶ Listen) of the current sentence, drawn as blue dots
// selected: the sound being practised (the sound view) -- a vowel target, or a minimal pair (kind "pair",
// from state.pairs); null = the overview ("My sounds")
const state = { players: [], player: null, targets: [], pairs: [], selected: null, sentence: null, result: null, history: {},
  reading: null, strictness: null, contrasts: [], contrastFocus: null, vowelMap: null, analyzing: false,
  speed: 1 };

// the wide diphthongs /aɪ aʊ ɔɪ/: their middle points sit among /ʌ ɑ æ/ (what tells them apart is the
// glide), so their faint ellipses are left out -- drawn only when selected
const WIDE = new Set(["ay", "aw", "oy"]);
const DIPHTHONGS = ["ey", "ow", "ay", "aw", "oy"]; // placed last on the chart; their own group of tiles

const voice = () => state.player?.voice || "man";
const attempts = () => (state.player && state.selected && state.history[state.player.id]?.[state.selected.id]) || [];
const esc = (s) => String(s).replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
const colorOf = (score) => (score >= 67 ? "green" : score >= 33 ? "yellow" : "red"); // z 2 / 3 on the score curve
const plural = (n, w) => `${n} ${w}${n === 1 ? "" : "s"}`;
const mapRow = (id) => state.vowelMap?.vowels.find((v) => v.id === id);
const pairRows = (id) => state.contrasts.filter((c) => c.a && (c.a === id || c.b === id || c.pair === id));
const isPair = (t) => t?.kind === "pair";
const isPairResult = (r) => r.vowel.includes("-"); // minimal pairs are keyed "i-ih"
const findSound = (id) => state.targets.find((t) => t.id === id) || state.pairs.find((p) => p.id === id);
const soundLabel = (t) => (isPair(t) ? `/${t.ipa_a}/–/${t.ipa_b}/` : `/${t.ipa}/`);

// a minimal pair as a "sound" of its own: its two vowels' symbols, examples and how-tos
function pairSound(p) {
  const ta = state.targets.find((t) => t.id === p.a), tb = state.targets.find((t) => t.id === p.b);
  if (!ta || !tb) return null;
  const ex = p.examples || [ta.example, tb.example];
  return { ...p, kind: "pair", ipa_a: ta.ipa, ipa_b: tb.ipa, keyword: ex.join("–"), example: ex.join(" / "),
    how: [[ta, ta.how], [tb, tb.how]] };
}
// the sounds a sound is commonly confused with (the Pairs in My sounds): kept in view next to it
const partners = (id) => pairRows(id).map((c) => (c.a === id ? c.b : c.a));

// ---------- chart ----------

function mapShown() {
  return (state.player && state.vowelMap?.vowels.filter((v) => v.score != null)) || [];
}

function ranges() {
  // fit every target ellipse (mean ± ellipse_z SD) and every plotted point, plus a margin
  const f1s = [], f2s = [];
  for (const t of state.targets) {
    const k = t.ellipse_z;
    f1s.push(t.f1 - k * t.sd_f1, t.f1 + k * t.sd_f1);
    f2s.push(t.f2 - k * t.sd_f2, t.f2 + k * t.sd_f2);
  }
  for (const r of [...attempts(), ...(state.reading ? [state.reading] : [])])
    for (const p of r.points) { f1s.push(p.f1); f2s.push(p.f2); }
  for (const v of mapShown()) { f1s.push(v.f1); f2s.push(v.f2); }
  const m1 = 40, m2 = 100;
  // never zoom out beyond plausible vowel formants (the server drops measurements outside them)
  const lim = state.targets[0]?.limits || { f1: [0, Infinity], f2: [0, Infinity] };
  const clamp = (v, [lo, hi]) => Math.min(hi, Math.max(lo, v));
  return {
    f1: [clamp(Math.min(...f1s) - m1, lim.f1), clamp(Math.max(...f1s) + m1, lim.f1)],
    f2: [clamp(Math.min(...f2s) - m2, lim.f2), clamp(Math.max(...f2s) + m2, lim.f2)],
  };
}

function el(name, attrs = {}, parent) {
  const e = document.createElementNS(SVG_NS, name);
  for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v);
  if (parent) parent.appendChild(e);
  return e;
}

function drawChart() {
  const svg = $("chart");
  svg.replaceChildren();
  if (!state.targets.length) return;
  const r = ranges();
  const pw = W - M.l - M.r, ph = H - M.t - M.b;
  // Front (high F2) on the left, close (low F1) at the top.
  const x = (f2) => M.l + ((r.f2[1] - f2) / (r.f2[1] - r.f2[0])) * pw;
  const y = (f1) => M.t + ((f1 - r.f1[0]) / (r.f1[1] - r.f1[0])) * ph;
  state.scale = { x, y, r, pw, ph }; // for the live dot
  const cur = state.selected, pair = isPair(cur) ? cur : null;
  const sel = !pair && cur && state.targets.find((t) => t.id === cur.id);
  // sound view: that sound and the ones it's confused with stay in front, the rest fade;
  // a minimal pair: its two sounds, both with their ellipse
  const focus = pair ? new Set([pair.a, pair.b]) : sel ? new Set([sel.id, ...partners(sel.id)]) : null;
  const isTarget = (id) => (pair ? focus.has(id) : sel?.id === id);
  const faded = (id) => Boolean(focus && !focus.has(id));

  // grid + ticks
  for (let f = Math.ceil(r.f2[0] / 250) * 250; f <= r.f2[1]; f += 250) {
    el("line", { class: "grid", x1: x(f), x2: x(f), y1: M.t, y2: H - M.b }, svg);
    if (f % 500 === 0) el("text", { class: "tick", x: x(f), y: H - M.b + 16, "text-anchor": "middle" }, svg).textContent = f;
  }
  for (let f = Math.ceil(r.f1[0] / 100) * 100; f <= r.f1[1]; f += 100) {
    el("line", { class: "grid", x1: M.l, x2: W - M.r, y1: y(f), y2: y(f) }, svg);
    el("text", { class: "tick", x: M.l - 8, y: y(f) + 4, "text-anchor": "end" }, svg).textContent = f;
  }
  el("rect", { class: "axis", x: M.l, y: M.t, width: pw, height: ph, fill: "none" }, svg);
  el("text", { class: "axis-label", x: M.l + pw / 2, y: H - 12, "text-anchor": "middle" }, svg)
    .textContent = "← front      F2 (Hz)      back →";
  el("text", { class: "axis-label", x: 14, y: M.t + ph / 2, "text-anchor": "middle",
    transform: `rotate(-90 14 ${M.t + ph / 2})` }, svg).textContent = "← open      F1 (Hz)      close →";

  drawTrapezoid(svg, x, y);
  const defs = el("defs", {}, svg);
  for (const [id, cls] of [["arrow-native", "native"], ["arrow-user", "user"], ["arrow-model", "model"]]) {
    const m = el("marker", { id, viewBox: "0 0 10 10", refX: 8, refY: 5, markerWidth: 6, markerHeight: 6,
      orient: "auto-start-reverse" }, defs);
    el("path", { d: "M0,0 L10,5 L0,10 z", class: `arrowhead ${cls}` }, m);
  }
  // glide arrows can end far outside (e.g. 80% point caught in the transition to the next word)
  el("rect", { x: M.l, y: M.t, width: pw, height: ph }, el("clipPath", { id: "plot-area" }, defs));

  // target ellipses, sound view only: the selected one (green) and its partners' (faint)
  // Contour of equal Mahalanobis distance (ellipse_z), tilted by the F1-F2 correlation:
  // (F1, F2) = mean + k * L * (cos a, sin a), L = Cholesky factor of the covariance.
  for (const t of state.targets) {
    if (!focus?.has(t.id) || (WIDE.has(t.id) && !isTarget(t.id))) continue;
    const k = t.ellipse_z, rho = t.rho || 0, q = Math.sqrt(1 - rho * rho);
    const pts = [];
    for (let i = 0; i < 64; i++) {
      const a = (i / 64) * 2 * Math.PI, u = Math.cos(a), v = Math.sin(a);
      const f1 = t.f1 + k * t.sd_f1 * u, f2 = t.f2 + k * t.sd_f2 * (rho * u + q * v);
      pts.push(`${x(f2).toFixed(1)},${y(f1).toFixed(1)}`);
    }
    el("polygon", { class: isTarget(t.id) ? "target" : "ref", points: pts.join(" ") }, svg);
  }

  // native glide of a diphthong: 20% -> 80% movement, centred on the target
  if (sel?.glide) {
    const g = sel.glide;
    el("line", { class: "glide native", x1: x(sel.f2 - g.d2 / 2), y1: y(sel.f1 - g.d1 / 2),
      x2: x(sel.f2 + g.d2 / 2), y2: y(sel.f1 + g.d1 / 2), "marker-end": "url(#arrow-native)" }, svg)
      .appendChild(el("title")).textContent = "Average native glide (start → end of the vowel)";
  }

  drawVowelMap(svg, x, y, faded);

  // clickable vowel symbols: every vowel at its target point; a symbol that would cover one already placed
  // (/aɪ/ and /aʊ/ share a spot, next to /ʌ/) is nudged aside, with a thin line back to its true point.
  const placed = [];
  const free = (px, py) => placed.every(([qx, qy]) => Math.hypot(px - qx, py - qy) >= 30);
  // monophthongs first (so they move least; /ɝ/ and /ʊ/ can still collide), then /eɪ oʊ/, then /aɪ aʊ ɔɪ/
  const order = [...state.targets].sort((a, b) => (DIPHTHONGS.indexOf(a.id) + 1) - (DIPHTHONGS.indexOf(b.id) + 1));
  for (const t of order) {
    const px = x(t.f2), py = y(t.f1);
    let pos = [px, py];
    const fade = faded(t.id) ? " faded" : "";
    if (!free(px, py)) {
      const tries = [[0, -34], [0, 34], [34, 0], [-34, 0], [28, -28], [-28, -28], [28, 28], [-28, 28],
                     [0, -60], [0, 60], [60, 0], [-60, 0]];
      const d = tries.find(([dx, dy]) => free(px + dx, py + dy));
      if (d) pos = [px + d[0], py + d[1]];
      el("line", { class: "leader" + fade, x1: px, y1: py, x2: pos[0], y2: pos[1] }, svg);
      el("circle", { class: "leader-dot" + fade, cx: px, cy: py, r: 2.5 }, svg);
    }
    placed.push(pos);
    const g = el("g", { class: "vowel" + (isTarget(t.id) ? " selected" : "") + fade,
      tabindex: 0, role: "button", "aria-label": `${t.ipa} as in ${t.keyword}` }, svg);
    el("circle", { cx: pos[0], cy: pos[1], r: 18 }, g);
    el("text", { x: pos[0], y: pos[1] }, g).textContent = t.ipa;
    el("title", {}, g).textContent = `${t.ipa} — ${t.keyword} (“${t.example}”)`;
    const pick = () => go(t.id);
    g.addEventListener("click", pick);
    g.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); pick(); } });
  }

  // diphthongs: one glide arrow per reading, from the words' average start (20%) to their average end (80%);
  // each word's own arrow shows only while that word is hovered
  const glides = (points, cls, attrs = {}) => {
    const g = points.filter((p) => p.f1_20 != null);
    if (!g.length) return;
    const avg = (k) => g.reduce((s, p) => s + p[k], 0) / g.length;
    for (const p of g) {
      el("line", { class: `glide ${cls} word`, x1: x(p.f2_20), y1: y(p.f1_20), x2: x(p.f2_80), y2: y(p.f1_80),
        "marker-end": `url(#arrow-${cls})`, "clip-path": "url(#plot-area)", "data-w": wkey(p.word) }, svg);
    }
    el("line", { class: `glide ${cls} mean`, x1: x(avg("f2_20")), y1: y(avg("f1_20")), x2: x(avg("f2_80")),
      y2: y(avg("f1_80")), "marker-end": `url(#arrow-${cls})`, "clip-path": "url(#plot-area)", ...attrs }, svg)
      .appendChild(el("title")).textContent = g.length > 1
        ? `Average glide of ${g.length} words (start → end of the vowel); hover a word for its own`
        : "Glide (start → end of the vowel)";
  };

  // model reading (▶ Listen): blue, under the user's points
  glides(state.reading?.points || [], "model");
  for (const p of state.reading?.points || []) {
    const c = el("circle", { class: "pt model", cx: x(p.f2), cy: y(p.f1), r: 6, "data-w": wkey(p.word) }, svg);
    hoverDot(c, p, 0, "model reading");
  }

  drawContrastFocus(svg, x, y);
  if (pair) drawPairLines(svg, x, y, pair);

  // user's points: oldest first so the latest attempt is drawn on top
  const hist = attempts();
  for (let age = hist.length - 1; age >= 0; age--) {
    const opacity = 1 - age / (FADE_ATTEMPTS + 1);
    glides(hist[age].points, "user", { opacity: (opacity * 0.8).toFixed(2) });
    for (const p of hist[age].points) {
      const c = el("circle", { class: `pt ${p.color}${age ? " old" : ""}`, cx: x(p.f2), cy: y(p.f1),
        r: age ? 5 : 7, opacity: opacity.toFixed(2), "data-w": wkey(p.word) }, svg);
      hoverDot(c, p, age);
    }
  }
  if (sel || pair) { el("g", { id: "live-layer", "clip-path": "url(#plot-area)" }, svg); drawLive(); }
}

// minimal pairs: the natives' two vowels joined (dashed green), and each word pair of the latest attempt
// and of the model reading joined, the line in its contrast colour (app/contrast.py take_check)
function drawPairLines(svg, x, y, pair) {
  const ta = state.targets.find((t) => t.id === pair.a), tb = state.targets.find((t) => t.id === pair.b);
  el("line", { class: "contrast-line native", x1: x(ta.f2), y1: y(ta.f1), x2: x(tb.f2), y2: y(tb.f1) }, svg)
    .appendChild(el("title")).textContent = "Native readers: the two vowels' targets";
  for (const [r, cls] of [[state.reading, "model"], [attempts()[0], null]]) {
    if (!r?.contrast) continue;
    const at = Object.fromEntries(r.points.map((p) => [p.word_index, p]));
    for (const wp of r.contrast.pairs) {
      const p = at[wp.a], q = at[wp.b];
      el("line", { class: `pair-line ${cls || wp.color}`, x1: x(p.f2), y1: y(p.f1), x2: x(q.f2), y2: y(q.f1),
        "clip-path": "url(#plot-area)" }, svg)
        .appendChild(el("title")).textContent = `${p.word} – ${q.word}: ${wp.ratio.toFixed(2)}× the natives' gap`;
    }
  }
}

// IPA-style vowel trapezoid, anchored on the current reference group's corner vowels:
// close-front /i/, open-front /æ/, open-back /ɑ/, and the backmost of /u ɔ oʊ/.
function drawTrapezoid(svg, x, y) {
  const t = Object.fromEntries(state.targets.map((v) => [v.id, v]));
  if (!t.i || !t.ae || !t.aa || !t.uw) return;
  const PAD = 0.6; // push the frame ~0.6 SD outside the corner vowels so symbols don't sit on lines
  const close = Math.min(t.i.f1, t.uw.f1) - PAD * t.i.sd_f1;
  const open = t.aa.f1 + PAD * t.aa.sd_f1;
  const front = t.i.f2 + PAD * t.i.sd_f2;
  const back = Math.min(t.uw.f2, t.ao?.f2 ?? Infinity, t.ow?.f2 ?? Infinity) - PAD * t.uw.sd_f2;
  const frontOpen = t.ae.f2 + PAD * t.ae.sd_f2;

  const P = { tl: [x(front), y(close)], tr: [x(back), y(close)],
              br: [x(back), y(open)], bl: [x(frontOpen), y(open)] };
  const lerp = (a, b, k) => [a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k];
  const line = (a, b, cls = "trap-inner") =>
    el("line", { class: cls, x1: a[0], y1: a[1], x2: b[0], y2: b[1] }, svg);

  el("polygon", { class: "trap", points: [P.tl, P.tr, P.br, P.bl].map((p) => p.join(",")).join(" ") }, svg);
  // close-mid and open-mid lines at 1/3 and 2/3 of the height (IPA layout)
  const heights = [["Close", 0], ["Close-mid", 1 / 3], ["Open-mid", 2 / 3], ["Open", 1]];
  for (const [, k] of heights.slice(1, 3)) line(lerp(P.tl, P.bl, k), lerp(P.tr, P.br, k));
  // central line: from mid of the close edge to mid of the open edge
  const cTop = lerp(P.tl, P.tr, 0.5), cBot = lerp(P.bl, P.br, 0.5);
  line(cTop, cBot);

  for (const [label, k] of heights) {
    const [lx, ly] = lerp(P.tl, P.bl, k);
    el("text", { class: "trap-label", x: lx - 6, y: ly + 4, "text-anchor": "end" }, svg).textContent = label;
  }
  for (const [label, [lx, ly], anchor] of [["Front", P.tl, "start"], ["Central", cTop, "middle"], ["Back", P.tr, "end"]])
    el("text", { class: "trap-label", x: lx, y: ly - 8, "text-anchor": anchor }, svg).textContent = label;
}

// the player's vowel map (app/vowelmap.py): a dotted line from the native target to the player's
// average of that vowel, which is a diamond in its score colour
function drawVowelMap(svg, x, y, faded) {
  const targets = Object.fromEntries(state.targets.map((t) => [t.id, t]));
  for (const v of mapShown()) {
    const t = targets[v.id];
    if (!t) continue;
    const px = x(v.f2), py = y(v.f1), sel = state.selected?.id === v.id;
    const g = el("g", { class: `map ${v.color}${sel ? " selected" : ""}${faded(v.id) ? " faded" : ""}` }, svg);
    el("line", { class: "map-line", x1: x(t.f2), y1: y(t.f1), x2: px, y2: py }, g);
    const d = el("rect", { class: "map-pt", x: px - 5, y: py - 5, width: 10, height: 10,
      transform: `rotate(45 ${px} ${py})` }, g);
    el("text", { class: "map-label", x: px + 10, y: py - 8 }, g).textContent = v.ipa;
    d.addEventListener("mouseenter", () => tipAt(d,
      `<b>Your /${esc(v.ipa)}/</b> · centre ${v.score} · consistency ${v.consistency} · ${v.words} words` +
      `<br>F1 ${v.f1} Hz · F2 ${v.f2} Hz (native ${v.native[0]} · ${v.native[1]})<br>${esc(v.hint)}`));
    d.addEventListener("mouseleave", hideTip);
    d.addEventListener("click", () => go(v.id));
  }
}

function showTip(circle, p, age = 0, label = null) {
  const when = label || (age === 0 ? "latest" : age === 1 ? "1 attempt ago" : `${age} attempts ago`);
  let extra = "";
  if (p.glide) extra = `<br>glide ${Math.round(100 * p.glide.ratio)}% of native`;
  if (p.length_ms) extra += `<br>vowel ${p.length_ms} ms`;
  if (p.rhotic) extra += `<br>F3 ${p.rhotic.f3} Hz (natives ~${p.rhotic.native} or lower)`;
  tipAt(circle, `<b>${esc(p.word)}</b> · ${p.score}/100 · ${when}<br>F1 ${p.f1} Hz · F2 ${p.f2} Hz${extra}`);
}

function tipAt(shape, html) {
  const tip = $("tooltip"), wrap = shape.closest(".chart-wrap").getBoundingClientRect();
  const b = shape.getBoundingClientRect();
  tip.innerHTML = html;
  tip.style.left = `${b.left + b.width / 2 - wrap.left}px`;
  tip.style.top = `${b.top - wrap.top}px`;
  tip.hidden = false;
}
const hideTip = () => { $("tooltip").hidden = true; };

// ---------- word highlighting: a word in the sentence / word list <-> all its dots ----------
// keyed by the word itself, so earlier attempts of other sentences with the same word light up too

const wkey = (s) => String(s).toLowerCase().replace(/[^a-z']/g, "");

function highlightWord(key) {
  $("chart").classList.toggle("focus", Boolean(key));
  for (const e of document.querySelectorAll("#chart [data-w], #sentence [data-w], #words [data-w]"))
    e.classList.toggle("hl", Boolean(key) && e.dataset.w === key);
}

function hoverWord(e, word) {
  e.dataset.w = wkey(word);
  e.addEventListener("mouseenter", () => highlightWord(e.dataset.w));
  e.addEventListener("mouseleave", () => highlightWord(null));
}

function hoverDot(c, p, age, label = null) {
  c.addEventListener("mouseenter", () => { highlightWord(wkey(p.word)); showTip(c, p, age, label); });
  c.addEventListener("mouseleave", () => { highlightWord(null); hideTip(); });
}

// ---------- views: "My sounds" (overview) and one sound; the URL hash names the sound (#ih) ----------

function go(id) {
  if (rec || state.analyzing) return; // not mid-recording
  const hash = id ? `#${id}` : "";
  if (location.hash === hash || (!id && !location.hash)) route();
  else location.hash = hash; // -> hashchange -> route(): the browser's Back button works too
}

function route() {
  if (rec || state.analyzing) return;
  const id = decodeURIComponent(location.hash.slice(1));
  const t = findSound(id);
  if (t) openSound(t);
  else showOverview();
}
window.addEventListener("hashchange", route);

function showView(name) {
  if (name !== "sound") stopLive();
  state.view = name;
  for (const v of ["overview", "sound"]) $(v).hidden = v !== name;
}

function showOverview() {
  showView("overview");
  stopPlayback();
  state.selected = null;
  state.sentence = null;
  state.result = null;
  state.contrastFocus = null;
  clearReading();
  hideTip();
  renderAll();
}

async function openSound(t) {
  const same = state.selected?.id === t.id;
  showView("sound");
  state.selected = t;
  const recent = [t.id, ...JSON.parse(localStorage.getItem(KEY.recent) || "[]").filter((x) => x !== t.id)].slice(0, 5);
  localStorage.setItem(KEY.recent, JSON.stringify(recent));
  if (same && state.sentence) { renderAll(); return; }
  state.result = null;
  await newSentence();
}

// everything that depends on the player, the targets, the map or the contrasts
function renderAll() {
  const t = state.selected;
  $("app-title").textContent = t ? `Vowel Coach — ${soundLabel(t)} ${t.keyword}` : "Vowel Coach — My sounds";
  $("chart-title").textContent = !t ? (state.player ? "your vowel map" : "the vowels of American English")
    : isPair(t) ? `minimal pair ${soundLabel(t)}` : `/${t.ipa}/ and its neighbours`;
  $("chart-status").textContent = isPair(t)
    ? "The pair's two sounds. Lines join each word pair: yours in its colour, the model's blue, the natives' targets dashed green."
    : t ? "This sound and the ones it's confused with; the rest fade. ◆ = your average, ● = your words."
    : state.player ? "◆ = your average of each vowel, joined to the native target. Click a sound to practise it."
      : "Front vowels on the left, back on the right; close (high) at the top, open (low) at the bottom.";
  $("app-status").textContent = !state.player ? "Add a player to start (👤 menu at the top right)."
    : t ? `Press Space or ● Record, read the ${isPair(t) ? "words" : "sentence"} aloud, then press again to stop.`
      : "Pick a sound, or press Practise next.";
  const level = state.strictness ? `${state.strictness[0].toUpperCase()}${state.strictness.slice(1)}` : "";
  $("chart-level").textContent = `General American${level ? ` · ${level}` : ""}`;
  $("app-level").textContent = state.player ? `👤 ${state.player.name}` : "no player";
  renderPlayerMenu();
  renderMenus();
  if (t) renderSoundPanel(); else renderOverview();
  updateRec();
  drawChart();
}

// ---------- overview ----------

function renderOverview() {
  const p = state.player, m = state.vowelMap;
  const onMap = m ? m.vowels.filter((v) => v.score != null).length : 0;
  $("ov-sub").textContent = p ? `— ${p.name} · ${onMap} of ${state.targets.length} sounds on your map` : "";
  const next = $("go-next"), why = $("next-why");
  const w = p && m?.weakest, wt = w && state.targets.find((x) => x.id === w.id);
  if (!p) {
    next.textContent = "👤 Add a player";
    why.innerHTML = "<b>Start by adding a player.</b><br><span class=\"hint\">Each player keeps their own scores; " +
      "sex and age pick the reference voices. Or pick a sound below to look around.</span>";
  } else if (wt) {
    next.textContent = `▶ Practise next: /${wt.ipa}/`;
    why.innerHTML = `<b>${esc(w.reason)}</b><br><span class="hint">${esc(wt.keyword)}, as in “${esc(wt.example)}”</span>`;
  } else {
    next.textContent = "▶ Practise /i/";
    why.textContent = "";
  }

  const box = $("tiles");
  box.replaceChildren();
  const group = (title, list) => {
    const h = document.createElement("h4");
    h.textContent = title;
    box.append(h);
    for (const t of list) {
      const row = mapRow(t.id), st = p?.stats[t.id];
      const b = document.createElement("button");
      b.className = "tile";
      const has = row?.score != null;
      const status = !p ? "" : has ? `<span class="st ${row.color}">${row.score}</span>`
        : `<span class="st none">${row?.words ?? 0}/${m?.min_words ?? 5} words</span>`;
      b.innerHTML = `<span class="ipa">${esc(t.ipa)}</span><span class="kw">${esc(t.keyword)}</span>${status}` +
        `<span class="bar ${has ? row.color : "none"}"></span>`;
      b.title = `/${t.ipa}/ as in “${t.example}”` + (!p ? "" : has ? ` · your average ${row.score}/100` : " · not on your map yet") +
        (st?.attempts ? ` · best ${st.best} (${plural(st.attempts, "attempt")})` : "");
      b.addEventListener("click", () => go(t.id));
      box.append(b);
    }
  };
  group("Vowels", state.targets.filter((t) => !DIPHTHONGS.includes(t.id)));
  group("Diphthongs", DIPHTHONGS.map((id) => state.targets.find((t) => t.id === id)).filter(Boolean));
  pairTiles(box);

  $("pairs-box").hidden = !p;
  const measured = state.contrasts.filter((c) => c.ratio != null);
  const weak = measured.filter((c) => c.color !== "green").length;
  $("contrasts-sub").textContent = !measured.length ? "· practise more vowels to measure"
    : weak ? `· ${weak} of ${measured.length} too close` : `· all ${measured.length} measured apart`;
  renderContrastRows($("contrasts"), state.contrasts);
}

// minimal pairs: a tile each, showing how far apart the player keeps the two vowels (the Pairs meter)
function pairTiles(box) {
  const p = state.player;
  const h = document.createElement("h4");
  h.textContent = "Minimal pairs";
  box.append(h);
  for (const t of state.pairs) {
    const c = state.contrasts.find((x) => x.pair === t.id), st = p?.stats[t.id];
    const has = c?.ratio != null;
    const b = document.createElement("button");
    b.className = "tile pair-tile";
    const status = !p ? "" : has ? `<span class="st ${c.color}">${c.ratio.toFixed(2)}×</span>`
      : `<span class="st none">not measured</span>`;
    b.innerHTML = `<span class="ipa">${esc(t.ipa_a)} · ${esc(t.ipa_b)}</span><span class="kw">${esc(t.keyword)}</span>${status}` +
      `<span class="bar ${has ? c.color : "none"}"></span>`;
    b.title = `Minimal pairs /${t.ipa_a}/–/${t.ipa_b}/: words that differ only in this vowel` +
      (has ? ` · you keep them ${c.ratio.toFixed(2)}× as far apart as natives` : "") +
      (st?.attempts ? ` · best ${st.best} (${plural(st.attempts, "attempt")})` : "");
    b.addEventListener("click", () => go(t.id));
    box.append(b);
  }
}

$("go-next").addEventListener("click", () => {
  if (!state.player) { openPlayerForm(); return; }
  go(state.vowelMap?.weakest?.id || "i");
});

// ---------- sound view: everything about one sound ----------

function renderSoundPanel() {
  const t = state.selected, p = state.player;
  if (isPair(t)) return renderPairPanel();
  $("v-ipa").textContent = `/${t.ipa}/`;
  $("v-kw").textContent = t.keyword;
  $("v-ex").textContent = `as in “${t.example}”`;
  $("v-how").textContent = t.how || "";
  $("how").hidden = !t.how;

  // progress strip: map centre + consistency, best, length (last attempt), pairs
  const row = mapRow(t.id), st = p?.stats[t.id], len = attempts()[0]?.length;
  const rel = pairRows(t.id), measured = rel.filter((c) => c.ratio != null);
  const off = measured.filter((c) => c.color !== "green");
  const stats = [
    ...(row?.score != null ? [
      ["Centre", row.score, row.color, `where you aim · ◆ on the chart`,
        `Your last ${plural(row.words, "word")} averaged into one point (◆ on the chart), scored against the target. High = you aim at the right place.`],
      ["Consistency", row.consistency, row.consistency_color, `same ${plural(row.words, "word")}, each scored`,
        "The mean score of those words one by one. Lower than Centre when the words scatter around the target: aimed right, but not the same each time."],
    ] : [
      ["Centre", "—", "", p ? `${row?.words ?? 0}/${state.vowelMap?.min_words ?? 5} words to place it` : "no player"],
      ["Consistency", "—", "", "with Centre"],
    ]),
    st?.attempts ? ["Your best", st.best, colorOf(st.best), plural(st.attempts, "attempt")]
      : ["Your best", "—", "", "no attempts yet"],
    len?.ratio != null ? ["Length", `${len.ratio.toFixed(2)}×`, len.color, `last attempt · natives ${len.native.toFixed(2)}×`]
      : ["Length", "—", "", len?.pending ? "after one more vowel" : "after a recording"],
    !rel.length ? ["Pairs", "—", "", "no confusable partner"]
      : !measured.length ? ["Pairs", "—", "", "practise both sounds to measure"]
        : ["Pairs", `${off.length} of ${measured.length}`, off.length ? "red" : "green", off.length ? "too close" : "kept apart"],
  ];
  $("stats").innerHTML = stats.map(([label, big, cls, small, title]) =>
    `<div class="stat"${title ? ` title="${esc(title)}"` : ""}><small>${label}</small><b class="${cls}">${esc(big)}</b><small>${esc(small)}</small></div>`).join("");

  $("say-hint").textContent = "Read the sentence aloud at a natural pace. Highlighted words are scored; dotted ones should be short and weak.";
  $("s-pairs-title").textContent = `Pairs with /${t.ipa}/`;
  renderContrastRows($("s-pairs"), rel, "Not commonly confused with another vowel here.");
  renderBoard(t);
  renderSentence();
  updateBestButton();
}

// a minimal pair's page: both sounds, how far apart you keep them, your best
function renderPairPanel() {
  const t = state.selected, p = state.player;
  $("v-ipa").textContent = soundLabel(t);
  $("v-kw").textContent = t.keyword;
  $("v-ex").textContent = "minimal pairs: words that differ only in this vowel";
  $("v-how").innerHTML = t.how.map(([v, how]) => `<b>/${esc(v.ipa)}/</b> ${esc(how || "")}`).join("<br>");
  $("how").hidden = false;
  const c = state.contrasts.find((x) => x.pair === t.id), st = p?.stats[t.id];
  const centre = (id) => {
    const row = mapRow(id), ipa = state.targets.find((v) => v.id === id).ipa;
    return row?.score != null ? [`/${ipa}/ centre`, row.score, row.color, `your last ${plural(row.words, "word")}`]
      : [`/${ipa}/ centre`, "—", "", p ? "not on your map yet" : "no player"];
  };
  const stats = [
    c?.ratio != null ? ["Apart", `${c.ratio.toFixed(2)}×`, c.color, "of the natives' gap · all your words",
      "How far apart your two vowels are, from your recent words of each (any sentence), as a share of how far apart native readers keep them. 1.0× = native-like, 0 = merged."]
      : ["Apart", "—", "", p ? "after a few words of each" : "no player"],
    st?.attempts ? ["Your best", st.best, colorOf(st.best), plural(st.attempts, "attempt")]
      : ["Your best", "—", "", "no attempts yet"],
    centre(t.a), centre(t.b),
  ];
  $("stats").innerHTML = stats.map(([label, big, cls, small, title]) =>
    `<div class="stat"${title ? ` title="${esc(title)}"` : ""}><small>${label}</small><b class="${cls}">${esc(big)}</b><small>${esc(small)}</small></div>`).join("");
  $("say-hint").textContent = `Read the pairs aloud, one after the other, clearly but naturally. Plain words have /${t.ipa_a}/, underlined ones /${t.ipa_b}/.`;
  $("s-pairs-title").textContent = "This pair";
  renderContrastRows($("s-pairs"), c ? [c] : [], "Add a player to measure it.");
  renderBoard(t);
  renderSentence();
  updateBestButton();
}

// leaderboard: every player's best for this sound (or pair)
function renderBoard(t) {
  const p = state.player;
  $("board-title").textContent = `Leaderboard ${soundLabel(t)}`;
  const board = $("board");
  board.replaceChildren();
  const ranked = [...state.players].sort((a, b) => (b.stats[t.id]?.best || 0) - (a.stats[t.id]?.best || 0));
  const top = ranked[0]?.stats[t.id]?.best || 0;
  for (const q of ranked) {
    const best = q.stats[t.id]?.best;
    const li = document.createElement("li");
    li.className = q.id === p?.id ? "me" : "";
    li.innerHTML = `<span></span><span class="n"></span>`;
    li.firstChild.textContent = `${best && best === top ? "👑 " : ""}${q.name}`;
    li.lastChild.textContent = best ? best : "—";
    li.title = q.stats[t.id]?.attempts ? plural(q.stats[t.id].attempts, "attempt") : "no attempts yet";
    board.append(li);
  }
  if (!ranked.length) board.innerHTML = `<li class="hint">No players yet.</li>`;
}

// the sentences seen for this sound, so ◂ can go back; ▸ steps forward, then asks for a new one
const sentHist = { vowel: null, list: [], pos: -1 };

async function newSentence() {
  if (rec || state.analyzing || !state.selected) return;
  const vid = state.selected.id;
  if (sentHist.vowel !== vid) Object.assign(sentHist, { vowel: vid, list: [], pos: -1 });
  if (sentHist.pos < sentHist.list.length - 1) return showSentence(sentHist.list[++sentHist.pos]);
  // avoid the ones seen (the current one last: once all are seen, only it is avoided)
  const seen = sentHist.list.map((x) => x.id).filter((id) => id !== state.sentence?.id);
  if (state.sentence?.vowel === vid) seen.push(state.sentence.id);
  const ex = seen.length ? `&exclude=${encodeURIComponent(seen.join(","))}` : "";
  const s = await (await api(`/api/sentence?vowel=${vid}${ex}`)).json();
  if (state.selected?.id !== vid) return; // moved on meanwhile
  sentHist.list.push(s);
  sentHist.pos = sentHist.list.length - 1;
  showSentence(s);
}

function prevSentence() {
  if (rec || state.analyzing || sentHist.vowel !== state.selected?.id || sentHist.pos <= 0) return;
  showSentence(sentHist.list[--sentHist.pos]);
}

function showSentence(s) {
  state.sentence = s;
  stopPlayback();
  clearReading();
  state.result = null;
  $("result").hidden = true;
  $("status").textContent = "";
  renderAll();
}

function renderSentence() {
  const box = $("sentence");
  box.replaceChildren();
  if (!state.sentence) return;
  const byIdx = new Map();
  if (state.result) {
    for (const p of state.result.points) byIdx.set(p.word_index, p.color);
    for (const m of state.result.missing) byIdx.set(m.word_index, "missing");
  }
  // unstressed vowels (dotted underline), coloured by the reduction check once there is a result
  const reduced = new Map();
  for (const it of state.result?.reduction?.items || []) reduced.set(it.word_index, colorOf(it.score));
  state.sentence.words.forEach((w, i) => {
    if (i) box.append(" ");
    let node = w.text;
    if (w.target) {
      node = document.createElement("mark");
      node.textContent = w.text;
      if (byIdx.has(i)) node.className = byIdx.get(i);
      if (state.sentence.pair) { // minimal pairs: which of the two vowels
        const v = state.targets.find((x) => x.id === w.vowel);
        node.classList.add(w.vowel === state.sentence.pair[0] ? "va" : "vb");
        if (v) node.title = `/${v.ipa}/ as in “${v.example}”`;
      }
      hoverWord(node, w.text);
    }
    if (w.reduced) {
      const u = document.createElement("span");
      u.className = `reduced ${reduced.get(i) || ""}`;
      u.title = "Unstressed: say it short and weak, a quick neutral “uh”";
      u.append(node);
      node = u;
    }
    box.append(node);
  });
}

function renderResult() {
  const r = state.result;
  $("score").textContent = r.score;
  $("score-bar").value = r.score;
  $("best").textContent = r.new_best
    ? `New personal best for ${state.player.name}! Recording saved (▶ My best).`
    : r.new_sentence_best
      ? `Your best take of this sentence so far — saved (▶ My best). Best for ${soundLabel(state.selected)}: ${r.best}`
      : `${state.player.name}'s best: ${r.best} · ${plural(r.attempts, "attempt")}`;
  $("best").classList.toggle("new-best", r.new_best || r.new_sentence_best);
  renderChecks(r);
  const list = $("words");
  list.replaceChildren();
  const rows = [
    ...r.points.map((p) => ({ i: p.word_index, word: p.word, cls: p.color,
      text: `${p.score}/100 — ${isPairResult(r) ? `/${state.targets.find((v) => v.id === p.vowel)?.ipa}/: ` : ""}${p.hint}` })),
    ...r.missing.map((m) => ({ i: m.word_index, word: m.word, cls: "missing", text: "Couldn't measure — say it clearly and try again." })),
  ].sort((a, b) => a.i - b.i);
  for (const row of rows) {
    const li = document.createElement("li");
    li.innerHTML = `<span class="dot ${row.cls}"></span><span class="w"></span><span class="h"></span>`;
    li.querySelector(".w").textContent = row.word;
    li.querySelector(".h").textContent = row.text;
    hoverWord(li, row.word);
    list.append(li);
  }
  $("result").hidden = false;
}

// score breakdown: vowel position, then the extra checks that apply to this vowel
function renderChecks(r) {
  const rows = [{ label: "Position", score: r.position_score, color: colorOf(r.position_score),
                  text: isPairResult(r) ? "Where each word's vowel sits, against its own target."
                    : "Where the vowel sits on the chart." }];
  if (isPairResult(r)) rows.push(r.contrast
    ? { label: "Contrast", ...r.contrast, value: `${r.contrast.score} · ${r.contrast.ratio.toFixed(2)}×`,
        text: `${r.contrast.hint} (${r.contrast.ratio.toFixed(2)}× the natives' gap; half the score.)` }
    : { label: "Contrast", score: null, color: "missing", text: "Couldn't measure both vowels — say each word clearly." });
  if (r.glide) rows.push({ label: "Glide", ...r.glide,
    text: r.glide.scored ? r.glide.hint : `${r.glide.hint} (Shown only: not scored for kids, too hard to measure.)` });
  if (r.rhotic) rows.push({ label: "R-colour", ...r.rhotic, text: r.rhotic.hint });
  if (r.length?.pending) rows.push({ label: "Length", score: null, color: "missing", text: r.length.hint });
  else if (r.length) rows.push({ label: "Length", ...r.length, text: r.length.hint });
  if (r.reduction) rows.push({ label: "Weak syllables", ...r.reduction,
    text: r.reduction.scored ? r.reduction.hint : `${r.reduction.hint} (Shown only: not counted in the score.)` });
  // vowel length before voiced vs voiceless endings (app/voicing.py): one sentence is too few words to
  // judge, so it's shown as a number, not scored -- the Voicing meter in My sounds judges
  if (r.voicing) rows.push({ label: "Voicing", value: `${r.voicing.times.toFixed(2)}×`, color: "info",
    text: r.voicing.hint });
  const list = $("checks");
  list.replaceChildren();
  for (const row of rows) {
    const li = document.createElement("li");
    li.innerHTML = `<span class="dot"></span><span class="w"></span><span class="n"></span><span class="h"></span>`;
    li.querySelector(".dot").classList.add(row.color);
    li.querySelector(".w").textContent = row.label;
    li.querySelector(".n").textContent = row.value ?? (row.score == null ? "—" : row.score);
    li.querySelector(".h").textContent = row.text;
    list.append(li);
  }
}

// How to make it: open or folded, remembered
$("how").open = localStorage.getItem(KEY.how) !== "0";
$("how").addEventListener("toggle", () => localStorage.setItem(KEY.how, $("how").open ? "1" : "0"));
$("back").addEventListener("click", () => go(null));

// ---------- model reading (pre-generated, see scripts/make_audio.py) ----------

const modelAudio = new Audio();
modelAudio.preservesPitch = true; // slowing down must not lower the voice (and its formants)
const SPEEDS = [0.5, 0.65, 0.8, 0.9, 1];

function setSpeed(v) {
  const speed = Math.min(1, Math.max(0.5, Number(v) || 1));
  state.speed = speed;
  modelAudio.defaultPlaybackRate = modelAudio.playbackRate = speed;
  bestAudio.defaultPlaybackRate = bestAudio.playbackRate = speed;
  localStorage.setItem(KEY.speed, speed);
  renderMenus();
}
modelAudio.addEventListener("ended", () => { $("play").textContent = "▶ Listen"; });
modelAudio.addEventListener("pause", () => { $("play").textContent = "▶ Listen"; });

function togglePlay() {
  if (!state.sentence) return;
  if (!modelAudio.paused) { modelAudio.pause(); return; }
  if (!bestAudio.paused) bestAudio.pause();
  // no child voice: kids hear the female reading
  const group = voice() === "man" ? "man" : "woman";
  const src = `audio/${group}/${state.sentence.id}.flac`;
  if (!modelAudio.src.endsWith(src)) modelAudio.src = src;
  modelAudio.currentTime = 0;
  modelAudio.playbackRate = state.speed;
  modelAudio.play().then(() => { $("play").textContent = "■ Stop"; })
    .catch(() => { $("status").textContent = "No model reading for this sentence yet."; });
  showReading();
}

// score the model reading against the current player's targets and draw it in blue
async function showReading() {
  const sid = state.sentence.id, v = voice();
  if (state.reading?.sentence_id === sid && state.reading.voice === v) return;
  $("reading").hidden = false;
  $("reading").textContent = "Model reading: analysing…";
  try {
    const res = await api(`/api/reading?sentence_id=${encodeURIComponent(sid)}&voice=${v}`);
    const body = await res.json();
    if (!res.ok) throw new Error(body.detail || res.statusText);
    if (state.sentence?.id !== sid || voice() !== v) return; // moved on meanwhile
    state.reading = { ...body, voice: v };
    $("reading").innerHTML = `<span class="dot model"></span>Model reading: <b>${body.score}</b>/100 ` +
      `<small>(${isPairResult(body) ? "blue dots and dashed lines; position and contrast"
        : "blue dots; position, glide and r-colour — no length check"})</small>`;
    drawChart();
  } catch (e) {
    $("reading").textContent = `Model reading: couldn't analyse (${e.message})`;
  }
}

function clearReading() {
  state.reading = null;
  $("reading").hidden = true;
}

function stopPlayback() {
  if (!modelAudio.paused) modelAudio.pause();
  if (!bestAudio.paused) bestAudio.pause();
}

// ---------- the player's best recording of this sentence (kept on the server) ----------

const bestAudio = new Audio();
bestAudio.preservesPitch = true;
const bestLabel = () => {
  const b = state.player?.sentence_best?.[state.sentence?.id];
  return b ? `▶ My best (${b.score})` : "▶ My best";
};
bestAudio.addEventListener("ended", () => { $("play-best").textContent = bestLabel(); });
bestAudio.addEventListener("pause", () => { $("play-best").textContent = bestLabel(); });

function updateBestButton() {
  const b = state.player?.sentence_best?.[state.sentence?.id];
  $("play-best").disabled = !b;
  $("play-best").title = b ? "Hear your best-scoring recording of this sentence"
    : "Your best recording of this sentence will be kept here";
  if (bestAudio.paused) $("play-best").textContent = bestLabel();
}

function toggleBest() {
  if (!bestAudio.paused) { bestAudio.pause(); return; }
  const b = state.player?.sentence_best?.[state.sentence?.id];
  if (!b) return;
  if (!modelAudio.paused) modelAudio.pause();
  // ?v=: a new best replaces the file under the same URL
  const src = API + `/api/players/${state.player.id}/recordings/${state.sentence.id}?v=${encodeURIComponent(b.at)}`;
  if (!bestAudio.src.endsWith(src)) bestAudio.src = src;
  bestAudio.currentTime = 0;
  bestAudio.playbackRate = state.speed;
  bestAudio.play().then(() => { $("play-best").textContent = "■ Stop"; })
    .catch(() => { $("status").textContent = "Couldn't play your recording."; });
}

// ---------- recording (raw PCM -> WAV, no codecs) ----------

let rec = null;

// the one primary action: ● Record -> ■ Stop -> Analyzing… -> ● Try again
function updateRec() {
  const b = $("rec");
  b.classList.toggle("recording", Boolean(rec));
  b.disabled = state.analyzing;
  b.textContent = rec ? "■ Stop" : state.analyzing ? "Analyzing…" : state.result ? "● Try again" : "● Record";
  b.title = state.player ? "" : "Add or pick a player first (👤 menu)";
  const busy = Boolean(rec) || state.analyzing;
  $("next-sentence").disabled = busy;
  $("prev-sentence").disabled = busy || sentHist.vowel !== state.selected?.id || sentHist.pos <= 0;
}

async function startRecording() {
  stopPlayback(); // the mic would pick it up
  const stream = await navigator.mediaDevices.getUserMedia({
    // browser "voice processing" distorts formants; turn it off
    audio: { echoCancellation: false, noiseSuppression: false, autoGainControl: false, channelCount: 1 },
  });
  const ctx = new AudioContext();
  await ctx.audioWorklet.addModule("recorder-worklet.js");
  const src = ctx.createMediaStreamSource(stream);
  const node = new AudioWorkletNode(ctx, "recorder");
  const chunks = [];
  node.port.onmessage = (e) => chunks.push(e.data);
  const mute = ctx.createGain();
  mute.gain.value = 0;
  src.connect(node).connect(mute).connect(ctx.destination);
  rec = { stream, ctx, chunks, timer: setTimeout(stopRecording, MAX_RECORD_SEC * 1000) };
  startLiveDots(src);
  updateRec();
  $("status").textContent = "Recording… read the sentence, then press Stop (or Space).";
}

async function stopRecording() {
  if (!rec) return;
  const { stream, ctx, chunks, timer } = rec;
  rec = null;
  stopLive();
  clearTimeout(timer);
  stream.getTracks().forEach((t) => t.stop());
  const rate = ctx.sampleRate;
  await ctx.close();
  const wav = encodeWav(chunks, rate);
  await analyze(wav);
}

function encodeWav(chunks, rate) {
  const n = chunks.reduce((s, c) => s + c.length, 0);
  const buf = new ArrayBuffer(44 + n * 2), v = new DataView(buf);
  const str = (o, s) => [...s].forEach((ch, i) => v.setUint8(o + i, ch.charCodeAt(0)));
  str(0, "RIFF"); v.setUint32(4, 36 + n * 2, true); str(8, "WAVE");
  str(12, "fmt "); v.setUint32(16, 16, true); v.setUint16(20, 1, true); v.setUint16(22, 1, true);
  v.setUint32(24, rate, true); v.setUint32(28, rate * 2, true); v.setUint16(32, 2, true); v.setUint16(34, 16, true);
  str(36, "data"); v.setUint32(40, n * 2, true);
  let o = 44;
  for (const c of chunks) for (const s of c) { v.setInt16(o, Math.max(-1, Math.min(1, s)) * 0x7fff, true); o += 2; }
  return new Blob([buf], { type: "audio/wav" });
}

async function analyze(wav) {
  $("status").textContent = "Analyzing… (first run loads the speech model)";
  state.analyzing = true;
  updateRec();
  try {
    const form = new FormData();
    form.append("audio", wav, "take.wav");
    form.append("sentence_id", state.sentence.id);
    form.append("player_id", state.player.id);
    const res = await api("/api/analyze", { method: "POST", body: form });
    const body = await res.json();
    if (!res.ok) throw new Error(body.detail || res.statusText);
    if (body.strictness !== state.strictness) await syncStrictness(body.strictness); // switched elsewhere
    state.result = body;
    const p = state.players.find((x) => x.id === body.player_id);
    if (p) p.stats[body.vowel] = { ...(p.stats[body.vowel] || {}), best: body.best, attempts: body.attempts };
    if (p && body.sentence_best) (p.sentence_best ||= {})[body.sentence_id] = body.sentence_best;
    const hist = ((state.history[body.player_id] ||= {})[body.vowel] ||= []);
    hist.unshift(body);
    hist.length = Math.min(hist.length, FADE_ATTEMPTS + 1);
    $("status").textContent = "";
    renderResult();
  } catch (e) {
    $("status").textContent = `Error: ${e.message}`;
  } finally {
    state.analyzing = false;
    renderAll();
    loadPlayerData(); // the map, pairs and voicing now include these words
  }
}

function toggleRecord() {
  if (!state.player) { $("status").textContent = "Add or pick a player first (👤 menu at the top right)."; return; }
  if (state.analyzing) return;
  if (rec) { stopRecording(); return; }
  if (state.result) { // Try again: clear this result first
    state.result = null;
    $("result").hidden = true;
    renderSentence();
    drawChart();
  }
  startRecording().catch((e) => { $("status").textContent = `Microphone error: ${e.message}`; updateRec(); });
}

$("rec").addEventListener("click", toggleRecord);
$("next-sentence").addEventListener("click", newSentence);
$("prev-sentence").addEventListener("click", prevSentence);
$("play").addEventListener("click", togglePlay);
$("play-best").addEventListener("click", toggleBest);
// Space records / stops in the sound view, unless a dialog is open or a control that takes Space has the focus
document.addEventListener("keydown", (e) => {
  if (e.code !== "Space" || !$("player-dialog").hidden || !$("info-dialog").hidden || state.view !== "sound") return;
  if (e.target.closest?.("button, input, select, textarea, summary, [role=button]")) return;
  e.preventDefault();
  toggleRecord();
});

// forget the earlier attempts' dots/arrows for this sound (and the model reading's); scores stay
function clearAttempts() {
  if (state.player && state.selected) delete state.history[state.player.id]?.[state.selected.id];
  clearReading();
  hideTip();
  drawChart();
}

// ---------- players: the 👤 menu and the player dialog ----------

// a short-lived version kept players in the browser; fold anything it saved back into the server
async function mergeBrowserPlayers() {
  const raw = localStorage.getItem("vowelCoach.players");
  if (!raw) return;
  try {
    const res = await api("/api/players/merge", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: raw,
    });
    if (res.ok) localStorage.removeItem("vowelCoach.players");
  } catch { /* keep it and retry next time */ }
}

async function loadPlayers() {
  await mergeBrowserPlayers();
  state.players = await (await api("/api/players")).json();
  const saved = localStorage.getItem(KEY.player);
  state.player = state.players.find((p) => p.id === saved) || null;
  if (!state.players.length) openPlayerForm();
}

async function selectPlayer(p, forceReload = false) {
  if (rec || state.analyzing) return; // don't switch mid-recording
  const voiceChanged = forceReload || voice() !== p.voice;
  state.player = p;
  localStorage.setItem(KEY.player, p.id);
  state.result = null;
  $("result").hidden = true;
  $("status").textContent = "";
  state.vowelMap = null;
  state.contrasts = [];
  if (voiceChanged) await loadTargets(); // kids/women/men have different target positions
  renderAll();
  loadPlayerData();
}

function renderPlayerMenu() {
  const p = state.player;
  $("player-title").textContent = p ? `👤 ${p.name} ▾` : "👤 Add player ▾";
  const items = state.players.map((q) => ({
    html: `<span class="avatar" data-voice="${q.voice}">${esc(q.name.slice(0, 1).toUpperCase())}</span>${esc(q.name)} <small>· ${q.age} ${q.sex}</small>`,
    on: q.id === p?.id, action: () => selectPlayer(q) }));
  if (items.length) items.push("sep");
  items.push({ text: "New player…", action: () => openPlayerForm() });
  if (p) {
    items.push({ text: `Edit ${p.name}…`, action: () => openPlayerForm(p) });
    items.push({ text: `Delete ${p.name}…`, action: () => deletePlayer(p) });
  }
  fillMenu($("menu-player"), items);
}

function openPlayerForm(p = null) {
  const f = $("player-form");
  $("player-dialog").hidden = false;
  f.dataset.editing = p?.id || "";
  f.elements.name.value = p?.name || "";
  f.elements.sex.value = p?.sex || "female";
  f.elements.age.value = p?.age || "adult";
  $("player-form-title").textContent = p ? `Edit ${p.name}` : "New player";
  $("player-error").textContent = "";
  f.elements.name.focus();
}

function closePlayerForm() {
  $("player-dialog").hidden = true;
}

async function savePlayer(e) {
  e.preventDefault();
  const f = e.target, id = f.dataset.editing;
  const body = { name: f.elements.name.value, sex: f.elements.sex.value, age: f.elements.age.value };
  const res = await api(id ? `/api/players/${id}` : "/api/players", {
    method: id ? "PUT" : "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  });
  const data = await res.json();
  if (!res.ok) {
    $("player-error").textContent = Array.isArray(data.detail) ? data.detail[0].msg : data.detail || "Could not save";
    return;
  }
  if (id) state.players = state.players.map((p) => (p.id === id ? data : p));
  else state.players.push(data);
  closePlayerForm();
  if (id) delete state.history[id]; // sex/age may have changed the reference; old dots not comparable
  // a new player, or an edit of the active one, becomes the active player
  if (!id || state.player?.id === id) {
    await selectPlayer(data, Boolean(id)); // edited: sex/age may have changed the targets
  } else renderAll();
}

async function deletePlayer(p) {
  if (rec || state.analyzing) return;
  if (!confirm(`Delete ${p.name} and all their high scores?`)) return;
  const res = await api(`/api/players/${p.id}`, { method: "DELETE" });
  if (!res.ok) return;
  state.players = state.players.filter((x) => x.id !== p.id);
  delete state.history[p.id];
  if (state.player?.id === p.id) {
    state.player = null;
    localStorage.removeItem(KEY.player);
    state.vowelMap = null;
    state.contrasts = [];
    state.result = null;
    $("result").hidden = true;
  }
  renderAll();
}

$("player-cancel").addEventListener("click", closePlayerForm);
$("player-close").addEventListener("click", closePlayerForm);
$("player-form").addEventListener("submit", savePlayer);

// ---------- the player's map, pairs and voicing (app/vowelmap.py, app/contrast.py, app/voicing.py) ----------

async function loadPlayerData() {
  const id = state.player?.id;
  if (!id) { state.vowelMap = null; state.contrasts = []; renderAll(); return; }
  const [m, c] = await Promise.all([api(`/api/players/${id}/vowel-map`), api(`/api/players/${id}/contrasts`)]);
  if (id !== state.player?.id) return; // switched player meanwhile
  state.vowelMap = m.ok ? await m.json() : null;
  state.contrasts = c.ok ? await c.json() : [];
  renderAll();
}

function renderContrastRows(ul, rows, empty = "") {
  ul.replaceChildren();
  if (!rows.length && empty) { ul.innerHTML = `<li class="hint empty">${esc(empty)}</li>`; return; }
  for (const c of rows) {
    const li = document.createElement("li");
    li.title = c.hint;
    const has = c.ratio != null;
    const pct = has ? Math.max(0, Math.min(1.5, c.ratio)) / 1.5 * 100 : 0;
    // vowel pairs show their ratio; the voicing row (app/voicing.py) its length ratio, e.g. 1.32×
    const label = c.label ? esc(c.label) : `/${esc(c.ipa_a)}/–/${esc(c.ipa_b)}/`;
    const val = !has ? `${c.words[0]}/${c.words[1]}` : c.times != null ? `${c.times.toFixed(2)}×` : `${c.ratio.toFixed(2)}×`;
    li.innerHTML = `<span class="pair">${label}</span>` +
      `<span class="ex">${esc((c.examples || []).join("–"))}</span>` +
      `<span class="meter"><span class="fill ${has ? c.color : ""}" style="width:${pct.toFixed(0)}%"></span>` +
      `<span class="native-mark" title="native readers"></span></span>` +
      `<span class="val ${has ? c.color : ""}">${val}</span>`;
    if (!has) li.classList.add("pending");
    if (c.pair && state.pairs.some((p) => p.id === c.pair) && state.selected?.id !== c.pair) {
      li.classList.add("go");
      li.title += " — click to practise this pair";
      li.addEventListener("click", () => { state.contrastFocus = null; go(c.pair); });
    }
    li.addEventListener("mouseenter", () => { state.contrastFocus = c; drawChart(); });
    li.addEventListener("mouseleave", () => { state.contrastFocus = null; drawChart(); });
    ul.appendChild(li);
  }
}

// hovered pair: the natives' two vowels (green, dashed) and the player's (their colour), each joined
function drawContrastFocus(svg, x, y) {
  const c = state.contrastFocus;
  if (!c?.native) return; // the voicing row has nothing to show on the chart
  const pairs = [[c.native, "native", "natives"]];
  if (c.mine) pairs.push([c.mine, c.color, "you"]);
  for (const [[a, b], cls, who] of pairs) {
    el("line", { class: `contrast-line ${cls}`, x1: x(a[1]), y1: y(a[0]), x2: x(b[1]), y2: y(b[0]) }, svg);
    for (const [p, ipa] of [[a, c.ipa_a], [b, c.ipa_b]]) {
      el("circle", { class: `contrast-pt ${cls}`, cx: x(p[1]), cy: y(p[0]), r: 9 }, svg);
      // natives' labels to the right of their circle, the player's to the left: they often sit close
      const left = who === "you";
      el("text", { class: `contrast-label ${cls}`, x: x(p[1]) + (left ? -13 : 13), y: y(p[0]) + 4,
        "text-anchor": left ? "end" : "start" }, svg).textContent = `${who} /${ipa}/`;
    }
  }
}

// ---------- live dots while recording: where your voice is right now (static/live.js) ----------

const TRAIL_MS = 3000; // the trail fades over this long
const CALM_OMEGA = 9; // the calm dot: a critically damped spring, settles in ~0.5 s
const live_ = { stop: null, trail: [], last: null, calm: null };

// follow the recording's stream; the dots are only a guide, so a failure here never stops the recording
async function startLiveDots(source) {
  try {
    const t0 = state.targets[0];
    const stop = await startLive({ ceiling: t0.max_formant || 5250, limits: t0.limits, onFrame: liveFrame, source });
    if (rec?.ctx === source.context) live_.stop = stop; else stop(); // already stopped recording
  } catch (err) {
    console.warn("live dots:", err);
  }
}

function stopLive() {
  if (live_.stop) live_.stop();
  live_.stop = null;
  live_.last = null;
  live_.calm = null;
  live_.trail = [];
  drawLive();
}

function liveFrame(fr) {
  const now = performance.now();
  if (fr.f1 != null) {
    live_.last = { f1: fr.f1, f2: fr.f2, t: now };
    live_.trail.push(live_.last);
  }
  while (live_.trail.length && now - live_.trail[0].t > TRAIL_MS) live_.trail.shift();
  if (live_.last && now - live_.last.t > 250) live_.last = null; // the dot goes when the voice stops
  moveCalm(now);
  if (state.view === "sound") drawLive();
}

// The calm dot follows the raw one on a critically damped spring in log Hz: no overshoot, and a
// one-frame jump moves it only a little. A new note (after a silence) starts it on the raw dot.
function moveCalm(now) {
  const p = live_.last, c = live_.calm;
  if (!p) { live_.calm = null; return; }
  if (!c) { live_.calm = { l1: Math.log(p.f1), l2: Math.log(p.f2), v1: 0, v2: 0, t: now, f1: p.f1, f2: p.f2 }; return; }
  const dt = Math.min(0.05, (now - c.t) / 1000), w = CALM_OMEGA;
  c.t = now;
  for (const [l, v, x] of [["l1", "v1", Math.log(p.f1)], ["l2", "v2", Math.log(p.f2)]]) {
    c[v] += (w * w * (x - c[l]) - 2 * w * c[v]) * dt;
    c[l] += c[v] * dt;
  }
  c.f1 = Math.exp(c.l1);
  c.f2 = Math.exp(c.l2);
}

function drawLive() {
  const g = $("chart").querySelector("#live-layer"), s = state.scale;
  if (!g || !s) return;
  g.replaceChildren();
  const x0 = M.l, x1 = W - M.r, y0 = M.t, y1 = H - M.b;
  // outside the plot: pinned to its edge, hollow
  const at = (p) => {
    const px = s.x(p.f2), py = s.y(p.f1);
    const cx = Math.min(x1, Math.max(x0, px)), cy = Math.min(y1, Math.max(y0, py));
    return [cx, cy, cx !== px || cy !== py];
  };
  const now = performance.now();
  for (let i = 1; i < live_.trail.length; i++) {
    const p = live_.trail[i - 1], q = live_.trail[i];
    if (q.t - p.t > 150) continue; // a gap: a new note
    const [ax, ay] = at(p), [bx, by] = at(q);
    el("line", { class: "live-trail", x1: ax, y1: ay, x2: bx, y2: by,
      opacity: (0.7 * (1 - (now - q.t) / TRAIL_MS)).toFixed(2) }, g);
  }
  const p = live_.last, c = live_.calm;
  if (!p) return;
  if (c) {
    const [kx, ky, kout] = at(c);
    el("circle", { class: "live-calm" + (kout ? " out" : ""), cx: kx, cy: ky, r: 11 }, g);
  }
  const [cx, cy, out] = at(p);
  el("circle", { class: "live-dot" + (out ? " out" : ""), cx, cy, r: 6 }, g);
}

// ---------- menu bar (XP style): Go, View, Options, Help, and the player menu ----------

// items: {text | html, action, on (● radio), check (✓), disabled, title} or "sep" or {head: "…"}
function fillMenu(drop, items) {
  drop.replaceChildren();
  for (const it of items) {
    const e = document.createElement(it === "sep" ? "hr" : it.head ? "div" : "button");
    if (it === "sep") { drop.append(e); continue; }
    if (it.head) { e.className = "head"; e.textContent = it.head; drop.append(e); continue; }
    e.type = "button";
    e.setAttribute("role", it.on != null ? "menuitemradio" : it.check != null ? "menuitemcheckbox" : "menuitem");
    if (it.on) e.classList.add("on");
    if (it.check) e.classList.add("chk");
    if (it.on != null) e.setAttribute("aria-checked", String(Boolean(it.on)));
    if (it.check != null) e.setAttribute("aria-checked", String(Boolean(it.check)));
    if (it.html) e.innerHTML = it.html; else e.textContent = it.text;
    if (it.title) e.title = it.title;
    e.disabled = Boolean(it.disabled);
    e.addEventListener("click", () => { closeMenus(); it.action?.(); });
    drop.append(e);
  }
}

const STRICTNESS_HINT = {
  lenient: "Widest targets: native readers average ~86 per word, but a wrong vowel can still score ~56.",
  balanced: "Native readers average ~73 per word; a wrong vowel ~36.",
  strict: "Narrowest targets: native readers average ~65 per word; a wrong vowel ~27.",
};

function renderMenus() {
  const busy = Boolean(rec) || state.analyzing;
  const w = state.player && state.vowelMap?.weakest, wt = w && state.targets.find((t) => t.id === w.id);
  const recent = JSON.parse(localStorage.getItem(KEY.recent) || "[]")
    .map(findSound).filter(Boolean);
  fillMenu($("menu-go"), [
    { text: "My sounds", action: () => go(null), disabled: busy },
    { text: wt ? `Practise next (/${wt.ipa}/)` : "Practise next", action: () => go(wt?.id), disabled: busy || !wt },
    ...(recent.length ? ["sep", { head: "Recent" },
      ...recent.map((t) => ({ text: `${soundLabel(t)} ${t.keyword}`, action: () => go(t.id), disabled: busy }))] : []),
  ]);
  fillMenu($("menu-view"), [
    { text: "Clear earlier attempts", action: clearAttempts, disabled: !state.selected,
      title: "Remove earlier dots and arrows for this sound from the chart (scores are kept)" },
    { text: "“How to make it”", check: $("how").open, disabled: !state.selected,
      action: () => { $("how").open = !$("how").open; renderMenus(); } },
  ]);
  fillMenu($("menu-options"), [
    { head: "Strictness (everyone's scores)" },
    ...["lenient", "balanced", "strict"].map((lv) => ({ text: lv[0].toUpperCase() + lv.slice(1), on: state.strictness === lv,
      title: STRICTNESS_HINT[lv], disabled: busy, action: () => changeStrictness(lv) })),
    "sep", { head: "Listen speed (pitch is kept)" },
    ...SPEEDS.map((s) => ({ text: `${s}×`, on: Math.abs(state.speed - s) < 0.01, action: () => setSpeed(s) })),
  ]);
  fillMenu($("menu-help"), [
    { text: "How to practise", action: () => showInfo("How to practise", HELP.practise) },
    { text: "What the scores mean", action: () => showInfo("What the scores mean", HELP.scores) },
    { text: "The live dots", action: () => showInfo("The live dots", HELP.live) },
    { text: "Keyboard", action: () => showInfo("Keyboard", HELP.keys) },
  ]);
}

const HELP = {
  practise: `<p><b>My sounds</b> shows your vowel map: each ◆ is your average of a vowel, joined to the native
    target. <b>Practise next</b> picks the sound that's furthest off (or one not on your map yet).</p>
    <p>On a sound's page: read <b>How to make it</b>, press <b>▶ Listen</b> for a model reading, then
    <b>● Record</b>, read the sentence aloud at a natural pace and press <b>■ Stop</b>. Your words appear as dots
    on the chart; the green ellipse is where native speakers say it.</p>
    <p><b>Minimal pairs</b> (the last row of tiles, or click a pair under Pairs &amp; voicing) are lists of words
    that differ only in the vowel: “sheep, ship. seat, sit.” Each word is scored against its own vowel, and half the
    score is how far apart you keep the two vowels, compared with native readers. On the chart a line joins each
    word pair: the longer it runs along the green dashed one, the clearer the difference.</p>`,
  scores: `<p>Each scored word gets 0–100 from how far it sits from the native target (green = inside the
    ellipse). A sentence's score adds the glide (diphthongs), r-colour (/ɝ/), vowel length and weak syllables
    where they apply. Strictness (Options) widens or narrows the targets for everyone.</p>
    <p><b>Pairs</b> compare your own two vowels, e.g. “sheep” and “ship”: 1.0× = as far apart as native
    readers, 0 = merged.</p>`,
  keys: `<p><kbd>Space</kbd> — record / stop (on a sound's page)<br><kbd>Tab</kbd>, <kbd>Enter</kbd> — move
    between and pick sounds on the chart<br>Browser <b>Back</b> — return to My sounds</p>`,
  live: `<p>While you record, two dots show where your voice is right now: a small red one with a fading
    trail, and a bigger purple one that follows it calmly, so a sudden jump doesn't throw it. Left/right is
    front/back (F2), up/down is close/open (F1). They pass through every vowel of the sentence, not only the
    scored ones; the scored words appear as dots when you stop.</p><p>They're measured in your browser the way the
    server measures your words, so they mean the same as a word's dot — but they're a guide, not the score.</p>`,
};

function showInfo(title, html) {
  $("info-title").textContent = title;
  $("info-body").innerHTML = html;
  $("info-dialog").hidden = false;
  $("info-dialog").querySelector("button.info-close:not([aria-label])").focus();
}
for (const b of document.querySelectorAll(".info-close")) b.addEventListener("click", () => { $("info-dialog").hidden = true; });
document.addEventListener("keydown", (e) => {
  if (e.key !== "Escape") return;
  closeMenus();
  $("info-dialog").hidden = true;
  if (state.players.length) closePlayerForm();
});

function closeMenus() {
  for (const m of document.querySelectorAll(".menu.open")) m.classList.remove("open");
}
for (const m of document.querySelectorAll(".menubar .menu")) {
  const title = m.querySelector(".menu-title");
  title.addEventListener("click", (e) => {
    e.stopPropagation();
    const open = m.classList.contains("open") && Date.now() - (Number(m.dataset.hoverOpened) || 0) > 400;
    closeMenus();
    if (!open) { renderMenus(); renderPlayerMenu(); m.classList.add("open"); }
  });
  // like Windows: once a menu is open, hovering another title opens that one
  title.addEventListener("mouseenter", () => {
    if (document.querySelector(".menu.open") && !m.classList.contains("open")) {
      closeMenus(); renderMenus(); renderPlayerMenu();
      m.classList.add("open"); m.dataset.hoverOpened = Date.now();
    }
  });
}
document.addEventListener("click", (e) => { if (!e.target.closest(".menubar")) closeMenus(); });

// ---------- XP windows: Minimize folds a window to its title bar (remembered), Maximize fills the screen ----------

for (const win of document.querySelectorAll("main > .window[id]")) {
  const key = `vowelCoach.min.${win.id}`;
  win.classList.toggle("minimized", localStorage.getItem(key) === "1");
  const minBtn = win.querySelector('.title-bar-controls [aria-label="Minimize"]');
  minBtn?.addEventListener("click", () => {
    localStorage.setItem(key, win.classList.toggle("minimized") ? "1" : "0");
  });
  const maxBtn = win.querySelector('.title-bar-controls [aria-label="Maximize"], .title-bar-controls [aria-label="Restore"]');
  const toggleMax = () => {
    const on = win.classList.toggle("maximized");
    if (on) win.classList.remove("minimized");
    maxBtn?.setAttribute("aria-label", on ? "Restore" : "Maximize");
    if (maxBtn) maxBtn.title = on ? "Restore" : "Maximize";
  };
  maxBtn?.addEventListener("click", toggleMax);
  if (maxBtn) win.querySelector(".title-bar").addEventListener("dblclick", toggleMax);
}

// ---------- strictness (app-wide; scores and bests are kept per level) ----------

async function loadSettings() {
  state.strictness = (await (await api("/api/settings")).json()).strictness;
}

async function loadTargets() {
  state.targets = await (await api(`/api/vowels?voice=${voice()}`)).json();
  state.pairs = (await (await api("/api/pairs")).json()).map(pairSound).filter(Boolean);
  if (state.selected) state.selected = findSound(state.selected.id) || null;
  state.result = null;
  $("result").hidden = true;
  clearReading();
}

// another level: other targets (ellipses), other bests; earlier dots were coloured by the old level
async function syncStrictness(level) {
  state.strictness = level;
  state.history = {};
  state.players = await (await api("/api/players")).json();
  state.player = state.players.find((p) => p.id === state.player?.id) || state.player;
  state.targets = await (await api(`/api/vowels?voice=${voice()}`)).json();
  state.pairs = state.pairs.map((p) => pairSound(p)).filter(Boolean); // new targets' symbols, same pairs
  if (state.selected) state.selected = findSound(state.selected.id);
}

async function changeStrictness(level) {
  if (rec || state.analyzing || level === state.strictness) return;
  const res = await api("/api/settings", {
    method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ strictness: level }),
  });
  if (!res.ok) return;
  stopPlayback();
  await syncStrictness(level);
  await loadTargets(); // clears the result and the model reading (scored at the old level)
  renderAll();
  loadPlayerData(); // the map is coloured against the new level's targets
}

// ---------- start ----------

setSpeed(localStorage.getItem(KEY.speed) ?? 1);
api("/api/settings").then((r) => { if (!r.ok) throw new Error(r.status); }).then(
  () => loadSettings().then(loadPlayers).then(loadTargets).then(() => { route(); loadPlayerData(); }),
  askForBackend,
);
