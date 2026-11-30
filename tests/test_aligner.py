import unittest

import numpy as np

from app.aligner import _ctc_viterbi


def emissions(path: list[int], n_vocab: int, sharp: float = 8.0) -> np.ndarray:
    """Log-probs that clearly favour token `path[t]` at frame t."""
    logits = np.zeros((len(path), n_vocab))
    logits[np.arange(len(path)), path] = sharp
    return logits - np.log(np.exp(logits).sum(axis=1, keepdims=True))


class Viterbi(unittest.TestCase):
    BLANK = 0

    def test_follows_a_clear_path(self):
        tokens = [3, 4, 3]
        path = [0, 3, 3, 0, 4, 0, 0, 3, 0]  # blank, a a, blank, b, blank blank, a, blank
        got = _ctc_viterbi(emissions(path, 6), tokens, self.BLANK)
        self.assertEqual(got.tolist(), [-1, 0, 0, -1, 1, -1, -1, 2, -1])

    def test_repeated_token_needs_a_blank(self):
        tokens = [3, 3]
        path = [3, 3, 0, 3]
        got = _ctc_viterbi(emissions(path, 5), tokens, self.BLANK)
        self.assertEqual(got.tolist(), [0, 0, -1, 1])

    def test_long_sentence(self):
        # > 127 CTC states: used to overflow an int8 in the backtrace (sentences over ~63 characters)
        rng = np.random.default_rng(0)
        tokens = [int(x) for x in rng.integers(1, 29, 150)]
        path = []
        for i, tok in enumerate(tokens):
            if i and tok == tokens[i - 1]:  # a blank between equal neighbours, as CTC requires
                path.append(0)
            path += [tok, tok]
        got = _ctc_viterbi(emissions(path, 30), tokens, self.BLANK)
        aligned = [int(k) for k in got if k >= 0]
        self.assertEqual(sorted(set(aligned)), list(range(len(tokens))))
        self.assertEqual(aligned, sorted(aligned))

    def test_too_short(self):
        with self.assertRaises(ValueError):
            _ctc_viterbi(emissions([1], 3), [1, 2], self.BLANK)


if __name__ == "__main__":
    unittest.main()
