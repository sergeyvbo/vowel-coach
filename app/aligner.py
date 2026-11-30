"""Forced alignment of a known sentence with a wav2vec2 character CTC model.

We know the text the user was asked to read, so instead of recognising speech we
force-align the characters (CTC Viterbi) and read off when each vowel letter starts.
The vowel interval is estimated as [end of the preceding consonant (or onset of the first
vowel letter for word-initial vowels), onset of the next
character]. This is a prototype heuristic -- for phone-accurate boundaries swap in the
Montreal Forced Aligner later (same interface: return vowel intervals per target word).
"""

import threading
from dataclasses import dataclass, field

import numpy as np

from .sentences import Sentence

MODEL_NAME = "facebook/wav2vec2-base-960h"
SAMPLE_RATE = 16000
FRAME_SEC = 320 / SAMPLE_RATE  # wav2vec2 conv stride = 20 ms
MAX_VOWEL_SEC = 0.30
PAUSE_FRAMES = 8  # a blank run longer than this (160 ms) inside the sentence is a pause, not speech
START_AFTER_PREV = True

_lock = threading.Lock()
_model = None
_processor = None


def _load():
    global _model, _processor
    with _lock:
        if _model is None:
            import torch  # noqa: F401  (imported lazily: heavy)
            from transformers import Wav2Vec2ForCTC, Wav2Vec2Processor
            _processor = Wav2Vec2Processor.from_pretrained(MODEL_NAME)
            _model = Wav2Vec2ForCTC.from_pretrained(MODEL_NAME).eval()
    return _model, _processor


def warm_up() -> None:
    _load()


@dataclass
class VowelSegment:
    word_index: int
    word: str
    start: float
    end: float
    confidence: float  # mean log-prob of the word's characters along the path


def _emissions(samples_16k: np.ndarray) -> np.ndarray:
    import torch
    model, processor = _load()
    inputs = processor(samples_16k, sampling_rate=SAMPLE_RATE, return_tensors="pt")
    with torch.inference_mode():
        logits = model(inputs.input_values).logits[0]
    return torch.log_softmax(logits, dim=-1).numpy()


def _ctc_viterbi(log_probs: np.ndarray, tokens: list[int], blank: int) -> np.ndarray:
    """Return, for every frame, the index of the token it is aligned to (-1 = blank)."""
    T = log_probs.shape[0]
    ext = np.full(2 * len(tokens) + 1, blank, dtype=np.int64)
    ext[1::2] = tokens
    S = len(ext)
    if T < len(tokens):
        raise ValueError("Recording too short for the sentence")

    # skip transition s-2 -> s allowed only into a non-blank that differs from ext[s-2]
    can_skip = np.zeros(S, dtype=bool)
    can_skip[2:] = (ext[2:] != blank) & (ext[2:] != ext[:-2])

    neg = -np.inf
    dp = np.full(S, neg)
    dp[0] = log_probs[0, ext[0]]
    dp[1] = log_probs[0, ext[1]]
    back = np.zeros((T, S), dtype=np.int8)  # 0 stay, 1 from s-1, 2 from s-2

    for t in range(1, T):
        stay = dp
        adv1 = np.concatenate(([neg], dp[:-1]))
        adv2 = np.where(can_skip, np.concatenate(([neg, neg], dp[:-2])), neg)
        cand = np.stack([stay, adv1, adv2])
        choice = np.argmax(cand, axis=0)
        dp = cand[choice, np.arange(S)] + log_probs[t, ext]
        back[t] = choice

    s = S - 1 if dp[S - 1] >= dp[S - 2] else S - 2
    states = np.empty(T, dtype=np.int64)
    for t in range(T - 1, -1, -1):
        states[t] = s
        s -= int(back[t, s])  # int(): an int8 result would overflow past 127 states (~63 characters)
    return np.where(states % 2 == 1, (states - 1) // 2, -1)


@dataclass
class Alignment:
    segments: list[VowelSegment]
    speech_sec: float  # first to last aligned character, minus pauses: used for speaking-rate normalization
    reduced: list[VowelSegment] = field(default_factory=list)  # the `extra` spans (unstressed vowels)


def align_vowels(samples_16k: np.ndarray, sentence: Sentence) -> list[VowelSegment]:
    return align(samples_16k, sentence).segments


def _speech_sec(frame_tok: np.ndarray) -> float:
    voiced = np.flatnonzero(frame_tok >= 0)
    if not len(voiced):
        return 0.0
    gaps = np.diff(voiced) - 1  # blank frames between consecutive aligned frames
    pause = int(gaps[gaps > PAUSE_FRAMES].sum())
    return (voiced[-1] - voiced[0] + 1 - pause) * FRAME_SEC


def align(samples_16k: np.ndarray, sentence: Sentence,
          extra: list[tuple[int, tuple[int, int]]] | None = None) -> Alignment:
    """Vowel intervals of the sentence's target words, and of `extra` (word index, letter span)
    vowels -- the unstressed ones (app/reduction.py) -- returned separately as .reduced."""
    _, processor = _load()
    vocab = processor.tokenizer.get_vocab()
    blank = processor.tokenizer.pad_token_id
    sep = vocab["|"]

    tokens: list[int] = []
    # per target word: (word index, token indices of vowel letters, token indices of whole word)
    targets: list[tuple[int, list[int], list[int], bool]] = []  # (..., is an extra span)
    firsts = []
    for wi, word in enumerate(sentence.words):
        if wi > 0:
            tokens.append(sep)
        first = len(tokens)
        firsts.append(first)
        tokens.extend(vocab[c] for c in word.letters)
        if word.vowel_span:
            a, b = word.vowel_span
            targets.append((wi, list(range(first + a, first + b)),
                            list(range(first, first + len(word.letters))), False))
    for wi, (a, b) in extra or []:
        first = firsts[wi]
        targets.append((wi, list(range(first + a, first + b)),
                        list(range(first, first + len(sentence.words[wi].letters))), True))

    log_probs = _emissions(samples_16k)
    frame_tok = _ctc_viterbi(log_probs, tokens, blank)

    # first and last frame of every token
    onset = np.full(len(tokens), -1)
    last = np.full(len(tokens), -1)
    for f, k in enumerate(frame_tok):
        if k >= 0:
            if onset[k] < 0:
                onset[k] = f
            last[k] = f

    n_frames = len(frame_tok)
    segments, reduced = [], []
    for wi, vowel_toks, word_toks, is_extra in targets:
        start_f = onset[vowel_toks[0]]
        # CTC tends to fire a vowel letter partway into the vowel. If a consonant of the same
        # word precedes it, start right after that consonant's last frame instead (calibrated on
        # the Hillenbrand recordings: window centre was ~65 ms late without this).
        prev = vowel_toks[0] - 1
        if prev in word_toks and START_AFTER_PREV:
            start_f = min(start_f, last[prev] + 1)
        nxt = vowel_toks[-1] + 1
        end_f = onset[nxt] if nxt < len(tokens) else n_frames
        start = start_f * FRAME_SEC
        end = min(max(end_f, start_f + 1) * FRAME_SEC, start + MAX_VOWEL_SEC)
        frames = [f for f in range(n_frames) if frame_tok[f] in word_toks]
        conf = float(np.mean([log_probs[f, tokens[frame_tok[f]]] for f in frames])) if frames else -99.0
        (reduced if is_extra else segments).append(
            VowelSegment(wi, sentence.words[wi].display.strip(".,!?;:\"()"), start, end, conf))
    return Alignment(segments, _speech_sec(frame_tok), reduced)
