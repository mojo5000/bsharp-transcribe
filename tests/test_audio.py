# SPDX-License-Identifier: Apache-2.0
import subprocess
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

from bsharp_transcribe import audio
from bsharp_transcribe.audio import load_audio
from bsharp_transcribe.errors import ErrorCode, TranscribeError

FIXTURES = Path(__file__).resolve().parent / "fixtures"
PCM24 = FIXTURES / "tone_pcm24.wav"
FLOAT32 = FIXTURES / "tone_float32.wav"
M4A = FIXTURES / "tone_aac.m4a"
# The fixtures are a 0.25 s, 440 Hz tone at peak 0.5, mono, 16 kHz (see make_fixtures.py).
RATE = 16_000
SECONDS = 0.25
PEAK = 0.5


@pytest.fixture
def no_ffmpeg(monkeypatch):
    monkeypatch.setattr(audio.shutil, "which", lambda name: None)


def peak(samples: np.ndarray) -> float:
    return float(np.max(np.abs(samples)))


def test_24_bit_and_float32_wav_load_at_the_same_level():
    pcm24, _ = load_audio(PCM24, RATE)
    float32, _ = load_audio(FLOAT32, RATE)

    assert abs(peak(pcm24) - peak(float32)) < 1e-3
    # Full scale, not Transkun's 2^15 scaling (which would put a 24-bit file at ~256x).
    assert peak(pcm24) == pytest.approx(PEAK, abs=1e-3)


def test_returns_float32_frames_by_channels_and_the_duration():
    samples, duration = load_audio(PCM24, RATE)

    assert samples.dtype == np.float32
    assert samples.shape == (int(RATE * SECONDS), 1)
    assert duration == pytest.approx(SECONDS)


def test_resamples_to_the_target_rate_and_keeps_the_duration():
    samples, duration = load_audio(FLOAT32, 44_100)

    assert samples.dtype == np.float32
    assert samples.shape[1] == 1
    assert samples.shape[0] == pytest.approx(44_100 * SECONDS, abs=2)
    assert duration == pytest.approx(SECONDS)
    assert peak(samples) == pytest.approx(PEAK, abs=1e-2)


def test_stereo_passes_through_as_two_channels(tmp_path):
    left = np.linspace(-0.5, 0.5, 800, dtype=np.float32)
    path = tmp_path / "stereo.wav"
    sf.write(path, np.stack([left, -left], axis=1), RATE, subtype="FLOAT")

    samples, _ = load_audio(path, RATE)

    assert samples.shape == (800, 2)
    np.testing.assert_allclose(samples[:, 1], -samples[:, 0])


def test_m4a_loads_through_pyav(monkeypatch):
    used = []
    real_pyav = audio._read_pyav
    monkeypatch.setattr(audio, "_read_pyav", lambda path: used.append(path) or real_pyav(path))

    samples, duration = load_audio(M4A, RATE)

    assert used == [M4A]
    assert samples.dtype == np.float32
    assert samples.shape[1] == 1
    # AAC adds encoder priming and padding, so allow a frame or two either way.
    assert duration == pytest.approx(SECONDS, abs=0.15)
    assert peak(samples) == pytest.approx(PEAK, abs=0.1)


# The extensions a folder expands to beyond WAV/AIFF/FLAC/OGG/MP3/m4a, each with a typical
# container and codec, encoded at test time so no binary fixture is committed.
ENCODINGS = {
    ".aifc": ("aiff", "pcm_s16be", RATE),
    ".oga": ("ogg", "libopus", 48_000),
    ".opus": ("ogg", "libopus", 48_000),
    ".wma": ("asf", "wmav2", RATE),
    ".wv": ("wv", "wavpack", RATE),
    ".mka": ("matroska", "aac", RATE),
    ".m4v": ("mp4", "aac", RATE),
    ".mkv": ("matroska", "aac", RATE),
    ".webm": ("webm", "libopus", 48_000),
    ".avi": ("avi", "ac3", 48_000),
    ".3gp": ("3gp", "aac", RATE),
}


def encode(path: Path, container_format: str, codec: str, rate: int) -> None:
    import av

    t = np.arange(int(rate * SECONDS)) / rate
    samples = (PEAK * np.sin(2 * np.pi * 440 * t)).astype(np.float32)
    with av.open(str(path), "w", format=container_format) as container:
        stream = container.add_stream(codec, rate=rate, layout="mono")
        stream.bit_rate = 64_000
        frame = av.AudioFrame.from_ndarray(samples[np.newaxis, :], format="fltp", layout="mono")
        frame.rate = rate
        for packet in stream.encode(frame):
            container.mux(packet)
        for packet in stream.encode(None):
            container.mux(packet)


@pytest.mark.parametrize("extension", sorted(ENCODINGS))
def test_each_added_extension_decodes_without_a_system_ffmpeg(extension, tmp_path, no_ffmpeg):
    path = tmp_path / f"tone{extension}"
    try:
        encode(path, *ENCODINGS[extension])
    except Exception as exc:  # an encoder this PyAV build lacks says nothing about decoding
        pytest.skip(f"PyAV can't encode {extension} here: {exc}")

    samples, duration = load_audio(path, RATE)

    assert samples.shape[0] > 0
    # Lossy codecs add priming and padding, so allow a few frames either way.
    assert duration == pytest.approx(SECONDS, abs=0.15)
    assert peak(samples) == pytest.approx(PEAK, abs=0.15)


def test_a_file_no_decoder_reads_raises_unreadable_audio_naming_the_decoders(tmp_path, no_ffmpeg):
    path = tmp_path / "noise.wav"
    path.write_bytes(b"this is not audio" * 64)

    with pytest.raises(TranscribeError) as caught:
        load_audio(path, RATE)

    assert caught.value.code is ErrorCode.UNREADABLE_AUDIO
    message = caught.value.message
    assert str(path) in message
    for decoder in ("soundfile", "PyAV", "ffmpeg (not on PATH)"):
        assert decoder in message


def test_a_missing_file_raises_unreadable_audio(tmp_path):
    with pytest.raises(TranscribeError) as caught:
        load_audio(tmp_path / "missing.wav", RATE)

    assert caught.value.code is ErrorCode.UNREADABLE_AUDIO
    assert "no such file" in caught.value.message


def unreadable(tmp_path: Path) -> Path:
    path = tmp_path / "take.weird"
    path.write_bytes(b"\x00\x01\x02" * 100)
    return path


def test_falls_back_to_ffmpeg_on_path_when_pyav_fails(tmp_path, monkeypatch):
    monkeypatch.setattr(audio.shutil, "which", lambda name: "/opt/bin/ffmpeg")
    calls = []

    def fake_run(command, **kwargs):
        calls.append(command)
        # ffmpeg's output path is the last argument; write what it would have decoded.
        sf.write(command[-1], np.full((400, 2), 0.25, dtype=np.float32), 8_000, subtype="FLOAT")
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(audio.subprocess, "run", fake_run)

    samples, duration = load_audio(unreadable(tmp_path), 8_000)

    assert calls and calls[0][0] == "/opt/bin/ffmpeg"
    assert "pcm_f32le" in calls[0]
    assert samples.shape == (400, 2)
    assert duration == pytest.approx(0.05)
    assert peak(samples) == pytest.approx(0.25)


def test_a_failing_ffmpeg_is_named_in_the_error(tmp_path, monkeypatch):
    monkeypatch.setattr(audio.shutil, "which", lambda name: "/opt/bin/ffmpeg")
    monkeypatch.setattr(
        audio.subprocess,
        "run",
        lambda command, **kwargs: subprocess.CompletedProcess(
            command, 1, "", "Invalid data\n  more detail\n"
        ),
    )

    with pytest.raises(TranscribeError) as caught:
        load_audio(unreadable(tmp_path), RATE)

    assert caught.value.code is ErrorCode.UNREADABLE_AUDIO
    assert "ffmpeg (Invalid data)" in caught.value.message
    assert "more detail" not in caught.value.message
    assert "soundfile" in caught.value.message
    assert "PyAV" in caught.value.message
