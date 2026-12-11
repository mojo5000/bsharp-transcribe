# SPDX-License-Identifier: Apache-2.0
"""Regenerate the audio fixtures: `uv run python tests/fixtures/make_fixtures.py`.

Each fixture is the same short tone, so a test can compare levels across formats.
"""

from pathlib import Path

import av
import numpy as np
import soundfile as sf

HERE = Path(__file__).resolve().parent
RATE = 16_000
SECONDS = 0.25
FREQ = 440.0
PEAK = 0.5


def tone() -> np.ndarray:
    t = np.arange(int(RATE * SECONDS)) / RATE
    return (PEAK * np.sin(2 * np.pi * FREQ * t)).astype(np.float32)


def write_m4a(path: Path, samples: np.ndarray) -> None:
    with av.open(str(path), "w", format="mp4") as container:
        stream = container.add_stream("aac", rate=RATE, layout="mono")
        frame = av.AudioFrame.from_ndarray(samples[np.newaxis, :], format="fltp", layout="mono")
        frame.rate = RATE
        for packet in stream.encode(frame):
            container.mux(packet)
        for packet in stream.encode(None):
            container.mux(packet)


def main() -> None:
    samples = tone()
    sf.write(HERE / "tone_pcm24.wav", samples, RATE, subtype="PCM_24")
    sf.write(HERE / "tone_float32.wav", samples, RATE, subtype="FLOAT")
    write_m4a(HERE / "tone_aac.m4a", samples)


if __name__ == "__main__":
    main()
