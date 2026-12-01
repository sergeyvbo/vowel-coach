const $ = (id) => document.getElementById(id);
const SVG_NS = "http://www.w3.org/2000/svg";
const W = 640, H = 500, M = { l: 56, r: 20, t: 36, b: 52 };
const MAX_RECORD_SEC = 15;
const FADE_ATTEMPTS = 10; // an attempt's dots fade out over this many later attempts

const PLAYER_KEY = "vowelCoach.playerId";

// history: player id -> vowel id -> results, newest first (index = how many attempts ago)
const state = { players: [], player: null, targets: [], selected: null, sentence: null, result: null, history: {}, reading: null,
  strictness: null, contrasts: [], contrastFocus: null, vowelMap: null, showMap: localStorage.getItem("vowelCoach.showMap") === "1" };
// reading: analysis of the model reading (▶ Listen) of the current sentence, drawn as blue dots

// the wide diphthongs /aɪ aʊ ɔɪ/: their middle points sit among /ʌ ɑ æ/ (what tells them apart is the
// glide), so their faint ellipses are left out -- drawn only when selected
const WIDE = new Set(["ay", "aw", "oy"]);
const DIPHTHONGS = ["ey", "ow", "ay", "aw", "oy"]; // placed last on the chart; grouped at the end of the row above it

const voice = () => state.player?.voice || "man";
const attempts = () => (state.player && state.selected && state.history[state.player.id]?.[state.selected.id]) || [];

// ---------- chart ----------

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
  // never zoom out beyond plausible vowel formants (the server drops measurements outside them)
  const lim = state.targets[0]?.limits || { f1: [0, Infinity], f2: [0, Infinity] };
  const clamp = (v, [lo, hi]) => Math.min(hi, Math.max(lo, v));
  return {
    f1: [clamp(Math.min(...f1s) - 40, lim.f1), clamp(Math.max(...f1s) + 40, lim.f1)],
    f2: [clamp(Math.min(...f2s) - 100, lim.f2), clamp(Math.max(...f2s) + 100, lim.f2)],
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
    transform: `rotate(-90 14 ${M.t + ph / 2})` }, svg).textContent = "← close      F1 (Hz)      open →";

  drawTrapezoid(svg, x, y);
  const defs = el("defs", {}, svg);
  for (const [id, cls] of [["arrow-native", "native"], ["arrow-user", "user"], ["arrow-model", "model"]]) {
    const m = el("marker", { id, viewBox: "0 0 10 10", refX: 8, refY: 5, markerWidth: 6, markerHeight: 6,
      orient: "auto-start-reverse" }, defs);
    el("path", { d: "M0,0 L10,5 L0,10 z", class: `arrowhead ${cls}` }, m);
  }
  // glide arrows can end far outside (e.g. 80% point caught in the transition to the next word)
  el("rect", { x: M.l, y: M.t, width: pw, height: ph }, el("clipPath", { id: "plot-area" }, defs));

  // reference ellipses (faint) and the selected target (green)
  // Contour of equal Mahalanobis distance (ellipse_z), tilted by the F1-F2 correlation:
  // (F1, F2) = mean + k * L * (cos a, sin a), L = Cholesky factor of the covariance.
  for (const t of state.targets) {
    const sel = state.selected && t.id === state.selected.id;
    if (WIDE.has(t.id) && !sel) continue;
    const k = t.ellipse_z, r = t.rho || 0, q = Math.sqrt(1 - r * r);
    const pts = [];
    for (let i = 0; i < 64; i++) {
      const a = (i / 64) * 2 * Math.PI, u = Math.cos(a), v = Math.sin(a);
      const f1 = t.f1 + k * t.sd_f1 * u, f2 = t.f2 + k * t.sd_f2 * (r * u + q * v);
      pts.push(`${x(f2).toFixed(1)},${y(f1).toFixed(1)}`);
    }
    el("polygon", { class: sel ? "target" : "ref", points: pts.join(" ") }, svg);
  }

  // native glide of a diphthong: 20% -> 80% movement, centred on the target
  const sel = state.selected && state.targets.find((t) => t.id === state.selected.id);
  if (sel?.glide) {
    const g = sel.glide;
    el("line", { class: "glide native", x1: x(sel.f2 - g.d2 / 2), y1: y(sel.f1 - g.d1 / 2),
      x2: x(sel.f2 + g.d2 / 2), y2: y(sel.f1 + g.d1 / 2), "marker-end": "url(#arrow-native)" }, svg)
      .appendChild(el("title")).textContent = "Average native glide (start → end of the vowel)";
  }

  // clickable vowel symbols: every vowel at its target point; a symbol that would cover one already placed
  // (/aɪ/ and /aʊ/ share a spot, next to /ʌ/) is nudged aside, with a thin line back to its true point.
  // All of them are also in a row above the plot (below): the easy way to find one.
  const symbol = (t, cx, cy, r, extra = "") => {
    const g = el("g", { class: "vowel" + (state.selected?.id === t.id ? " selected" : "") + extra,
      tabindex: 0, role: "button", "aria-label": `${t.ipa} as in ${t.keyword}` }, svg);
    el("circle", { cx, cy, r }, g);
    el("text", { x: cx, y: cy }, g).textContent = t.ipa;
    el("title", {}, g).textContent = `${t.ipa} — ${t.keyword} (“${t.example}”)`;
    g.addEventListener("click", () => selectVowel(t));
    g.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") selectVowel(t); });
  };
  const placed = [];
  const free = (px, py) => placed.every(([qx, qy]) => Math.hypot(px - qx, py - qy) >= 30);
  // monophthongs first (so they move least; /ɝ/ and /ʊ/ can still collide), then /eɪ oʊ/, then /aɪ aʊ ɔɪ/
  const order = [...state.targets].sort((a, b) => (DIPHTHONGS.indexOf(a.id) + 1) - (DIPHTHONGS.indexOf(b.id) + 1));
  for (const t of order) {
    const px = x(t.f2), py = y(t.f1);
    let pos = [px, py];
    if (!free(px, py)) {
      const tries = [[0, -34], [0, 34], [34, 0], [-34, 0], [28, -28], [-28, -28], [28, 28], [-28, 28],
                     [0, -60], [0, 60], [60, 0], [-60, 0]];
      const d = tries.find(([dx, dy]) => free(px + dx, py + dy));
      if (d) pos = [px + d[0], py + d[1]];
      el("line", { class: "leader", x1: px, y1: py, x2: pos[0], y2: pos[1] }, svg);
      el("circle", { class: "leader-dot", cx: px, cy: py, r: 2.5 }, svg);
    }
    placed.push(pos);
    symbol(t, pos[0], pos[1], 18);
  }
  // every sound again in a row above the plot: the monophthongs (as listed), a gap, the diphthongs
  const mono = state.targets.filter((t) => !DIPHTHONGS.includes(t.id));
  const diph = DIPHTHONGS.map((id) => state.targets.find((t) => t.id === id)).filter(Boolean);
  const step = 34, gap = 14, x0 = W - M.r - (mono.length + diph.length) * step - (diph.length ? gap : 0) + step / 2;
  mono.forEach((t, i) => symbol(t, x0 + i * step, M.t / 2, 15, " top"));
  diph.forEach((t, i) => symbol(t, x0 + (mono.length + i) * step + gap, M.t / 2, 15, " top"));

  // model reading (▶ Listen): blue, under the user's points
  // diphthongs also get a glide arrow (thin, faint, dashed; full strength when its word is hovered)
  for (const p of state.reading?.points || []) {
    if (p.f1_20 != null) {
      el("line", { class: "glide model", x1: x(p.f2_20), y1: y(p.f1_20), x2: x(p.f2_80), y2: y(p.f1_80),
        "marker-end": "url(#arrow-model)", "clip-path": "url(#plot-area)", "data-w": wkey(p.word) }, svg);
    }
    const c = el("circle", { class: "pt model", cx: x(p.f2), cy: y(p.f1), r: 6, "data-w": wkey(p.word) }, svg);
    hoverDot(c, p, 0, "model reading");
  }

  drawVowelMap(svg, x, y);
  drawContrastFocus(svg, x, y);

  // user's points: oldest first so the latest attempt is drawn on top
  const hist = attempts();
  for (let age = hist.length - 1; age >= 0; age--) {
    const opacity = 1 - age / (FADE_ATTEMPTS + 1);
    for (const p of hist[age].points) {
      if (p.f1_20 != null) {
        el("line", { class: "glide user", x1: x(p.f2_20), y1: y(p.f1_20), x2: x(p.f2_80), y2: y(p.f1_80),
          "marker-end": "url(#arrow-user)", opacity: (opacity * 0.8).toFixed(2), "clip-path": "url(#plot-area)",
          "data-w": wkey(p.word) }, svg);
      }
      const c = el("circle", { class: `pt ${p.color}${age ? " old" : ""}`, cx: x(p.f2), cy: y(p.f1),
        r: age ? 5 : 7, opacity: opacity.toFixed(2), "data-w": wkey(p.word) }, svg);
      hoverDot(c, p, age);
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
const esc = (s) => String(s).replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);

// ---------- practice flow ----------

async function loadTargets() {
  state.targets = await (await fetch(`/api/vowels?voice=${voice()}`)).json();
  if (state.selected) state.selected = state.targets.find((t) => t.id === state.selected.id);
  state.result = null;
  $("result").hidden = true;
  clearReading();
  drawChart();
  renderSentence();
}

async function selectVowel(t) {
  state.selected = t;
  state.result = null;
  $("intro").hidden = true;
  tabChosen = true;
  showTab("tab-practice");
  $("practice").hidden = false;
  $("commands").hidden = false;
  $("v-ipa").textContent = `/${t.ipa}/`;
  $("v-name").textContent = `${t.keyword} — as in “${t.example}”`;
  $("v-how").textContent = t.how;
  $("v-info").classList.toggle("has-tip", !!t.how);
  renderPlayers();
  await newSentence();
}

async function newSentence() {
  const ex = state.sentence?.vowel === state.selected.id ? `&exclude=${state.sentence.id}` : "";
  state.sentence = await (await fetch(`/api/sentence?vowel=${state.selected.id}${ex}`)).json();
  stopPlayback();
  clearReading();
  state.result = null;
  $("result").hidden = true;
  $("status").textContent = "";
  renderSentence();
  drawChart();
}

function renderSentence() {
  const box = $("sentence");
  box.replaceChildren();
  updateBestButton();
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
      ? `Your best take of this sentence so far — saved (▶ My best). Best for /${state.selected.ipa}/: ${r.best}`
      : `${state.player.name}'s best: ${r.best} · ${r.attempts} attempt${r.attempts === 1 ? "" : "s"}`;
  $("best").classList.toggle("new-best", r.new_best || r.new_sentence_best);
  renderChecks(r);
  const list = $("words");
  list.replaceChildren();
  const rows = [
    ...r.points.map((p) => ({ i: p.word_index, word: p.word, cls: p.color, text: `${p.score}/100 — ${p.hint}` })),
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
  renderSentence();
  drawChart();
}

// score breakdown: vowel position, then the extra checks that apply to this vowel
function renderChecks(r) {
  const rows = [{ label: "Position", score: r.position_score, color: colorOf(r.position_score),
                  text: "Where the vowel sits on the chart." }];
  if (r.glide) rows.push({ label: "Glide", ...r.glide,
    text: r.glide.scored ? r.glide.hint : `${r.glide.hint} (Shown only: not scored for kids, too hard to measure.)` });
  if (r.rhotic) rows.push({ label: "R-colour", ...r.rhotic, text: r.rhotic.hint });
  if (r.length?.pending) rows.push({ label: "Length", score: null, color: "missing", text: r.length.hint });
  else if (r.length) rows.push({ label: "Length", ...r.length, text: r.length.hint });
  if (r.reduction) rows.push({ label: "Weak syllables", ...r.reduction,
    text: r.reduction.scored ? r.reduction.hint : `${r.reduction.hint} (Shown only: not counted in the score.)` });
  // vowel length before voiced vs voiceless endings (app/voicing.py): one sentence is too few words to
  // judge, so it's shown as a number, not scored -- the Voicing meter in the contrasts tab judges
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
const colorOf = (score) => (score >= 67 ? "green" : score >= 33 ? "yellow" : "red"); // z 2 / 3 on the score curve

// ---------- model reading (pre-generated, see scripts/make_audio.py) ----------

const modelAudio = new Audio();
modelAudio.preservesPitch = true; // slowing down must not lower the voice (and its formants)
const SPEED_KEY = "vowelCoach.listenSpeed";

function setSpeed(v) {
  const speed = Math.min(1, Math.max(0.5, Number(v) || 1));
  $("speed").value = speed;
  $("speed-out").textContent = `${speed.toFixed(2)}×`;
  modelAudio.defaultPlaybackRate = modelAudio.playbackRate = speed;
  if (typeof bestAudio !== "undefined") bestAudio.defaultPlaybackRate = bestAudio.playbackRate = speed;
  localStorage.setItem(SPEED_KEY, speed);
}
modelAudio.addEventListener("ended", () => { $("play").textContent = "▶ Listen"; });
modelAudio.addEventListener("pause", () => { $("play").textContent = "▶ Listen"; });

function togglePlay() {
  if (!modelAudio.paused) { modelAudio.pause(); return; }
  if (!bestAudio.paused) bestAudio.pause();
  // no child voice: kids hear the female reading
  const group = voice() === "man" ? "man" : "woman";
  const src = `audio/${group}/${state.sentence.id}.flac`;
  if (!modelAudio.src.endsWith(src)) modelAudio.src = src;
  modelAudio.currentTime = 0;
  modelAudio.playbackRate = Number($("speed").value);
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
    const res = await fetch(`/api/reading?sentence_id=${encodeURIComponent(sid)}&voice=${v}`);
    const body = await res.json();
    if (!res.ok) throw new Error(body.detail || res.statusText);
    if (state.sentence?.id !== sid || voice() !== v) return; // moved on meanwhile
    state.reading = { ...body, voice: v };
    $("reading").innerHTML = `<span class="dot model"></span>Model reading: <b>${body.score}</b>/100 ` +
      `<small>(blue dots; position, glide and r-colour — no length check)</small>`;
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
  const src = `/api/players/${state.player.id}/recordings/${state.sentence.id}?v=${encodeURIComponent(b.at)}`;
  if (!bestAudio.src.endsWith(src)) bestAudio.src = src;
  bestAudio.currentTime = 0;
  bestAudio.playbackRate = Number($("speed").value);
  bestAudio.play().then(() => { $("play-best").textContent = "■ Stop"; })
    .catch(() => { $("status").textContent = "Couldn't play your recording."; });
}

// ---------- recording (raw PCM -> WAV, no codecs) ----------

let rec = null;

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
  $("rec").textContent = "■ Stop";
  $("rec").classList.add("recording");
  $("status").textContent = "Recording… read the sentence, then press Stop.";
}

async function stopRecording() {
  if (!rec) return;
  const { stream, ctx, chunks, timer } = rec;
  rec = null;
  clearTimeout(timer);
  stream.getTracks().forEach((t) => t.stop());
  const rate = ctx.sampleRate;
  await ctx.close();
  $("rec").textContent = "● Record";
  $("rec").classList.remove("recording");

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
  $("rec").disabled = true;
  try {
    const form = new FormData();
    form.append("audio", wav, "take.wav");
    form.append("sentence_id", state.sentence.id);
    form.append("player_id", state.player.id);
    const res = await fetch("/api/analyze", { method: "POST", body: form });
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
    renderPlayers();
    loadContrasts();
  } catch (e) {
    $("status").textContent = `Error: ${e.message}`;
  } finally {
    $("rec").disabled = !state.player;
  }
}

// ---------- wiring ----------

$("rec").addEventListener("click", () => {
  if (!state.player) { $("status").textContent = "Pick a player first."; return; }
  if (rec) stopRecording();
  else startRecording().catch((e) => { $("status").textContent = `Microphone error: ${e.message}`; });
});
$("retry").addEventListener("click", () => {
  state.result = null; $("result").hidden = true; renderSentence(); drawChart(); startRecording();
});
$("new-sentence").addEventListener("click", newSentence);
$("play").addEventListener("click", togglePlay);
$("play-best").addEventListener("click", toggleBest);
// "Try again" sits in the command panel: show it exactly while there is a result to retry
new MutationObserver(() => { $("retry").hidden = $("result").hidden; })
  .observe($("result"), { attributes: true, attributeFilter: ["hidden"] });
$("speed").addEventListener("input", (e) => setSpeed(e.target.value));
setSpeed(localStorage.getItem(SPEED_KEY) ?? 1);
// forget the earlier attempts' dots/arrows for this vowel (and the model reading's); scores stay
$("clear-dots").addEventListener("click", () => {
  if (state.player && state.selected) delete state.history[state.player.id]?.[state.selected.id];
  clearReading();
  hideTip();
  drawChart();
});

// ---------- players ----------

// a short-lived version kept players in the browser; fold anything it saved back into the server
async function mergeBrowserPlayers() {
  const raw = localStorage.getItem("vowelCoach.players");
  if (!raw) return;
  try {
    const res = await fetch("/api/players/merge", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: raw,
    });
    if (res.ok) localStorage.removeItem("vowelCoach.players");
  } catch { /* keep it and retry next time */ }
}

async function loadPlayers() {
  await mergeBrowserPlayers();
  state.players = await (await fetch("/api/players")).json();
  const saved = localStorage.getItem(PLAYER_KEY);
  state.player = state.players.find((p) => p.id === saved) || null;
  if (!state.players.length) openPlayerForm();
  renderPlayers();
}

async function selectPlayer(p, forceReload = false) {
  if (rec) return; // don't switch mid-recording
  const voiceChanged = forceReload || voice() !== p.voice;
  state.player = p;
  localStorage.setItem(PLAYER_KEY, p.id);
  state.result = null;
  $("result").hidden = true;
  $("status").textContent = "";
  renderPlayers();
  loadContrasts();
  if (voiceChanged) await loadTargets(); // kids/women/men have different target positions
  else { drawChart(); renderSentence(); }
}

function renderPlayers() {
  const list = $("players");
  list.replaceChildren();
  const v = state.selected;
  $("players-vowel").textContent = v ? `high scores for /${v.ipa}/` : "pick a vowel to see high scores";
  const top = v ? Math.max(0, ...state.players.map((p) => p.stats[v.id]?.best || 0)) : 0;

  for (const p of state.players) {
    const st = v && p.stats[v.id];
    const active = state.player?.id === p.id;
    const li = document.createElement("li");
    li.className = "player" + (active ? " active" : "");
    li.innerHTML = `
      <button class="pick" aria-pressed="${active}">
        <span class="avatar"></span>
        <span class="who"><b></b><small></small></span>
        <span class="best"></span>
      </button>
      <button class="icon edit" title="Edit player" aria-label="Edit player">✎</button>
      <button class="icon del" title="Delete player" aria-label="Delete player">×</button>`;
    const avatar = li.querySelector(".avatar");
    avatar.textContent = p.name.slice(0, 1).toUpperCase();
    avatar.dataset.voice = p.voice;
    li.querySelector(".who b").textContent = p.name;
    li.querySelector(".who small").textContent = `${p.age} · ${p.sex}`;
    const best = li.querySelector(".best");
    if (st?.attempts) {
      best.textContent = `${top > 0 && st.best === top ? "👑 " : ""}${st.best}`;
      best.title = `${st.attempts} attempt${st.attempts === 1 ? "" : "s"}`;
    } else best.textContent = v ? "—" : "";
    li.querySelector(".pick").addEventListener("click", () => selectPlayer(p));
    li.querySelector(".edit").addEventListener("click", () => openPlayerForm(p));
    li.querySelector(".del").addEventListener("click", () => deletePlayer(p));
    list.append(li);
  }
  if (!rec) $("rec").disabled = !state.player;
  $("who-practices").textContent = state.player ? `Playing: ${state.player.name}.` : "Pick a player to start.";
}

function openPlayerForm(p = null) {
  const f = $("player-form");
  f.hidden = false;
  f.dataset.editing = p?.id || "";
  f.elements.name.value = p?.name || "";
  f.elements.sex.value = p?.sex || "female";
  f.elements.age.value = p?.age || "adult";
  $("player-form-title").textContent = p ? `Edit ${p.name}` : "New player";
  $("player-error").textContent = "";
  $("add-player").hidden = true;
  f.elements.name.focus();
}

function closePlayerForm() {
  $("player-form").hidden = true;
  $("add-player").hidden = false;
}

async function savePlayer(e) {
  e.preventDefault();
  const f = e.target, id = f.dataset.editing;
  const body = { name: f.elements.name.value, sex: f.elements.sex.value, age: f.elements.age.value };
  const res = await fetch(id ? `/api/players/${id}` : "/api/players", {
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
  } else renderPlayers();
}

async function deletePlayer(p) {
  if (!confirm(`Delete ${p.name} and all their high scores?`)) return;
  const res = await fetch(`/api/players/${p.id}`, { method: "DELETE" });
  if (!res.ok) return;
  state.players = state.players.filter((x) => x.id !== p.id);
  delete state.history[p.id];
  if (state.player?.id === p.id) {
    state.player = null;
    localStorage.removeItem(PLAYER_KEY);
    loadContrasts(); // hides the card
    state.result = null;
    $("result").hidden = true;
  }
  renderPlayers();
  drawChart();
}

$("add-player").addEventListener("click", () => openPlayerForm());
$("player-cancel").addEventListener("click", closePlayerForm);
$("player-form").addEventListener("submit", savePlayer);

// ---------- vowel contrasts (app/contrast.py): the player's own pairs, e.g. "sheep" vs "ship" ----------

// Practice and Vowel contrasts are two tabs of one window; the last one picked is remembered
const TAB_KEY = "vowelCoach.tab";
let tabChosen = false; // the user (or picking a vowel) chose a tab this visit: don't restore the saved one

function showTab(id) {
  for (const t of document.querySelectorAll('#panel [role="tab"]')) {
    const on = t.id === id;
    t.setAttribute("aria-selected", String(on));
    $(t.getAttribute("aria-controls")).hidden = !on;
  }
}
for (const t of document.querySelectorAll('#panel [role="tab"]')) {
  t.addEventListener("click", () => { tabChosen = true; showTab(t.id); localStorage.setItem(TAB_KEY, t.id); });
}

async function loadContrasts() {
  loadVowelMap();
  const tab = $("tab-contrasts");
  if (!state.player) {
    tab.hidden = true; state.contrasts = [];
    if (tab.getAttribute("aria-selected") === "true") showTab("tab-practice");
    return;
  }
  const res = await fetch(`/api/players/${state.player.id}/contrasts`);
  state.contrasts = res.ok ? await res.json() : [];
  tab.hidden = false;
  if (localStorage.getItem(TAB_KEY) === "tab-contrasts" && !tabChosen) showTab("tab-contrasts");
  renderContrasts();
}

function renderContrasts() {
  const measured = state.contrasts.filter((c) => c.ratio != null);
  const weak = measured.filter((c) => c.color !== "green").length;
  $("contrasts-sub").textContent = !measured.length ? "practise more vowels to measure"
    : weak ? `${weak} of ${measured.length} pairs too close` : `all ${measured.length} measured pairs apart`;
  const ul = $("contrasts");
  ul.innerHTML = "";
  for (const c of state.contrasts) {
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

// ---------- the player's vowel map (app/vowelmap.py): each vowel's average vs. the native target ----------

const mapShown = () => (state.showMap && state.vowelMap?.vowels.filter((v) => v.score != null)) || [];

async function loadVowelMap() {
  const id = state.player?.id;
  const res = id ? await fetch(`/api/players/${id}/vowel-map`) : null;
  if (id !== state.player?.id) return; // switched player meanwhile
  state.vowelMap = res?.ok ? await res.json() : null;
  renderMapControls();
  drawChart();
}

function renderMapControls() {
  const m = state.vowelMap;
  $("map-controls").hidden = !m;
  $("show-map").checked = state.showMap;
  const n = m ? m.vowels.filter((v) => v.score != null).length : 0;
  $("show-map").nextElementSibling.textContent = `My vowel map (${n}/${m?.vowels.length || 0})`;
  const w = m?.weakest, t = w && state.targets.find((x) => x.id === w.id);
  const btn = $("practise-weakest");
  btn.hidden = !t;
  if (t) { btn.textContent = `Practise /${t.ipa}/`; btn.title = w.reason; }
}

$("show-map").addEventListener("change", (e) => {
  state.showMap = e.target.checked;
  localStorage.setItem("vowelCoach.showMap", state.showMap ? "1" : "0");
  hideTip();
  drawChart();
});
$("practise-weakest").addEventListener("click", () => {
  const t = state.targets.find((x) => x.id === state.vowelMap?.weakest?.id);
  if (t && !rec) selectVowel(t);
});

// a dashed line from the native target to the player's average, which is a diamond in its score colour
function drawVowelMap(svg, x, y) {
  const targets = Object.fromEntries(state.targets.map((t) => [t.id, t]));
  for (const v of mapShown()) {
    const t = targets[v.id];
    if (!t) continue;
    const px = x(v.f2), py = y(v.f1), sel = state.selected?.id === v.id;
    const g = el("g", { class: `map ${v.color}${sel ? " selected" : ""}` }, svg);
    el("line", { class: "map-line", x1: x(t.f2), y1: y(t.f1), x2: px, y2: py }, g);
    const d = el("rect", { class: "map-pt", x: px - 5, y: py - 5, width: 10, height: 10,
      transform: `rotate(45 ${px} ${py})` }, g);
    el("text", { class: "map-label", x: px + 10, y: py - 8 }, g).textContent = v.ipa;
    const hint = v.hint === "On target." ? "On target." : esc(v.hint);
    d.addEventListener("mouseenter", () => tipAt(d,
      `<b>Your /${esc(v.ipa)}/</b> · ${v.score}/100 · average of ${v.words} words` +
      `<br>F1 ${v.f1} Hz · F2 ${v.f2} Hz (native ${v.native[0]} · ${v.native[1]})<br>${hint}`));
    d.addEventListener("mouseleave", hideTip);
    d.addEventListener("click", () => { if (!rec) selectVowel(t); });
  }
}

// ---------- XP windows: Minimize folds a window to its title bar (remembered), Maximize fills the screen ----------

for (const win of document.querySelectorAll(".window[id]")) {
  const key = `vowelCoach.min.${win.id}`;
  const saved = localStorage.getItem(key);
  const min = saved === "1";
  win.classList.toggle("minimized", min);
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

const STRICTNESS_HINT = {
  lenient: "Widest targets: native readers average ~86 per word, but a wrong vowel can still score ~56.",
  balanced: "Native readers average ~73 per word; a wrong vowel ~36.",
  strict: "Narrowest targets: native readers average ~65 per word; a wrong vowel ~27.",
};

function showStrictness(level) {
  state.strictness = level;
  $("strictness").value = level;
  $("strictness").title = STRICTNESS_HINT[level] || "";
}

async function loadSettings() {
  const s = await (await fetch("/api/settings")).json();
  showStrictness(s.strictness);
}

// another level: other targets (ellipses), other bests; earlier dots were coloured by the old level
async function syncStrictness(level) {
  showStrictness(level);
  state.history = {};
  state.players = await (await fetch("/api/players")).json();
  state.player = state.players.find((p) => p.id === state.player?.id) || state.player;
  state.targets = await (await fetch(`/api/vowels?voice=${voice()}`)).json();
  if (state.selected) state.selected = state.targets.find((t) => t.id === state.selected.id);
  renderPlayers();
  updateBestButton();
}

$("strictness").addEventListener("change", async (e) => {
  if (rec) { e.target.value = state.strictness; return; } // not mid-recording
  const level = e.target.value;
  const res = await fetch("/api/settings", {
    method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ strictness: level }),
  });
  if (!res.ok) { e.target.value = state.strictness; return; }
  stopPlayback();
  await syncStrictness(level);
  await loadTargets(); // clears the result and the model reading (scored at the old level), redraws
  loadVowelMap(); // coloured against the new level's targets
});

loadSettings().then(loadPlayers).then(loadTargets).then(loadContrasts);
