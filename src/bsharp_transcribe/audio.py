# SPDX-License-Identifier: Apache-2.0
"""Load a recording as float32 at the model's sample rate.

Transkun's own reader divides every file by 2^15, so a 24-bit or float WAV comes in at the
wrong level. Here each decoder returns float32 at full scale whatever the bit depth, and
soxr resamples to the rate the model wants.

Decoders are tried in order: soundfile (WAV, AIFF, FLAC, OGG, MP3), then PyAV (m4a/AAC and
whatever else its bundled ffmpeg libraries read), then an `ffmpeg` on PATH if there is one.
"""

import shutil
import subprocess
import tempfile
from collections.abc import Callable
from pathlib import Path

import av
import numpy as np
import soundfile as sf
import soxr

from bsharp_transcribe.errors import ErrorCode, TranscribeError

# A decoder returns (samples [frames, channels] float32, sample rate).
Decoded = tuple[np.ndarray, int]


def load_audio(path: str | Path, target_rate: int) -> tuple[np.ndarray, float]:
    """Decode `path` and resample it to `target_rate`.

    Returns the samples as a float32 array of shape [frames, channels], mono or stereo as
    read, and the recording's duration in seconds. Raises TranscribeError with
    `unreadable_audio` if no decoder can read the file.
    """
    path = Path(path)
    if not path.is_file():
        raise TranscribeError(ErrorCode.UNREADABLE_AUDIO, f"{path}: no such file")

    samples, rate = _decode(path)
    if samples.shape[0] == 0:
        raise TranscribeError(ErrorCode.UNREADABLE_AUDIO, f"{path}: no audio samples")

    duration = samples.shape[0] / rate
    if rate != target_rate:
        samples = soxr.resample(np.ascontiguousarray(samples), rate, target_rate)
    return samples.astype(np.float32, copy=False), duration


def _decode(path: Path) -> Decoded:
    tried: list[str] = []
    decoders: list[tuple[str, Callable[[Path], Decoded]]] = [
        ("soundfile", _read_soundfile),
        ("PyAV", _read_pyav),
    ]
    for name, decoder in decoders:
        try:
            return decoder(path)
        except Exception as exc:
            tried.append(f"{name} ({_reason(exc)})")

    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg is None:
        tried.append("ffmpeg (not on PATH)")
    else:
        try:
            return _read_ffmpeg(path, ffmpeg)
        except Exception as exc:
            tried.append(f"ffmpeg ({_reason(exc)})")

    raise TranscribeError(
        ErrorCode.UNREADABLE_AUDIO, f"{path}: no decoder could read it; tried {', '.join(tried)}"
    )


def _reason(exc: Exception) -> str:
    return str(exc).strip() or type(exc).__name__


def _read_soundfile(path: Path) -> Decoded:
    samples, rate = sf.read(str(path), dtype="float32", always_2d=True)
    return samples, rate


def _read_pyav(path: Path) -> Decoded:
    with av.open(str(path)) as container:
        if not container.streams.audio:
            raise ValueError("no audio stream")
        stream = container.streams.audio[0]
        # Planar float32 at the stream's own rate and layout: no resampling here, only format.
        resampler = av.AudioResampler(format="fltp")
        chunks: list[np.ndarray] = []
        rate = stream.rate
        for frame in container.decode(stream):
            rate = frame.sample_rate
            for out in resampler.resample(frame):
                chunks.append(out.to_ndarray())
        for out in resampler.resample(None):
            chunks.append(out.to_ndarray())
    if not chunks:
        raise ValueError("no audio frames")
    # Each chunk is [channels, samples]; join along time and transpose to [frames, channels].
    samples = np.concatenate(chunks, axis=1).T
    return np.ascontiguousarray(samples, dtype=np.float32), rate


def _read_ffmpeg(path: Path, ffmpeg: str) -> Decoded:
    with tempfile.TemporaryDirectory(prefix="bsharp-transcribe-") as tmp:
        wav = Path(tmp) / "decoded.wav"
        command = [ffmpeg, "-nostdin", "-v", "error", "-i", str(path)]
        command += ["-vn", "-c:a", "pcm_f32le", "-f", "wav", str(wav)]
        result = subprocess.run(command, capture_output=True, text=True, check=False)
        if result.returncode != 0:
            # The first line names the fault; the rest (search paths, stream dumps) is noise.
            first_line = next(iter(result.stderr.strip().splitlines()), "")
            raise RuntimeError(first_line or f"exited with {result.returncode}")
        return _read_soundfile(wav)
