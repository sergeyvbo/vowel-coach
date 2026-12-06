// Live formant tracking in the browser, for the live chart.
//
// A JavaScript copy of what the server does with Praat (app/formants.py: Sound.to_formant_burg with 5
// formants, the voice's ceiling, a 25 ms window), so the live dot lands where the scoring would put it:
//   resample to 2 x ceiling -> pre-emphasis from 50 Hz -> Gaussian window (Praat's, 2 x 25 ms long)
//   -> Burg LPC of order 10 -> roots of the polynomial -> formants = root angles, lowest first.
// Plus a voicing check (autocorrelation pitch and loudness), so only sung or held vowels are drawn.

const WINDOW_SEC = 0.05; // Praat's "window length 0.025" is the Gaussian's half-length
const ORDER = 10; // 2 x 5 formants, as Praat
const MIN_F0 = 70, MAX_F0 = 600;

// ---------- one frame -> { f1, f2, f0, rms } ----------

// Resample x (rate `sr`) to `fs` with a Hann-windowed sinc low-pass at fs/2 (fs < sr).
export function resample(x, sr, fs) {
  const ratio = sr / fs, K = 8, half = Math.ceil(K * ratio);
  const n = Math.floor(x.length / ratio), y = new Float64Array(n);
  for (let m = 0; m < n; m++) {
    const t = m * ratio, c = Math.round(t);
    let s = 0;
    for (let i = Math.max(0, c - half); i <= Math.min(x.length - 1, c + half); i++) {
      const u = (t - i) / ratio; // in output samples
      if (Math.abs(u) >= K) continue;
      const sinc = u === 0 ? 1 : Math.sin(Math.PI * u) / (Math.PI * u);
      s += x[i] * sinc * (0.5 + 0.5 * Math.cos((Math.PI * u) / K));
    }
    y[m] = s / ratio;
  }
  return y;
}

// Burg's method (Numerical Recipes' memcof, as Praat's): x[n] ~ sum_k d[k] x[n-k], k = 1..m
export function burg(x, m) {
  const n = x.length, d = new Float64Array(m + 1), wkm = new Float64Array(m + 1);
  const wk1 = Float64Array.from(x.subarray(0, n - 1)), wk2 = Float64Array.from(x.subarray(1));
  for (let k = 1; k <= m; k++) {
    let num = 0, den = 0;
    for (let j = 0; j < n - k; j++) { num += wk1[j] * wk2[j]; den += wk1[j] * wk1[j] + wk2[j] * wk2[j]; }
    if (den <= 0) return null;
    d[k] = (2 * num) / den;
    for (let i = 1; i < k; i++) d[i] = wkm[i] - d[k] * wkm[k - i];
    if (k === m) break;
    for (let i = 1; i <= k; i++) wkm[i] = d[i];
    for (let j = 0; j < n - k - 1; j++) {
      wk1[j] -= wkm[k] * wk2[j];
      wk2[j] = wk2[j + 1] - wkm[k] * wk1[j + 1];
    }
  }
  return d;
}

// Roots of z^m + c[1] z^(m-1) + ... + c[m] (Durand-Kerner), as [re, im] pairs.
export function roots(c) {
  const m = c.length - 1;
  const re = new Float64Array(m), im = new Float64Array(m);
  for (let i = 0; i < m; i++) { // start on a spiral: distinct, not symmetric
    const r = Math.pow(0.9, i), a = 0.4 + (2 * Math.PI * i) / m;
    re[i] = r * Math.cos(a); im[i] = r * Math.sin(a);
  }
  for (let it = 0; it < 500; it++) {
    let moved = 0;
    for (let i = 0; i < m; i++) {
      // p(z) by Horner
      let pr = 1, pi = 0;
      for (let k = 1; k <= m; k++) { const t = pr * re[i] - pi * im[i] + c[k]; pi = pr * im[i] + pi * re[i]; pr = t; }
      // prod (z - z_j), j != i
      let qr = 1, qi = 0;
      for (let j = 0; j < m; j++) {
        if (j === i) continue;
        const dr = re[i] - re[j], di = im[i] - im[j];
        const t = qr * dr - qi * di; qi = qr * di + qi * dr; qr = t;
      }
      const q2 = qr * qr + qi * qi || 1e-30;
      const sr = (pr * qr + pi * qi) / q2, si = (pi * qr - pr * qi) / q2;
      re[i] -= sr; im[i] -= si;
      moved = Math.max(moved, Math.abs(sr) + Math.abs(si));
    }
    if (moved < 1e-10) break;
  }
  return Array.from(re, (r, i) => [r, im[i]]);
}

// Formant frequencies (Hz, lowest first) of a frame already at rate fs = 2 x ceiling.
export function formantsOf(y, fs) {
  const n = y.length;
  // pre-emphasis from 50 Hz, then Praat's Gaussian window
  const a = Math.exp((-2 * Math.PI * 50) / fs), e12 = Math.exp(-12);
  const w = new Float64Array(n);
  for (let i = n - 1; i >= 1; i--) w[i] = y[i] - a * y[i - 1];
  w[0] = y[0];
  for (let i = 0; i < n; i++) {
    const u = i / (n - 1) - 0.5;
    w[i] *= (Math.exp(-12 * u * u) - e12) / (1 - e12);
  }
  const d = burg(w, ORDER);
  if (!d) return [];
  const c = [1];
  for (let k = 1; k <= ORDER; k++) c.push(-d[k]);
  const out = [];
  for (let [r, i] of roots(c)) {
    if (i <= 0) continue;
    const mag = Math.hypot(r, i);
    if (mag > 1) { r /= mag * mag; i /= mag * mag; } // reflect into the unit circle, as Praat
    const f = (Math.atan2(i, r) * fs) / (2 * Math.PI);
    const bw = (-Math.log(Math.hypot(r, i)) * fs) / Math.PI;
    if (f > 50 && f < fs / 2 - 50) out.push({ f, bw });
  }
  return out.sort((p, q) => p.f - q.f);
}

// Pitch by normalized autocorrelation: { f0, clarity } (clarity 0..1, ~1 for a steady voiced sound)
export function pitchOf(y, fs) {
  const n = y.length, lo = Math.floor(fs / MAX_F0), hi = Math.min(Math.ceil(fs / MIN_F0), n - 2);
  let best = 0, lag = 0;
  const r = new Float64Array(hi + 2);
  for (let k = lo - 1; k <= hi + 1; k++) {
    let s = 0, e1 = 0, e2 = 0;
    for (let i = 0; i + k < n; i++) { s += y[i] * y[i + k]; e1 += y[i] * y[i]; e2 += y[i + k] * y[i + k]; }
    r[k] = s / (Math.sqrt(e1 * e2) || 1);
  }
  for (let k = lo; k <= hi; k++) if (r[k] > best && r[k] >= r[k - 1] && r[k] >= r[k + 1]) best = r[k];
  // the first peak nearly as high as the best: multiples of the period score about as well (octave errors)
  for (let k = lo; k <= hi && !lag; k++) if (r[k] >= 0.9 * best && r[k] >= r[k - 1] && r[k] >= r[k + 1]) lag = k;
  if (!lag || best <= 0) return { f0: 0, clarity: 0 };
  // parabolic interpolation around the peak
  const den = r[lag - 1] - 2 * r[lag] + r[lag + 1], shift = den ? (0.5 * (r[lag - 1] - r[lag + 1])) / den : 0;
  return { f0: fs / (lag + shift), clarity: best };
}

// One analysis frame (the newest WINDOW_SEC of `x`, rate `sr`) -> { f1, f2, f0, clarity, rms }
export function analyzeFrame(x, sr, ceiling) {
  const fs = 2 * ceiling;
  const need = Math.ceil((WINDOW_SEC + 0.004) * sr);
  const part = x.length > need ? x.subarray(x.length - need) : x;
  const y = resample(part, sr, fs).subarray(0, Math.round(WINDOW_SEC * fs));
  let e = 0;
  for (const v of y) e += v * v;
  const rms = Math.sqrt(e / y.length);
  const { f0, clarity } = pitchOf(y, fs);
  const fm = formantsOf(y, fs);
  return { f1: fm[0]?.f ?? null, f2: fm[1]?.f ?? null, f3: fm[2]?.f ?? null, f0, clarity, rms };
}

// ---------- the microphone loop ----------

const MIN_CLARITY = 0.6; // voiced
const MIN_DB = -48; // and loud enough (dBFS of the frame)
const SMOOTH = 5; // median of the last frames (~80 ms at 60 fps)

// Calls onFrame({ f1, f2, f0, db, state }) about 60 times a second; state is "ok", "quiet", "unvoiced"
// or "lost" (voiced, but no plausible F1/F2). f1/f2 are smoothed (median of recent good frames, in log Hz).
// Listens to `source` (an audio node, e.g. the recording's mic input) if given -- in its own audio graph:
// a second AudioContext on the same stream can starve the first -- else opens the mic itself.
export async function startLive({ ceiling, limits, onFrame, source = null }) {
  const stream = source ? null : await navigator.mediaDevices.getUserMedia({
    audio: { echoCancellation: false, noiseSuppression: false, autoGainControl: false, channelCount: 1 },
  });
  const ctx = source ? source.context : new AudioContext();
  const src = source || ctx.createMediaStreamSource(stream);
  const an = ctx.createAnalyser();
  an.fftSize = 4096; // ~85 ms at 48 kHz: room for the 50 ms window
  src.connect(an);
  const buf = new Float32Array(an.fftSize);
  const recent = [];
  let raf = 0, stopped = false;
  const ok = (v, [lo, hi]) => v != null && v >= lo && v <= hi;
  const median = (a) => { const s = [...a].sort((p, q) => p - q); return s[s.length >> 1]; };

  const tick = () => {
    if (stopped) return;
    an.getFloatTimeDomainData(buf);
    const r = analyzeFrame(buf, ctx.sampleRate, ceiling);
    const db = 20 * Math.log10(r.rms || 1e-9);
    let state = "ok";
    if (db < MIN_DB) state = "quiet";
    else if (r.clarity < MIN_CLARITY) state = "unvoiced";
    else if (!ok(r.f1, limits.f1) || !ok(r.f2, limits.f2)) state = "lost";
    if (state === "ok") {
      recent.push([Math.log(r.f1), Math.log(r.f2)]);
      if (recent.length > SMOOTH) recent.shift();
    } else if (state !== "lost") recent.length = 0; // a new note starts fresh
    const f1 = recent.length ? Math.exp(median(recent.map((p) => p[0]))) : null;
    const f2 = recent.length ? Math.exp(median(recent.map((p) => p[1]))) : null;
    onFrame({ f1: state === "ok" ? f1 : null, f2: state === "ok" ? f2 : null, f0: r.f0, db, state });
    raf = requestAnimationFrame(tick);
  };
  raf = requestAnimationFrame(tick);

  return () => {
    stopped = true;
    cancelAnimationFrame(raf);
    try { src.disconnect(an); } catch { /* the graph is already gone */ }
    if (!source) {
      stream.getTracks().forEach((t) => t.stop());
      ctx.close();
    }
  };
}
