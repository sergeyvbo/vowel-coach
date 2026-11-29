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
      → vowel interval = onset of bracketed vowel letters … onset of next letter
   2. Praat Burg LPC (parselmouth): median F1/F2 over middle 40% of interval  (app/formants.py)
   3. z-distance to target mean/SD → color, score, articulatory hint          (app/scoring.py)
```

| File | Purpose |
|---|---|
| `app/vowels.py` | GA reference means for men / women / children (Hillenbrand et al. 1995), approximate SDs |
| `app/players.py` | Player profiles + per-vowel high scores (JSON file, atomic writes) |
| `app/sentences.py` | Sentence bank; mark vowel letters with `[ ]`, e.g. `P[a]t's c[a]t` |
| `app/scoring.py` | All thresholds (ellipse size, color cut-offs, score curve) |
| `static/` | Vanilla JS UI: SVG chart, AudioWorklet recorder, WAV encoder |

Browser audio processing (echo cancellation, noise suppression, AGC) is disabled because it distorts formants.

## Known limitations / next steps

- **Reference spread is approximate.** SDs are a fixed fraction of the mean. Replace with the
  real Hillenbrand SDs, or better:
- **Speaker normalization.** Formants depend on vocal-tract size, so the male/female switch is crude.
  Add a calibration step (read all 12 vowels once) and compare in Lobanov-normalized space.
- **Vowel boundaries are heuristic.** CTC character spikes are approximate; very short vowels are
  widened to 60 ms. For phone-accurate boundaries plug in Montreal Forced Aligner behind
  `align_vowels()` (same return type).
- **Diphthongs** (eɪ, oʊ) are measured at their midpoint only; plot a trajectory (20/50/80 %) instead.
- **Cot–caught**: many GA speakers merge ɑ/ɔ; consider making ɔ optional.
- Hillenbrand's speakers were from Michigan, so æ sits fronter/higher than ɛ in the reference —
  that's real dialect data, not a bug. Swap the table if you want a different GA reference.
- Tested end-to-end with Windows TTS voices, not yet with real human recordings — expect to tune
  `scoring.py` thresholds once you try your own voice.
