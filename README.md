# Vowel Coach — General American vowel practice

Click a vowel on the F1/F2 chart, read the sentence aloud, and see where each target
vowel landed. Green ellipse = GA target range; points are green / yellow / red by distance;
hover a point to see its word. You get a 0–100 score and can retry.

Besides the vowel's position, the score breakdown shows:

- **Length** (every vowel): GA keeps tense and lax vowels apart in length as well as quality —
  /ɪ ɛ ʊ ʌ/ are ~0.82× a speaker's average vowel, /æ ɔ eɪ/ ~1.15×. Your vowel is compared with
  *your own* other vowels, so it unlocks once you have practised at least one other vowel.
  Counts for 20 % of the score.
- **Glide** (/eɪ/, /oʊ/): these should move toward [ɪ] / [ʊ]. The chart draws your 20 %→80 % movement as
  an arrow next to the native one (dashed green). Averaged 50/50 with position per word. Shown but not
  scored for kids (formant tracking in children's voices is too noisy).
- **R-colouring** (/ɝ/): F3 must drop low; a "European" ö-like vowel has the right F1/F2 but a high F3.
  Averaged 50/50 with position per word. Dots from earlier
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
   2. Praat Burg LPC (parselmouth): median F1/F2/F3 over middle 40% of interval,
      F1/F2 at 20% and 80% for the glide                                     (app/formants.py)
   3. vowel length: interval tightened to the loud nucleus (within 12 dB of the intensity peak),
      ÷ speaking rate, corrected for a following voiceless consonant; sentence-final word skipped
   4. Mahalanobis distance to the native distribution → color, score, hint; glide, F3 and
      length checks                                                          (app/scoring.py)
```

| File | Purpose |
|---|---|
| `app/vowels.py` | Reference groups (man / woman / child), Praat formant ceilings |
| `app/h95_targets.json` | Native targets: mean, SD, F1–F2 correlation per vowel and group (generated) |
| `scripts/calibrate.py` | Calibration against the Hillenbrand recordings (see below) |
| `app/players.py` | Player profiles, per-vowel high scores, recent vowel lengths (JSON file, atomic writes) |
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
.venv\Scripts\python -m scripts.calibrate align              # aligner timing + vowel length vs. hand-marked
```

Results (Nov 2026):

| Check | Result |
|---|---|
| Formant measurement vs. hand-checked | median error ≈ 10 Hz (F1), 20–30 Hz (F2); gross errors (>20 % off) 0 % men, 1 % women, 1.5 % kids |
| Praat ceiling | men 5250, women 5750, kids 6000 Hz (kids at 8000 Hz had 17 % gross errors) |
| Targets | built from the recordings **as measured by this pipeline**, so measurement bias is absorbed; tilted ellipses use the real F1–F2 correlation |
| Native speakers, held-out half | 81 % green, 16 % yellow, 4 % red, mean score 83 |
| Aligner window inside true vowel | 99.9 % (median offset −8 ms; was 97 %, +65 ms late before the start-after-consonant fix) |
| Vowel length vs. hand-marked | per-word error ±9 % (log SD 0.087) after the loudness refinement; aligner alone was ±20 % and squashed the long/short contrast (/æ/ 1.02×, /ʊ/ 0.99×) |
| Native length ratios as measured by the app | within ~0.05 of Hillenbrand's for every vowel (e.g. /æ/ 1.14 vs 1.16, /ɪ/ 0.85 vs 0.82, /u/ 1.00 vs 1.00) |
| Glide (/eɪ/, /oʊ/) | native adults: 81–87 % green, ~5 % red (green ≥ 50 % of the average native glide — ~85th percentile); kids 15 % red → not scored |
| R-colouring (/ɝ/) | natives 93–98 % green; a non-rhotic vowel (F3 ≈ 2500 Hz for men) is z ≈ 8, red |

Caveat: the recordings are isolated words read carefully; vowels in running sentences are shorter and
less extreme, so natives reading the practice sentences will likely score somewhat lower. The length
check's allowances for sentence context and speaking-rate normalization (`CONTEXT_LOG_DUR_SD`,
`BASELINE_LOG_DUR_SD` in `app/scoring.py`) are estimates, not calibrated; as set, swapping a lax vowel
for a tense one (/ɪ/ at 1.15×) scores yellow (~50), and an /ɪ/ at 1.05× still passes.

## Known limitations / next steps

- **Speaker normalization.** Formants depend on vocal-tract size, so the male/female switch is crude.
  Add a calibration step (read all 12 vowels once) and compare in Lobanov-normalized space.
- **Vowel boundaries are heuristic.** CTC character spikes are approximate; very short vowels are
  widened to 60 ms. For phone-accurate boundaries plug in Montreal Forced Aligner behind
  `align_vowels()` (same return type).
- **Glide endpoints in open syllables** ("gray", "go") can run into the next word, so those arrows are
  sometimes huge; overshoot is not penalized.
- **Length context** uses spelling to guess a following voiceless consonant and counts syllables from spelling.
- **Cot–caught**: many GA speakers merge ɑ/ɔ; consider making ɔ optional.
- Hillenbrand's speakers were mostly from Michigan, so æ sits fronter than ɛ in the reference —
  that's real dialect data, not a bug.
- Calibrated on careful isolated words, not on sentences read by natives; the app itself has only
  been run end-to-end with Windows TTS voices, not yet with real microphone recordings.
