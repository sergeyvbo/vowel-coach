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

**▶ Listen** plays a model reading of the sentence (male voice for men, female for women and kids) and
shows how that reading scores against your targets as blue dots on the chart (position, glide and
r-colour; no length check, which needs the reader's other vowels). Not counted in anyone's scores.

**Players.** Each family member adds a profile (name, sex, adult/kid) and selects themselves in the
Players list. The profile picks the reference targets: adult men, adult women, or children
(Hillenbrand pools boys and girls aged 10–12), plus the matching Praat formant ceiling. Each player's
best score and attempt count per vowel are stored in `data/players.json` (override the path with the
`VOWEL_COACH_DATA` env var). The list shows everyone's best for the selected vowel, with 👑 for the leader.
Each player's best-scoring recording of every sentence is kept in `data/recordings/<player id>/<sentence id>.wav`
(▶ My best plays it); a better attempt replaces it, an equal or worse one doesn't. Deleting a player deletes
their recordings.

## Run

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m uvicorn app.main:app --port 8000
```

Open http://localhost:8000 (microphone access requires localhost or https).
The first start downloads `facebook/wav2vec2-base-960h` (~360 MB) into the Hugging Face cache.

### Share with the family (phones, other computers)

```powershell
winget install --id Cloudflare.cloudflared -e     # once
powershell -ExecutionPolicy Bypass -File scripts\share.ps1
```

Starts the app (if it isn't already running on port 8000) and a free Cloudflare
[quick tunnel](https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/do-more-with-tunnels/trycloudflare/),
then prints a `https://<random-words>.trycloudflare.com` address and copies it to the clipboard. HTTPS
means the microphone works on phones too. Everyone shares the players and high scores in
`data/players.json` on this PC. Ctrl+C stops sharing. Logs: `data/share-*.log`.

- The address changes on every start; a fixed one needs a free Cloudflare account and your own domain
  (a named tunnel).
- There is no login: anyone with the address can use the app (and add or delete players) while it runs.
- Works only while this PC is on and the script is running.

Analyze a file without the UI:

```powershell
.venv\Scripts\python -m scripts.analyze_file take.wav ae-1 man
```

## Tests

```powershell
.venv\Scripts\python -m unittest            # 54 tests, a few seconds (pytest works too, if installed)
$env:VOWEL_COACH_FAST=1; .venv\Scripts\python -m unittest   # skip the 3 that load wav2vec2
```

- `test_formants`: synthetic vowels with known formants (`tests/synth.py`) -- measurement accuracy,
  glide direction, glide ends kept out of a quiet neighbouring sound, nucleus detection.
- `test_scoring`, `test_sentences`: targets, plausibility limits, z / score / colour / hints, glide,
  r-colour and length checks; the sentence bank, spelling rules (voiced/voiceless, syllables).
- `test_players`, `test_api`: profiles, best scores, best recordings (replaced only by a higher
  score, deleted with the player), merging, request validation, and that every sentence has its
  readings. Player data goes to a temporary folder, never `data/`.
- `test_readings` (slow): end to end on the shipped readings -- the scores must equal
  `static/audio/readings.json`. If a change to alignment / measurement / scoring moves them on
  purpose, re-score readings.json; if it moves them by accident, this is where you find out.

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
| `static/audio/` | Model readings: best-of-N takes (`scripts/make_audio.py`, `chatterbox_takes.py`, `score_takes.py`) |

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

## Model readings

`static/audio/<man|woman>/<sentence id>.flac` (lossless: MP3 shifted the app's scores by 3–4 points on
average) are the best of many synthetic takes per sentence, scored exactly the way ▶ Listen scores them
(`static/audio/readings.json` records each pick). Two offline TTS models, each in its own environment:

- [Kokoro-82M](https://huggingface.co/hexgrad/Kokoro-82M) (Apache 2.0) via `kokoro-onnx`, CPU —
  `requirements-tts.txt`. Kokoro is deterministic, so takes are random blends of 2–3 voices of the right
  sex at random speeds (0.8–1.0), with full stress forced on every target word.
- [Chatterbox](https://huggingface.co/ResembleAI/chatterbox) (MIT), NVIDIA GPU —
  `requirements-chatterbox.txt`. Each take clones a Kokoro reference voice (am_puck / am_adam,
  af_sarah / af_nova) with random style settings; it samples, so every take differs.

```powershell
.venv-tts\Scripts\python -m scripts.make_audio search --takes 160 --stress          # data/tts_search/
.venv-chatterbox\Scripts\python -m scripts.chatterbox_takes --takes 20 --part 0/3    # (run 0/3, 1/3, 2/3 in parallel)
.venv\Scripts\python -m scripts.score_takes --dir data/tts_search                    # vowel score + transcript check
.venv\Scripts\python -m scripts.score_takes --dir data/tts_search_cb
.venv-tts\Scripts\python -m scripts.make_audio export --from-search data/tts_search data/tts_search_cb
```

Takes whose wav2vec2 transcript is clearly worse than the sentence's best take (character error rate
more than 0.10 above it) are skipped: 16 of the 144 top-scoring takes had a garbled or doubled word.
Results (Nov 2026), mean ▶ Listen score over the 72 sentences:

| Readings | Man | Woman |
|---|---|---|
| Kokoro, one random take (average) | 42 | 42 |
| Earlier shipped version (best of 27 Kokoro voice/speed takes) | 59 | 62 |
| Kokoro, best of 160 blends | 69 | 72 |
| Chatterbox, best of 20 | 81 | 77 |
| Best of both (+ transcript check) | 83 | 81 |
| **Shipped: + 120 Chatterbox takes for the 54 readings below 80** | **86** | **85** |

Per vowel (man / woman): /ʌ/ 93/94, /ɝ/ 93/91, /eɪ/ 89/90, /ɑ/ 91/86, /oʊ/ 88/84, /u/ 88/81, /ɔ/ 89/94,
/i/ 87/91, /ɛ/ 84/86, /æ/ 74/73, /ɪ/ 79/75, /ʊ/ 71/76. Gains flatten with more takes (+2 per doubling).
The extra takes for weak readings (`chatterbox_takes --takes 120 --below 80 --refs "{kokoro}" "cbbest_{group}"`,
~1.5 h on an RTX 5070 Ti) lifted 25 of 54 above 80; `cbbest_<group>` (a reference stitched from the
best Chatterbox takes so far) won 19 of the 45 that improved. The 29 still below 80 (mostly /æ ɪ ʊ/,
e.g. uh-2 at 50/54) top out there across all 120 takes: the sentence context, not the luck of the draw.

Why a natural voice needs this: compared with the isolated-word targets, connected speech is centralized
(front vowels' F2 too low, /ɑ ɔ/ F1 too low) and /oʊ uː/ are fronted, as in much present-day American
speech. Real native readers will probably lose points the same way — see the calibration caveat above.
The selection optimizes for this scorer, so a reading's score says it is a good *example*, not that the
scorer is right.

## Known limitations / next steps

- **Sentence-level targets.** Targets come from careful isolated words (1995, mostly Michigan); natural
  sentences — even good American TTS, take for take — score ~40–60. Calibrating on native read sentences
  (e.g. TIMIT) or loosening the thresholds for sentences would make scores fairer.
- **Speaker normalization.** Formants depend on vocal-tract size, so the male/female switch is crude.
  A per-player size factor estimated from F3/F4 (accent-robust, unlike Lobanov normalization on the
  player's own F1/F2, which would absorb accent errors) would tighten the targets.
- **Vowel boundaries are heuristic.** CTC character spikes are approximate; very short vowels are
  widened to 60 ms. For phone-accurate boundaries plug in Montreal Forced Aligner behind
  `align_vowels()` (same return type).
- **Glide endpoints** are measured at 20% / 80% of the aligner's vowel interval trimmed to the loud
  nucleus (within 12 dB of the peak), which keeps them out of most consonant transitions. In open
  syllables ("gray", "go") they can still run into the next word, so those arrows are sometimes
  huge; overshoot is not penalized. Connected-speech arrows are typically ~2x the native hVd glide.
- **Length context** uses spelling to guess a following voiceless consonant and counts syllables from spelling.
- **Cot–caught**: many GA speakers merge ɑ/ɔ; consider making ɔ optional.
- Hillenbrand's speakers were mostly from Michigan, so æ sits fronter than ɛ in the reference —
  that's real dialect data, not a bug.
- Calibrated on careful isolated words, not on sentences read by natives; the app itself has only
  been run end-to-end with Windows TTS voices, not yet with real microphone recordings.
