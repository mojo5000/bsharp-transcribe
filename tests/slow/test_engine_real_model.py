# SPDX-License-Identifier: Apache-2.0
"""Opt-in: loads the real Transkun checkpoint. Run with BST_REAL_MODEL=1; never in check.sh."""

import os

import numpy as np
import pytest

from bsharp_transcribe.engine import TranskunEngine

pytestmark = pytest.mark.skipif(
    os.environ.get("BST_REAL_MODEL") != "1", reason="set BST_REAL_MODEL=1 to load the real model"
)


def test_the_real_model_transcribes_audio(tmp_path):
    engine = TranskunEngine()
    assert engine.load("cpu") == "cpu"
    rng = np.random.default_rng(0)
    audio = 0.01 * rng.standard_normal((engine.sample_rate * 3, 2)).astype(np.float32)
    result = engine.transcribe(audio)
    assert result.note_count >= 0
    assert result.pedal_count >= 0
    out = tmp_path / "noise.transkun.mid"
    result.write(out)
    assert out.stat().st_size > 0
