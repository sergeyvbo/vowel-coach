"""Automated tests: `.venv\\Scripts\\python -m unittest` (or pytest, if installed).

Set VOWEL_COACH_FAST=1 to skip the slow tests that load wav2vec2 (test_readings).
Player data is redirected to a temporary folder, so the tests never touch data/.
"""

import os
import tempfile

# before anything imports app.players (it reads this at import time)
_TMP = tempfile.mkdtemp(prefix="vowel-coach-tests-")
os.environ["VOWEL_COACH_DATA"] = os.path.join(_TMP, "players.json")
os.environ.setdefault("HF_HUB_OFFLINE", "1")  # use the cached wav2vec2, never download in tests
