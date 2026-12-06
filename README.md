# Vowel Coach — General American vowel practice

Pick a sound, read the sentence aloud, and see where each target vowel landed on the F1/F2 chart.
Green ellipse = GA target range; points are green / yellow / red by distance; hover a point to see its
word. You get a 0–100 score and can retry.

**Two views** (the right-hand window; the chart on the left follows it):

- **My sounds** (the start page): the player's vowel map on the chart, a tile per sound (its map score,
  or how many words it still needs), **▶ Practise next** (the furthest-off sound), and the Pairs & voicing
  meters.
- **One sound** — or **a minimal pair** (the last row of tiles, or click a pair under Pairs & voicing; `#i-ih`) (click a tile, a chart symbol or Practise next; the address becomes `#ih`, so the browser's
  Back button returns): How to make it, a progress strip (centre, consistency, best, length, pairs), the sentence
  with ▶ Listen / ▶ My best, one big **● Record** button (Space also records and stops; after a result it
  becomes Try again), the result, this sound's pairs and a leaderboard. The chart shows this sound and the
  ones it's confused with; the rest fade.

The menu bar holds the rest: **Go** (My sounds, Practise next, recent sounds), **View** (clear earlier
attempts, How to make it), **Options** (strictness, listen speed), **Help**, and the **👤 player** menu
(switch, new, edit, delete).

**Live dots** (while recording): a small red dot follows your voice on the chart with a 3-second trail, and a
bigger purple dot follows the red one on a critically damped spring (in log Hz, settling in ~0.5 s), so
one-frame jumps barely move it. They pass through every vowel of the sentence; the scored words appear as dots
when you stop. They listen to the recording's own mic stream, and a failure there never stops the recording.
The formants are measured in the browser (`static/live.js`) the way the server
measures words: Burg LPC, 5 formants, the voice's Praat ceiling, 25 ms Gaussian window, pre-emphasis from
50 Hz; only voiced, loud-enough frames count, smoothed by a median of the last 5 (~80 ms). Against Praat on
2,485 voiced frames (12 of the player's recordings, 12 model readings): median error F1 1.8 %, F2 1.2 %; 10 %
of frames off by over 20 %, mostly consonant transitions (where the trail jumps); 0.6 ms per frame.
On synthetic held vowels it recovers the formants at a 110 Hz pitch, but from ~220 Hz F1 snaps to a
harmonic, in Praat as much as here, so the dots are less reliable for high voices.

Besides the vowel's position, the score breakdown shows:

- **Length** (every vowel): GA keeps tense and lax vowels apart in length as well as quality —
  /ɪ ɛ ʊ ʌ/ are ~0.82× a speaker's average vowel, /æ ɔ eɪ/ ~1.15×. Your vowel is compared with
  *your own* other vowels, so it unlocks once you have practised at least one other vowel.
  Counts for 20 % of the score.
- **Glide** (/eɪ/, /oʊ/, /aɪ/, /aʊ/, /ɔɪ/): these should move toward [ɪ] / [ʊ]. The chart draws your 20 %→80 % movement as
  one arrow per attempt (the average of its words; hover a word for its own) next to the native one (dashed green). Averaged 50/50 with position per word. Shown but not
  scored for kids (formant tracking in children's voices is too noisy).
- **R-colouring** (/ɝ/): F3 must drop low; a "European" ö-like vowel has the right F1/F2 but a high F3.
  Averaged 50/50 with position per word. Dots from earlier
attempts at the same vowel stay on the chart and fade out over the next 10 attempts
(`FADE_ATTEMPTS` in `static/app.js`).

**▶ Listen** plays a model reading of the sentence (male voice for men, female for women and kids) and
shows how that reading scores against your targets as blue dots on the chart (position, glide and
r-colour; no length check, which needs the reader's other vowels). Not counted in anyone's scores.

**Players.** Each family member adds a profile (name, sex, adult/kid) and picks themselves in the
👤 menu. The profile picks the reference targets: adult men, adult women, or children
(boys and girls aged 10–12 pooled), plus the matching Praat formant ceiling. The targets describe
natives *reading sentences* (see Calibration). Each player's
best score and attempt count per vowel are stored in `data/players.json` (override the path with the
`VOWEL_COACH_DATA` env var). A sound's leaderboard shows everyone's best for it, with 👑 for the leader.
Each player's best-scoring recording of every sentence is kept in
`data/recordings/<player id>/<strictness>/<sentence id>.wav` (▶ My best plays it); a better attempt replaces
it, an equal or worse one doesn't. Deleting a player deletes their recordings.

**Strictness** (Options menu; for everyone, saved in `data/settings.json`) sets how wide the targets are:

| Level | Native readers, mean per word | A wrong vowel (/ɪ/ for /i/ …) |
|---|---|---|
| Lenient | 86 (85 % green) | 57 (42 % green) |
| Balanced (default) | 73 (67 % green) | 36 (23 % green) |
| Strict | 65 (57 % green) | 27 (17 % green) |

Scores at different levels aren't comparable, so attempts, bests and best recordings are kept per level:
switching shows that level's high scores, and switching back brings the others back. (Scores from before
the sentence-level targets were reset on 30 Nov 2026; the old file and recordings are in `data/archive/`.)

**Vowel contrasts** (Pairs & voicing in My sounds, and each sound's own pairs on its page) check whether a player keeps six commonly
confused pairs apart — /i/–/ɪ/ sheep–ship, /ɪ/–/ɛ/ bit–bet, /ɛ/–/æ/ bed–bad, /æ/–/ɑ/ cat–cot, /ɑ/–/ʌ/ cot–cut,
/u/–/ʊ/ pool–pull. It compares the player with *themselves*, not with fixed targets: the gap between their
own two vowels (their last 30 words of each, any sentence, any strictness), measured along the natives'
direction as a share of the natives' gap, in log Hz, so a bigger or smaller voice doesn't matter and an
accent's overall shift doesn't either — only whether the vowels are distinct. 1.0× = as far apart as native
readers, 0 = merged, below 0 = the wrong way round. Colours come from native readers measured from as few
words as a player starts with (5 of each): green = what 85 % of them reach, yellow = 95 %
(`scripts/calibrate_sentences.py`, stored in `app/sentence_targets.json` "contrasts"; /u/–/ʊ/ rests on only
6 speakers — few corpus words qualify for /u/). Needs 3 words of each vowel. Hovering a pair draws both
vowels on the chart: the natives' in green, the player's in the pair's colour.

**Minimal pairs** (practice for those six pairs, `PAIR_SENTENCES` in `app/sentences.py`): lists of three word
pairs that differ only in the vowel, read in turn — "Sheep, ship. Seat, sit. Beat, bit." `[ ]` marks the pair's
first vowel, `{ }` its second; the k-th of each are a word pair. Each word is scored against its own vowel's
target (Position), and half the score is the **Contrast** of that one reading: its /a/ words against its /b/
words, the same ratio as the Pairs meter, put on the app's colour scale (the pair's yellow threshold = 33, green =
67, the natives' median = 100). No length check. The chart shows both ellipses, the natives' two targets joined by
a dashed green line, and each word pair joined in its own contrast colour (the model reading's in blue). The
words' formants go into each vowel's history, so pair practice feeds the vowel map and the Pairs meters; the
score is kept under the pair's id ("i-ih") like a vowel's, with its own best and leaderboard.

**My vowel map** (the chart in My sounds) draws where each of the player's vowels sits on
average: a diamond at the average of their last 30 words of it (any sentence, any strictness; shown from 5
words), joined by a dotted line to the native target and coloured by the same distance as a word's dot.
Hover a diamond for the numbers and which way to move. A sound's page shows this as **Centre** (where you
aim), next to **Consistency**: the mean of those same words' own scores, which drops when the words
scatter around the target even though their average sits in the middle. An average is steadier than one word, so it lands
nearer the target: held-out native readers (LibriSpeech test-clean) score 87 at balanced from 5 words and
89 from 10, with 86–89 % of their vowels green (per word: ~73). A vowel said as its neighbour is mostly
caught (native /i/ placed as /ɪ/: 6–15 % green), but not always where targets are close (/ɑ/ as /ʌ/:
~45–50 % green); the Pairs & voicing meters measure those pairs directly. **Practise next** picks
the furthest-off vowel; when all are green, the vowel still missing from the map.

**Weak syllables.** Natives say the unstressed vowels of a sentence — "the", "a", "to", "of", "and",
the "-et" of "basket", the "a-" of "alone" — as a short, weak "uh"; giving every syllable a full vowel
is one of the clearest marks of an accent. The sentence shows these words with a dotted underline
(coloured after an attempt), and the result gets a "Weak syllables" row. They're found automatically
from the CMU Pronouncing Dictionary (`scripts/calibrate_sentences.py mark-reduced` → `app/reduced_vowels.json`:
106 vowels in 64 of the 72 sentences; "the" before a vowel and sentence-final words keep a full vowel and
aren't checked). The score is each vowel's length relative to the sentence's stressed target vowels, against
native readers measured the same way (theirs average 0.3×): 100 up to what 75 % of natives' sentences
reach, 0 at the typical full vowel. On held-out readers: natives' sentences 92 (90 % green), the same slots
with full vowels 17 (79 % red). The vowel quality ("uh"-ness) is measured too but only feeds the hint — it
barely separates reduced from full vowels, since a native's schwa takes its colour from the consonants
around it. Shown, not counted in the vowel score (`REDUCTION_WEIGHT` in `app/reduction.py`).

**Diphthongs /aɪ aʊ ɔɪ/** (PRICE "hide", MOUTH "loud", CHOICE "boy"; 6 sentences each). Their symbols are
nudged aside on the chart, with a thin line back to their point: the middle of /aɪ/ and /aʊ/ is the same spot (men 666/1349 vs 681/1363 Hz, on
top of /ʌ/), so what tells them apart is the glide — F2 rises in /aɪ/ (+374 Hz) and /ɔɪ/ (+445), falls in
/aʊ/ (−290). Scored like /eɪ oʊ/: position, averaged with the glide. On held-out native readers (Balanced):
/aɪ/ 74 per word (68 % green), /aʊ/ 85 (88 %), /ɔɪ/ 72 (66 %) — like /eɪ/ 77, /oʊ/ 64. The same vowels
scored as the wrong diphthong: /aɪ/ as /aʊ/ 44 (4 % green), /aʊ/ as /aɪ/ 34 (2 %), /ɔɪ/ as /oʊ/ 37 (7 %);
position alone would pass /aɪ/↔/aʊ/ (85), the glide direction catches it.

**Voicing: vowel length before voiced endings.** Natives hold a vowel clearly longer before b/d/g/v/z
("bag", "bed") than before p/t/k/f/s ("back", "bet"): 1.36× in the read corpus (men 1.38×, women 1.34×).
Listeners hear the final consonant largely from this, and speakers of languages that devoice final
consonants (Russian, German, Polish…) tend to make both equally long. The app compares the same vowel
in both contexts (`app/voicing.py`): the rate-normalized length of each target word before a voiced or
voiceless consonant (classified from the CMU dictionary: `scripts/calibrate_sentences.py mark-codas` →
`app/word_codas.json`, 242 words, 49 sentences with both kinds; the sentence's last word is left out,
since everyone lengthens it), the difference within each vowel, pooled.
- *Under Pairs & voicing in My sounds*, a **Voicing** meter from the player's last 100 such words: the share of the
  natives' difference (1.0 = native, 0 = none). It needs 10 words of each kind — with fewer, single words
  vary too much (a reader with no difference at all came out green 16–29 % of the time at 4–8 words). Colours:
  what 85 % / 95 % of natives reach from 10 words (green from 0.49, red below 0.11). Held-out natives: 76 %
  green, 11 % red; a simulated reader with no difference: 10 % green, 70 % red. The model readings: 1.27× / 1.30×, green.
- *Under each result*, a **Voicing** row with the ratio in that sentence ("grabbed" vs "fat", "rat"),
  shown but not judged: one sentence has only a word or two of each kind (the model readings' single
  sentences range 0.65×–3.0×).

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
then prints `https://sergeyvbo.github.io/vowel-coach/?api=https://<random-words>.trycloudflare.com` and
copies it to the clipboard. The page itself (`static/`) is on GitHub Pages (published by
`.github/workflows/pages.yml` on every push to `main` that touches `static/`); only the API runs here,
reached through the tunnel. The page remembers the `?api=` address; when it can't reach it (a new tunnel),
it asks for the new one. The server accepts calls from `https://sergeyvbo.github.io` (CORS; set
`VOWEL_COACH_ORIGINS` to change). HTTPS means the microphone works on phones too. Everyone shares the players and high scores in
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
.venv\Scripts\python -m unittest            # 94 tests, a few seconds (pytest works too, if installed)
$env:VOWEL_COACH_FAST=1; .venv\Scripts\python -m unittest   # skip the 3 that load wav2vec2
```

- `test_formants`: synthetic vowels with known formants (`tests/synth.py`) -- measurement accuracy,
  glide direction, glide ends kept out of a quiet neighbouring sound, nucleus detection.
- `test_aligner`: the CTC Viterbi alignment, including sentences over 63 characters.
- `test_calibrate_sentences`: which corpus words count as targets, speaker-balanced fitting.
- `test_scoring`, `test_sentences`: targets, plausibility limits, z / score / colour / hints, glide,
  r-colour and length checks; the sentence bank, spelling rules (voiced/voiceless, syllables).
- `test_reduction`: which vowels count as unstressed, the length score, the check on synthetic speech.
- `test_voicing`: voiced/voiceless endings from the dictionary, the within-vowel comparison, the meter, history.
- `test_vowelmap`: averages, colours, the 5-word minimum, which vowel to practise next, the endpoint.
- `test_contrast`: the contrast ratio (native-like 1, merged 0, voice size cancels out), colours, history.
- `test_settings`: the strictness levels (ordered spreads, persisted, targets follow the setting).
- `test_players`, `test_api`: profiles, best scores kept per strictness, best recordings (replaced only
  by a higher score, deleted with the player), merging, request validation, and that every sentence has its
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
| `app/sentence_targets.json` | Native targets (default): mean, SD, F1–F2 correlation, length, glide, F3 per vowel and group (generated) |
| `app/h95_targets.json` | Isolated-word targets from the Hillenbrand recordings (generated; `VOWEL_COACH_TARGETS=h95` uses them) |
| `scripts/calibrate_sentences.py` | Sentence-level calibration on LibriSpeech + CMU ARCTIC (see below) |
| `scripts/calibrate.py` | Measurement / aligner calibration against the Hillenbrand recordings (see below) |
| `app/players.py` | Player profiles, per-vowel high scores, recent vowel lengths (JSON file, atomic writes) |
| `app/sentences.py` | Sentence bank; mark vowel letters with `[ ]`, e.g. `P[a]t's c[a]t`; minimal-pair lists also use `{ }` |
| `app/reduction.py`, `app/reduced_vowels.json` | Weak-syllable check; each sentence's unstressed vowels (generated) |
| `app/voicing.py`, `app/word_codas.json` | Vowel length before voiced / voiceless endings; each sentence's endings (generated) |
| `app/contrast.py` | Vowel contrasts from the player's own recent formants; the contrast within one minimal-pair reading |
| `app/vowelmap.py` | The player's vowel map: each vowel's average vs. the target, what to practise next |
| `app/scoring.py` | All thresholds (ellipse size, color cut-offs, score curve) |
| `static/` | Vanilla JS UI: SVG chart, AudioWorklet recorder, WAV encoder |
| `static/live.js` | The live dots' in-browser formant tracker (Praat's Burg method in JS) and mic loop |
| `static/audio/` | Model readings: best-of-N takes (`scripts/make_audio.py`, `chatterbox_takes.py`, `score_takes.py`) |

Browser audio processing (echo cancellation, noise suppression, AGC) is disabled because it distorts formants.

## Calibration

### Sentence-level targets (default)

Players read sentences, and vowels in connected speech are more central than in careful isolated
words: against the isolated-word targets below, native readers averaged only ~44 per word. So the
targets' **averages** come from natives reading connected text, measured by the app's own pipeline
(alignment → formants → length / glide / F3, exactly as a player's attempt):

- [LibriSpeech](https://www.openslr.org/12) dev-clean + test-clean (CC BY 4.0): 80 audiobook readers.
  Accent isn't labelled, so speakers who don't r-colour /ɝ/ (F3 of /ɝ/ ÷ F3 of their other vowels
  above 0.85) are dropped: 4 clear outliers at 0.87–1.04, the rest 0.55–0.81.
- [CMU ARCTIC](http://festvox.org/cmu_arctic/) bdl, rms, slt, clb (free, attribution): four known US
  speakers, 1,132 sentences each. They score 0.61–0.67, inside the kept range, which supports the screen.
- [CMU Pronouncing Dictionary](https://github.com/cmusphinx/cmudict) (BSD) picks the target words:
  stressed one-syllable content words whose vowel letters are unambiguous, in contexts like the
  practice sentences' (no vowel before /r/ except /ɝ/, no /æ/ before nasals, no /u/ after t/d/s/n/l...).

```powershell
# data\corpora: LibriSpeech\{dev,test}-clean + SPEAKERS.TXT, arctic\cmu_us_*_arctic, cmudict.dict
.venv\Scripts\python -m scripts.calibrate_sentences measure   # 9,850 utterances -> 19,147 stressed + 4,139 /aɪ aʊ ɔɪ/ + 31,293 unstressed vowels, ~15 min
.venv\Scripts\python -m scripts.calibrate_sentences stats     # -> app\sentence_targets.json + report
.venv\Scripts\python -m scripts.calibrate_sentences mark-reduced  # after editing sentences: unstressed vowels
.venv\Scripts\python -m scripts.calibrate_sentences mark-codas    # ... and voiced / voiceless endings
```

The **spread** (ellipse size) is a choice: in connected speech neighbouring vowels overlap, so targets
wide enough for every native word also let many vowel substitutions through. Measured on held-out
readers (LibriSpeech test-clean; targets fitted without them), mean position score per word:

| Targets | Natives | green | Substitutions (/ɪ/ for /i/, /ɛ/ for /æ/ …) | green |
|---|---|---|---|---|
| Isolated words (Hillenbrand) | 44 | 32 % | 21 | 13 % |
| Lenient: sentence averages, full native spread | 86 | 85 % | 57 | 42 % |
| **Balanced (default): sentence averages, 1.5 × Hillenbrand spread** | **73** | **67 %** | **36** | **23 %** |
| Strict: sentence averages, spread between speakers (at least Hillenbrand's) | 65 | 57 % | 27 | 17 % |

All three are stored per vowel (`spread` in `app/sentence_targets.json`), ordered per axis (Lenient is
never narrower than Balanced, Strict never wider), and the Strictness switch picks one; `SPREAD` in
`scripts/calibrate_sentences.py` sets Balanced. Glides and the /ɝ/ F3 also come from the
sentences (the /eɪ/ glide is ~2× the isolated-word one); length ratios too, with Hillenbrand's
hand-marked spread (the length check adds its own measurement allowance). There is no free child
corpus, so children are the Hillenbrand children × the adults' isolated-word → sentence ratios.
Largest shifts (men): /æ/ F1 616 → 710, F2 1854 → 1569; /oʊ/ F2 887 → 1029; /i/ F2 2311 → 2228.
`$env:VOWEL_COACH_TARGETS="h95"` switches back to the isolated-word targets (which have no /aɪ aʊ ɔɪ/:
the app then leaves them out).

**/aɪ aʊ ɔɪ/** have no Hillenbrand data, so they get stand-ins (`pseudo_h95`): Balanced/Strict spreads =
the corpus speakers' spread × the median Hillenbrand ÷ speakers' ratio of the other vowels (per group and
axis), length SD = the others' median, children = the adults × the average Hillenbrand child/adult
formant ratio (glide not scored, as for /eɪ oʊ/). Adding them changed nothing for the other 12 vowels: the
speaker screen, the speaking rate, the speaker's average vowel and the unstressed-vowel reference are
taken over the original vowels only (checked: identical targets, contrast and reduction norms). The
Voicing meter does use their words (as in the app): natives 1.36× (was 1.38×), thresholds 0.49 / 0.11.

### Measurement and isolated-word targets (Hillenbrand)

The measurement itself is calibrated on the original recordings of Hillenbrand, Getty, Clark & Wheeler (1995):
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

The rows above describe the isolated-word targets (the "native speakers" are Hillenbrand's, reading
h_d words); for sentences see the table in the previous section. The length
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

The minimal-pair lists' readings come from their own Kokoro search (30 takes per list and voice, no forced
stress — every word of a list is stressed anyway), exported with `--only` so the sentences' readings stay:

```powershell
.venv-tts\Scripts\python -m scripts.make_audio search --only i-ih ih-eh eh-ae ae-aa aa-ah uw-uh --takes 30 --out data/tts_search_pairs
.venv\Scripts\python -m scripts.score_takes --dir data/tts_search_pairs
.venv-tts\Scripts\python -m scripts.make_audio export --from-search data/tts_search_pairs --only i-ih ih-eh eh-ae ae-aa aa-ah uw-uh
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
| + 120 Chatterbox takes for the 54 readings below 80 | 86 | 85 |
| **Shipped, scored against the sentence-level targets** | **91** | **92** |

All rows but the last were scored (and selected) against the isolated-word targets. Per vowel against
the sentence targets (man / woman): /ʌ/ 97/99, /ɝ/ 98/91, /ɛ/ 95/95, /i/ 94/88, /oʊ/ 93/93, /ɪ/ 92/89,
/u/ 91/92, /ɑ/ 89/92, /ɔ/ 89/99, /æ/ 85/90, /eɪ/ 85/92, /ʊ/ 83/86; 11 readings below 80 (were 29).
The 18 /aɪ aʊ ɔɪ/ sentences (added later, `--only ay aw oy` on search, `chatterbox_takes` and `export`,
which then keeps every other reading): best of 40 Kokoro + 20 Chatterbox takes, against the sentence
targets: man 93.7, woman 95.9 (/aʊ/ 97–100, /aɪ/ 80–97, /ɔɪ/ 77–100); 29 of 36 from Chatterbox.
Gains flatten with more takes (+2 per doubling).
The extra takes for weak readings (`chatterbox_takes --takes 120 --below 80 --refs "{kokoro}" "cbbest_{group}"`,
~1.5 h on an RTX 5070 Ti) lifted 25 of 54 above 80; `cbbest_<group>` (a reference stitched from the
best Chatterbox takes so far) won 19 of the 45 that improved. The 29 that stayed below 80 (mostly
/æ ɪ ʊ/) were mostly an artefact of the isolated-word targets: against the sentence targets only 11 are.

The selection optimizes for this scorer, so a reading's score says it is a good *example*, not that the
scorer is right.

## Known limitations / next steps

- **Diphthong spreads** are stand-ins (no Hillenbrand data), /ɔɪ/ rests on 30 men / 31 women and few
  words, and the corpus glides are small next to textbook ones (F1 barely falls: connected speech, and
  the 20 %→80 % window): a very full, careful glide still scores well (more glide is never penalized).
- **Sentence targets: data.** 33 men and 38 women, mostly audiobook readers whose accent is only
  screened for rhoticity (Canadian or other rhotic accents can be in); word contexts differ from the
  practice sentences'. TIMIT (630 American speakers, hand-labelled; LDC licence) would be better.
  Children have no sentence data of their own. The spread is a strictness choice (see Calibration).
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
- **Length context**: the length check still guesses a following voiceless consonant from spelling and corrects
  by a fixed 0.80 (the Voicing check uses the dictionary; natives measure 1/1.36 = 0.74 against voiced
  obstruents, ~0.77 against everything else), and counts syllables from spelling.
- **Cot–caught**: many GA speakers merge ɑ/ɔ; consider making ɔ optional.
- The spreads (and the children's targets) still come from Hillenbrand's speakers, mostly from Michigan.
- Validated on held-out native readers, but not yet against listeners' judgements of learners' speech.
