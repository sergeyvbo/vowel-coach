# Vowel Coach — General American vowel practice

Click a vowel on the F1/F2 chart, read the sentence aloud, and see where each target
vowel landed. Green ellipse = GA target range; points are green / yellow / red by distance;
hover a point to see its word. You get a 0–100 score and can retry. Dots from earlier
attempts at the same vowel stay on the chart and fade out over the next 10 attempts
(`FADE_ATTEMPTS` in `static/app.js`).

**Players.** Each family member adds a profile (name, sex, adult/kid) and selects themselves in the
Players list. The profile picks the reference targets: adult men, adult women, or children
(Hillenbrand pools boys and girls aged 10–12), plus the matching Praat formant ceiling. Each player's
best score and attempt count per vowel are stored in `data/players.json` (override the path with the
`VOWEL_COACH_DATA` env var). The list shows everyone's best for the selected vowel, with 👑 for the leader.

## Run

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m uvicorn app.main:app --port 8000
```

Open http://localhost:8000 (microphone access requires localhost or https).
The first start downloads `facebook/wav2vec2-base-960h` (~360 MB) into the Hugging Face cache.

Analyze a file without the UI:

```powershell
.venv\Scripts\python -m scripts.analyze_file take.wav ae-1 man
```

## How it works

```
browser mic ──raw PCM──▶ WAV ──▶ POST /api/analyze
   1. wav2vec2 char-CTC + Viterbi forced alignment of the known sentence  (app/aligner.py)
      → vowel interval = end of preceding consonant … onset of next letter
   2. Praat Burg LPC (parselmouth): median F1/F2 over middle 40% of interval  (app/formants.py)
   3. Mahalanobis distance to the native distribution → color, score, hint   (app/scoring.py)
```

| File | Purpose |
|---|---|
| `app/vowels.py` | Reference groups (man / woman / child), Praat formant ceilings |
| `app/h95_targets.json` | Native targets: mean, SD, F1–F2 correlation per vowel and group (generated) |
| `scripts/calibrate.py` | Calibration against the Hillenbrand recordings (see below) |
| `app/players.py` | Player profiles + per-vowel high scores (JSON file, atomic writes) |
| `app/sentences.py` | Sentence bank; mark vowel letters with `[ ]`, e.g. `P[a]t's c[a]t` |
| `app/scoring.py` | All thresholds (ellipse size, color cut-offs, score curve) |
| `static/` | Vanilla JS UI: SVG chart, AudioWorklet recorder, WAV encoder |

Browser audio processing (echo cancellation, noise suppression, AGC) is disabled because it distorts formants.

## Calibration

Everything is calibrated on the original recordings of Hillenbrand, Getty, Clark & Wheeler (1995):
1,668 "h_d" words from 45 men, 48 women and 46 children aged 10–12, with hand-checked formants and
vowel boundaries ([GitHub mirror](https://github.com/santiagobarreda/hillenbrand_et_al_1995), MIT).

```powershell
# download h95-alldata.zip into reference\h95, unzip it, then unzip men/women/kids.zip into same-named folders
.venv\Scripts\python -m scripts.calibrate stats              # rebuild app/h95_targets.json
.venv\Scripts\python -m scripts.calibrate measure --ceilings # our Praat measurement vs. hand-checked values
.venv\Scripts\python -m scripts.calibrate score              # native-speaker score distribution
.venv\Scripts\python -m scripts.calibrate align              # aligner timing vs. hand-marked vowels
```

Results (Nov 2026):

| Check | Result |
|---|---|
| Formant measurement vs. hand-checked | median error ≈ 10 Hz (F1), 20–30 Hz (F2); gross errors (>20 % off) 0 % men, 1 % women, 1.5 % kids |
| Praat ceiling | men 5250, women 5750, kids 6000 Hz (kids at 8000 Hz had 17 % gross errors) |
| Targets | built from the recordings **as measured by this pipeline**, so measurement bias is absorbed; tilted ellipses use the real F1–F2 correlation |
| Native speakers, held-out half | 81 % green, 16 % yellow, 4 % red, mean score 83 |
| Aligner window inside true vowel | 99.9 % (median offset −8 ms; was 97 %, +65 ms late before the start-after-consonant fix) |

Caveat: the recordings are isolated words read carefully; vowels in running sentences are shorter and
less extreme, so natives reading the practice sentences will likely score somewhat lower.

## Known limitations / next steps

- **Speaker normalization.** Formants depend on vocal-tract size, so the male/female switch is crude.
  Add a calibration step (read all 12 vowels once) and compare in Lobanov-normalized space.
- **Vowel boundaries are heuristic.** CTC character spikes are approximate; very short vowels are
  widened to 60 ms. For phone-accurate boundaries plug in Montreal Forced Aligner behind
  `align_vowels()` (same return type).
- **Diphthongs** (eɪ, oʊ) are measured at their midpoint only; plot a trajectory (20/50/80 %) instead.
- **Cot–caught**: many GA speakers merge ɑ/ɔ; consider making ɔ optional.
- Hillenbrand's speakers were mostly from Michigan, so æ sits fronter than ɛ in the reference —
  that's real dialect data, not a bug.
- Calibrated on careful isolated words, not on sentences read by natives; the app itself has only
  been run end-to-end with Windows TTS voices, not yet with real microphone recordings.
