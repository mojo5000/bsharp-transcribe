# SPDX-License-Identifier: Apache-2.0
"""The transcription engine: audio samples in, a MIDI result out.

`Engine` is the seam the batch runner and the tests use; `TranskunEngine` is the one real
engine. torch, transkun and moduleconf are imported inside `TranskunEngine.load()`, never at
module level, so importing this module (and so starting the CLI or the menu) stays fast.
"""

import importlib.metadata
from pathlib import Path
from typing import Any, Protocol, runtime_checkable

import numpy as np

from bsharp_transcribe.errors import ErrorCode, TranscribeError

SUSTAIN_CC = 64
SOFT_CC = 67


@runtime_checkable
class MidiResult(Protocol):
    """A transcription, ready to write as a MIDI file."""

    @property
    def note_count(self) -> int: ...

    @property
    def pedal_count(self) -> int:
        """Sustain-pedal (CC64) events, the `pedal_events` of `file_finished`."""
        ...

    def write(self, path: Path) -> None: ...


@runtime_checkable
class Engine(Protocol):
    """Loads a model once, then transcribes any number of audio arrays."""

    name: str

    @property
    def version(self) -> str: ...

    @property
    def sample_rate(self) -> int:
        """The rate `transcribe` expects its audio at, in Hz."""
        ...

    def load(self, device: str = "auto") -> str:
        """Load the model on `device` and return the device it resolved to."""
        ...

    def transcribe(self, audio: np.ndarray) -> MidiResult:
        """Transcribe float samples in [-1, 1], shaped (frames,) or (frames, channels)."""
        ...


def resolve_device(requested: str, torch: Any) -> str:
    """The torch device for a requested one (`auto`, `cpu`, `cuda` or `mps`).

    `auto` is cuda when it is available, else cpu. It is never mps: Transkun's semi-CRF decode
    runs on the CPU, and mps measured no faster. An explicit `cuda` or `mps` that this machine
    can't provide raises `device_unavailable`.
    """
    if requested == "auto":
        return "cuda" if torch.cuda.is_available() else "cpu"
    if requested == "cpu":
        return "cpu"
    if requested == "cuda":
        available = torch.cuda.is_available()
    elif requested == "mps":
        mps = getattr(torch.backends, "mps", None)
        available = mps is not None and mps.is_available()
    else:
        raise ValueError(f"unknown device {requested!r}")
    if not available:
        raise TranscribeError(
            ErrorCode.DEVICE_UNAVAILABLE, f"{requested} was requested but is not available here"
        )
    return requested


class PrettyMidiResult:
    """A `MidiResult` over a pretty_midi.PrettyMIDI."""

    def __init__(self, midi: Any) -> None:
        self.midi = midi

    @property
    def note_count(self) -> int:
        return sum(len(instrument.notes) for instrument in self.midi.instruments)

    @property
    def pedal_count(self) -> int:
        return sum(
            1
            for instrument in self.midi.instruments
            for change in instrument.control_changes
            if change.number == SUSTAIN_CC
        )

    def write(self, path: Path) -> None:
        self.midi.write(str(path))


class TranskunEngine:
    """Transkun 2.0, with the checkpoint that ships in the transkun package.

    Notes come out with velocities and their key-up offsets; the sustain (CC64) and soft
    (CC67) pedals come out as control changes, on at the press and 0 at the release.
    """

    name = "transkun"
    SAMPLE_RATE = 44100
    CHECKPOINT = "2.0"

    def __init__(self, weights: Path | None = None, conf: Path | None = None) -> None:
        """`weights` and `conf` default to transkun's own pretrained/2.0.pt and 2.0.conf."""
        self._weights = weights
        self._conf = conf
        self._model: Any = None
        self._torch: Any = None
        self._write_midi: Any = None
        self.device: str | None = None

    @property
    def version(self) -> str:
        try:
            return importlib.metadata.version("transkun")
        except importlib.metadata.PackageNotFoundError:
            return "unknown"

    @property
    def sample_rate(self) -> int:
        return self.SAMPLE_RATE

    @property
    def loaded(self) -> bool:
        return self._model is not None

    def load(self, device: str = "auto") -> str:
        """Load the checkpoint once; a later call keeps the model and the device it chose."""
        if self.device is not None:
            return self.device
        try:
            import torch
        except ImportError as exc:
            raise TranscribeError(
                ErrorCode.MODEL_UNAVAILABLE, f"torch is not installed: {exc}"
            ) from exc
        resolved = resolve_device(device, torch)
        try:
            import moduleconf
            import transkun
            from transkun.Data import writeMidi
        except ImportError as exc:
            raise TranscribeError(
                ErrorCode.MODEL_UNAVAILABLE, f"transkun is not installed: {exc}"
            ) from exc

        pretrained = Path(transkun.__file__).parent / "pretrained"
        weights = self._weights or pretrained / f"{self.CHECKPOINT}.pt"
        conf = self._conf or pretrained / f"{self.CHECKPOINT}.conf"
        for path in (weights, conf):
            if not Path(path).is_file():
                raise TranscribeError(
                    ErrorCode.MODEL_UNAVAILABLE, f"the Transkun checkpoint is missing: {path}"
                )

        try:
            conf_manager = moduleconf.parseFromFile(str(conf))
            model_class = conf_manager["Model"].module.TransKun
            model_conf = conf_manager["Model"].config
            checkpoint = torch.load(str(weights), map_location=resolved, weights_only=True)
            state = checkpoint.get("best_state_dict", checkpoint.get("state_dict"))
            if state is None:
                raise KeyError("the checkpoint has no state_dict")
            model = model_class(conf=model_conf).to(resolved)
            model.load_state_dict(state, strict=False)
            model.eval()
        except TranscribeError:
            raise
        except Exception as exc:
            raise TranscribeError(
                ErrorCode.MODEL_UNAVAILABLE, f"could not load the Transkun checkpoint: {exc}"
            ) from exc

        fs = getattr(model, "fs", self.SAMPLE_RATE)
        if fs != self.SAMPLE_RATE:
            raise TranscribeError(
                ErrorCode.MODEL_UNAVAILABLE,
                f"the checkpoint expects {fs} Hz audio, not {self.SAMPLE_RATE} Hz",
            )

        self._torch = torch
        self._write_midi = writeMidi
        self._model = model
        self.device = resolved
        return resolved

    def transcribe(self, audio: np.ndarray) -> PrettyMidiResult:
        if not self.loaded:
            raise RuntimeError("TranskunEngine.load() must be called before transcribe()")
        samples = np.asarray(audio, dtype=np.float32)
        if samples.ndim == 1:
            samples = samples[:, np.newaxis]
        if samples.ndim != 2 or samples.shape[0] == 0:
            raise ValueError(f"audio must be (frames,) or (frames, channels), not {audio.shape}")
        torch = self._torch
        with torch.inference_mode():
            x = torch.from_numpy(np.ascontiguousarray(samples)).to(self.device)
            notes = self._model.transcribe(x, discardSecondHalf=False)
        return PrettyMidiResult(self._write_midi(notes))
