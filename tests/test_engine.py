# SPDX-License-Identifier: Apache-2.0
import contextlib
import subprocess
import sys
import types
from types import SimpleNamespace

import numpy as np
import pretty_midi
import pytest

from bsharp_transcribe.engine import (
    Engine,
    MidiResult,
    PrettyMidiResult,
    TranskunEngine,
    resolve_device,
)
from bsharp_transcribe.errors import ErrorCode, TranscribeError


def fake_torch(cuda: bool = False, mps: bool | None = False) -> SimpleNamespace:
    """Just enough of torch for the engine; `mps=None` means a build without torch.backends.mps."""
    backends = (
        SimpleNamespace()
        if mps is None
        else SimpleNamespace(mps=SimpleNamespace(is_available=lambda: mps))
    )
    torch = SimpleNamespace(
        cuda=SimpleNamespace(is_available=lambda: cuda),
        backends=backends,
        inference_mode=contextlib.nullcontext,
        loads=[],
    )

    def load(path, map_location=None, weights_only=False):
        torch.loads.append((path, map_location, weights_only))
        return torch.checkpoint

    torch.load = load
    torch.checkpoint = {"best_state_dict": {"w": "best"}, "state_dict": {"w": "last"}}
    torch.from_numpy = lambda array: FakeTensor(array)
    return torch


class FakeTensor:
    def __init__(self, array: np.ndarray, device: str = "cpu") -> None:
        self.array = array
        self.device = device

    def to(self, device: str) -> "FakeTensor":
        return FakeTensor(self.array, device)


class FakeTransKun:
    instances: list["FakeTransKun"] = []

    def __init__(self, conf) -> None:
        self.conf = conf
        self.fs = 44100
        self.device = None
        self.state = None
        self.evaluated = False
        self.calls: list[tuple[FakeTensor, dict]] = []
        FakeTransKun.instances.append(self)

    def to(self, device: str) -> "FakeTransKun":
        self.device = device
        return self

    def load_state_dict(self, state, strict=True) -> None:
        self.state = state

    def eval(self) -> None:
        self.evaluated = True

    def transcribe(self, x, **kwargs):
        self.calls.append((x, kwargs))
        return ["notes"]


def write_midi(notes) -> pretty_midi.PrettyMIDI:
    """Stands in for transkun.Data.writeMidi: two notes, a sustain press and a soft press."""
    midi = pretty_midi.PrettyMIDI(resolution=960)
    piano = pretty_midi.Instrument(program=0)
    piano.notes += [
        pretty_midi.Note(velocity=80, pitch=60, start=0.0, end=0.5),
        pretty_midi.Note(velocity=64, pitch=64, start=0.5, end=1.25),
    ]
    piano.control_changes += [
        pretty_midi.ControlChange(64, 100, 0.1),
        pretty_midi.ControlChange(64, 0, 1.0),
        pretty_midi.ControlChange(67, 90, 0.2),
        pretty_midi.ControlChange(67, 0, 0.8),
    ]
    midi.instruments.append(piano)
    return midi


@pytest.fixture
def fakes(tmp_path, monkeypatch):
    """Fake torch, moduleconf and transkun in sys.modules, with a checkpoint on disk."""
    package = tmp_path / "transkun"
    (package / "pretrained").mkdir(parents=True)
    (package / "pretrained" / "2.0.pt").write_bytes(b"weights")
    (package / "pretrained" / "2.0.conf").write_text("{}")

    transkun = types.ModuleType("transkun")
    transkun.__file__ = str(package / "__init__.py")
    transkun.__path__ = [str(package)]
    data = types.ModuleType("transkun.Data")
    data.writeMidi = write_midi
    transkun.Data = data

    moduleconf = types.ModuleType("moduleconf")
    moduleconf.parsed = []

    def parse_from_file(path):
        moduleconf.parsed.append(path)
        model = SimpleNamespace(module=SimpleNamespace(TransKun=FakeTransKun), config="conf")
        return {"Model": model}

    moduleconf.parseFromFile = parse_from_file

    torch = fake_torch()
    monkeypatch.setitem(sys.modules, "torch", torch)
    monkeypatch.setitem(sys.modules, "transkun", transkun)
    monkeypatch.setitem(sys.modules, "transkun.Data", data)
    monkeypatch.setitem(sys.modules, "moduleconf", moduleconf)
    FakeTransKun.instances = []
    return SimpleNamespace(torch=torch, moduleconf=moduleconf, package=package)


def test_importing_the_engine_does_not_import_torch():
    code = (
        "import sys, bsharp_transcribe.engine; "
        "print(sorted(m for m in ('torch', 'transkun', 'moduleconf') if m in sys.modules))"
    )
    result = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=True
    )
    assert result.stdout.strip() == "[]"


@pytest.mark.parametrize(
    ("requested", "cuda", "mps", "expected"),
    [
        ("auto", True, True, "cuda"),
        ("auto", False, True, "cpu"),
        ("auto", False, False, "cpu"),
        ("cpu", True, True, "cpu"),
        ("cuda", True, False, "cuda"),
        ("mps", False, True, "mps"),
    ],
)
def test_resolve_device(requested, cuda, mps, expected):
    assert resolve_device(requested, fake_torch(cuda=cuda, mps=mps)) == expected


@pytest.mark.parametrize(
    ("requested", "mps"),
    [("cuda", True), ("mps", False), ("mps", None)],
)
def test_an_unavailable_device_raises_device_unavailable(requested, mps):
    with pytest.raises(TranscribeError) as caught:
        resolve_device(requested, fake_torch(cuda=False, mps=mps))
    assert caught.value.code is ErrorCode.DEVICE_UNAVAILABLE
    assert requested in caught.value.message


def test_an_unknown_device_is_a_value_error():
    with pytest.raises(ValueError):
        resolve_device("tpu", fake_torch())


def test_load_raises_device_unavailable_before_importing_transkun(fakes, monkeypatch):
    monkeypatch.setitem(sys.modules, "transkun", None)
    with pytest.raises(TranscribeError) as caught:
        TranskunEngine().load("mps")
    assert caught.value.code is ErrorCode.DEVICE_UNAVAILABLE


def test_load_without_transkun_raises_model_unavailable(fakes, monkeypatch):
    monkeypatch.setitem(sys.modules, "transkun", None)
    monkeypatch.delitem(sys.modules, "transkun.Data")
    engine = TranskunEngine()
    with pytest.raises(TranscribeError) as caught:
        engine.load()
    assert caught.value.code is ErrorCode.MODEL_UNAVAILABLE
    assert not engine.loaded


def test_load_without_torch_raises_model_unavailable(fakes, monkeypatch):
    monkeypatch.setitem(sys.modules, "torch", None)
    with pytest.raises(TranscribeError) as caught:
        TranskunEngine().load()
    assert caught.value.code is ErrorCode.MODEL_UNAVAILABLE


def test_a_missing_checkpoint_raises_model_unavailable(fakes):
    (fakes.package / "pretrained" / "2.0.pt").unlink()
    with pytest.raises(TranscribeError) as caught:
        TranskunEngine().load()
    assert caught.value.code is ErrorCode.MODEL_UNAVAILABLE
    assert "2.0.pt" in caught.value.message


def test_a_checkpoint_that_fails_to_load_raises_model_unavailable(fakes):
    def broken(*args, **kwargs):
        raise RuntimeError("bad pickle")

    fakes.torch.load = broken
    with pytest.raises(TranscribeError) as caught:
        TranskunEngine().load()
    assert caught.value.code is ErrorCode.MODEL_UNAVAILABLE
    assert "bad pickle" in caught.value.message


def test_load_reads_the_2_0_checkpoint_once(fakes):
    engine = TranskunEngine()
    assert engine.load() == "cpu"
    assert engine.load("cuda") == "cpu"

    pretrained = fakes.package / "pretrained"
    assert fakes.moduleconf.parsed == [str(pretrained / "2.0.conf")]
    assert fakes.torch.loads == [(str(pretrained / "2.0.pt"), "cpu", True)]
    [model] = FakeTransKun.instances
    assert model.conf == "conf"
    assert model.device == "cpu"
    assert model.state == {"w": "best"}
    assert model.evaluated
    assert engine.device == "cpu"


def test_load_falls_back_to_state_dict(fakes):
    fakes.torch.checkpoint = {"state_dict": {"w": "last"}}
    TranskunEngine().load()
    assert FakeTransKun.instances[0].state == {"w": "last"}


def test_load_takes_explicit_checkpoint_paths(fakes, tmp_path):
    weights = tmp_path / "other.pt"
    conf = tmp_path / "other.conf"
    weights.write_bytes(b"w")
    conf.write_text("{}")
    TranskunEngine(weights=weights, conf=conf).load()
    assert fakes.moduleconf.parsed == [str(conf)]
    assert fakes.torch.loads[0][0] == str(weights)


def test_transcribe_before_load_is_an_error():
    with pytest.raises(RuntimeError):
        TranskunEngine().transcribe(np.zeros(10, dtype=np.float32))


def test_transcribe_passes_float32_frames_by_channels_to_the_model(fakes):
    engine = TranskunEngine()
    engine.load()
    engine.transcribe(np.zeros((100, 2), dtype=np.float64))
    engine.transcribe(np.zeros(50, dtype=np.float32))

    [model] = FakeTransKun.instances
    (stereo, kwargs), (mono, _) = model.calls
    assert kwargs == {"discardSecondHalf": False}
    assert stereo.array.shape == (100, 2)
    assert stereo.array.dtype == np.float32
    assert stereo.device == "cpu"
    assert mono.array.shape == (50, 1)


def test_transcribe_rejects_empty_or_misshapen_audio(fakes):
    engine = TranskunEngine()
    engine.load()
    for audio in (np.zeros(0), np.zeros((2, 2, 2))):
        with pytest.raises(ValueError):
            engine.transcribe(audio)


def test_transcribe_returns_notes_and_pedal_events(fakes, tmp_path):
    engine = TranskunEngine()
    engine.load()
    result = engine.transcribe(np.zeros(100, dtype=np.float32))

    assert isinstance(result, MidiResult)
    assert result.note_count == 2
    assert result.pedal_count == 2

    out = tmp_path / "take.transkun.mid"
    result.write(out)
    [piano] = pretty_midi.PrettyMIDI(str(out)).instruments
    assert [(n.pitch, n.velocity) for n in piano.notes] == [(60, 80), (64, 64)]
    assert piano.notes[1].end == pytest.approx(1.25, abs=1e-3)
    assert sorted((c.number, c.value) for c in piano.control_changes) == [
        (64, 0),
        (64, 100),
        (67, 0),
        (67, 90),
    ]


def test_an_empty_transcription_counts_nothing():
    result = PrettyMidiResult(pretty_midi.PrettyMIDI())
    assert (result.note_count, result.pedal_count) == (0, 0)


def test_transkun_engine_fits_the_engine_protocol():
    engine = TranskunEngine()
    assert isinstance(engine, Engine)
    assert engine.name == "transkun"
    assert engine.sample_rate == 44100
    assert engine.version == "2.0.1"
    assert not engine.loaded
