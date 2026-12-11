# SPDX-License-Identifier: Apache-2.0
"""The vocabulary of the tool: the job, the events a run emits, and their JSON form.

The core reports progress through an `on_event` callback (an `EventHandler`). The CLI's
`--json`, `serve` and the Mac app all read the same JSON lines, specified in
docs/protocol.md; tests/test_events.py checks that the doc and these classes agree.
Nothing here imports torch.
"""

import dataclasses
import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any, ClassVar

from bsharp_transcribe.errors import ErrorDetail

PROTOCOL_VERSION = 1

DEVICES = ("auto", "cpu", "cuda", "mps")


class SkipReason(StrEnum):
    """Why a file was skipped without being transcribed."""

    OUTPUT_EXISTS = "output_exists"


@dataclass(frozen=True)
class Job:
    """One transcription request: the CLI's arguments, or a serve `transcribe` request."""

    inputs: tuple[Path, ...]
    out_dir: Path | None = None
    force: bool = False
    device: str = "auto"

    def __post_init__(self) -> None:
        inputs = tuple(Path(p) for p in self.inputs)
        if not inputs:
            raise ValueError("a job needs at least one input")
        if self.device not in DEVICES:
            raise ValueError(f"device must be one of {', '.join(DEVICES)}, not {self.device!r}")
        object.__setattr__(self, "inputs", inputs)
        if self.out_dir is not None:
            object.__setattr__(self, "out_dir", Path(self.out_dir))

    def to_json(self) -> dict[str, Any]:
        return {
            "inputs": [str(p) for p in self.inputs],
            "out_dir": None if self.out_dir is None else str(self.out_dir),
            "force": self.force,
            "device": self.device,
        }

    @classmethod
    def from_json(cls, data: Mapping[str, Any]) -> "Job":
        """Read a job from its JSON form, ignoring fields it doesn't know (such as `op`)."""
        inputs = data.get("inputs")
        if not isinstance(inputs, list) or not all(isinstance(p, str) for p in inputs):
            raise ValueError("inputs must be a list of strings")
        out_dir = data.get("out_dir")
        if out_dir is not None and not isinstance(out_dir, str):
            raise ValueError("out_dir must be a string or null")
        force = data.get("force", False)
        if not isinstance(force, bool):
            raise ValueError("force must be a boolean")
        device = data.get("device", "auto")
        if not isinstance(device, str):
            raise ValueError("device must be a string")
        return cls(
            inputs=tuple(Path(p) for p in inputs),
            out_dir=None if out_dir is None else Path(out_dir),
            force=force,
            device=device,
        )


def _jsonable(value: Any) -> Any:
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, tuple | list):
        return [_jsonable(v) for v in value]
    if isinstance(value, ErrorDetail):
        return value.to_json()
    return value


@dataclass(frozen=True, kw_only=True)
class _Line:
    """A protocol line: `v`, `event` and `id`, then the event's own fields."""

    event: ClassVar[str]
    id: str | None = None

    def to_json(self) -> dict[str, Any]:
        body: dict[str, Any] = {"v": PROTOCOL_VERSION, "event": self.event, "id": self.id}
        for field in dataclasses.fields(self):
            if field.name != "id":
                body[field.name] = _jsonable(getattr(self, field.name))
        return body

    def to_line(self) -> str:
        """The event as one line of compact JSON, without the newline."""
        return json.dumps(self.to_json(), ensure_ascii=False, separators=(",", ":"))


@dataclass(frozen=True, kw_only=True)
class RunStarted(_Line):
    event: ClassVar[str] = "run_started"
    inputs: tuple[Path, ...]
    device: str
    model: str
    model_version: str


@dataclass(frozen=True, kw_only=True)
class ModelLoading(_Line):
    event: ClassVar[str] = "model_loading"


@dataclass(frozen=True, kw_only=True)
class ModelLoaded(_Line):
    event: ClassVar[str] = "model_loaded"
    seconds: float


@dataclass(frozen=True, kw_only=True)
class FileStarted(_Line):
    event: ClassVar[str] = "file_started"
    index: int
    input: Path
    output: Path
    duration_seconds: float


@dataclass(frozen=True, kw_only=True)
class FileFinished(_Line):
    event: ClassVar[str] = "file_finished"
    index: int
    output: Path
    notes: int
    pedal_events: int
    seconds: float


@dataclass(frozen=True, kw_only=True)
class FileSkipped(_Line):
    event: ClassVar[str] = "file_skipped"
    index: int
    input: Path
    output: Path
    reason: SkipReason


@dataclass(frozen=True, kw_only=True)
class FileFailed(_Line):
    event: ClassVar[str] = "file_failed"
    index: int
    input: Path
    error: ErrorDetail


@dataclass(frozen=True, kw_only=True)
class RunFinished(_Line):
    event: ClassVar[str] = "run_finished"
    succeeded: int
    skipped: int
    failed: int
    seconds: float


@dataclass(frozen=True, kw_only=True)
class Pong(_Line):
    """Serve only: the reply to `ping`."""

    event: ClassVar[str] = "pong"


@dataclass(frozen=True, kw_only=True)
class ErrorReply(_Line):
    """Serve only: a request the worker could not act on."""

    event: ClassVar[str] = "error"
    error: ErrorDetail


Event = (
    RunStarted
    | ModelLoading
    | ModelLoaded
    | FileStarted
    | FileFinished
    | FileSkipped
    | FileFailed
    | RunFinished
)
"""What the core emits during a run."""

ServeReply = Pong | ErrorReply
"""What `serve` writes besides a job's events."""

EventHandler = Callable[[Event], None]

EVENT_TYPES: tuple[type[_Line], ...] = (
    RunStarted,
    ModelLoading,
    ModelLoaded,
    FileStarted,
    FileFinished,
    FileSkipped,
    FileFailed,
    RunFinished,
    Pong,
    ErrorReply,
)
"""Every line type, in the order docs/protocol.md lists them."""
