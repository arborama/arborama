# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""Scoring code of the calibration study registered in docs/calibration/PREREGISTRATION.md.

It lives beside the arborama package, not inside it: Arborama never sees the truth, and a change here does not change
the source hash that the study's outputs carry. Section numbers in the docstrings are the pre-registration's.

  bands       section 6: scales, type-6 bands, the trunk-position disc, the truth-error draws, inflation by k
  scores      section 6: PIT, fair CRPS and energy score, point error, bias against spread, bootstrap intervals
  coverage    sections 6 and 8b, 8e: Wilson interval with an effective sample size, verdicts, Newcombe's interval
  recalibrate section 8c, 8d: fitting k, held-out folds, test (c), relabelling
  hypotheses  section 2: H1 to H6
  matching    section 7: one-to-one matching of truth stems and crowns
  operators   section 3: the envelope operator on model and truth, crown base after stem removal, and other truths
  thinning    sections 7.1 and 7.2: thinning by pulse
  runrecord   section 9 rule 3: refuses any output not made by the tagged code at the study's settings
  table       reads the outputs and the truth, and writes one cell's table
  power       section 8: operating characteristics
"""
import zlib

import numpy as np

SEED = 20261220
STREAMS = {"truth_error": 1, "pit": 2, "model_samples": 3, "truth_samples": 4, "bootstrap": 5, "thinning": 6}


def rng(stream: str, *key):
    """The study's generator for one use: the study seed, the use, and what it is for (names by their CRC-32)."""
    return np.random.default_rng([SEED, STREAMS[stream], *(zlib.crc32(k.encode()) if isinstance(k, str) else int(k)
                                                           for k in key)])
