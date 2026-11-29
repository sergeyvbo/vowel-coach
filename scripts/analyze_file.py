"""Run the analysis pipeline on a WAV file without the web UI.

    python -m scripts.analyze_file path/to/take.wav ae-1 [man|woman|child]
"""

import json
import sys

from app import aligner, audio, formants, scoring
from app.sentences import get_sentence
from app.vowels import MAX_FORMANT_HZ, get_target


def main(path: str, sentence_id: str, voice: str = "man") -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    sent = get_sentence(sentence_id)
    target = get_target(sent.vowel, voice)
    with open(path, "rb") as f:
        sound = audio.load_wav(f.read())
    print(f"Sentence: {sent.text}")
    print(f"Target /{target.ipa}/ ({voice}): F1 {target.f1}  F2 {target.f2}\n")
    for seg in aligner.align_vowels(audio.to_16k(sound), sent):
        fm = formants.measure(sound, seg.start, seg.end, MAX_FORMANT_HZ[voice])
        if fm is None:
            print(f"{seg.word:12s} {seg.start:5.2f}-{seg.end:5.2f}s  unmeasurable")
            continue
        z = scoring.z_distance(*fm, target)
        print(json.dumps({"word": seg.word, "t": [round(seg.start, 2), round(seg.end, 2)],
                          "f1": round(fm[0]), "f2": round(fm[1]), "z": round(z, 2),
                          "color": scoring.color(z), "score": scoring.score(z),
                          "conf": round(seg.confidence, 2)}, ensure_ascii=False))


if __name__ == "__main__":
    main(*sys.argv[1:])
