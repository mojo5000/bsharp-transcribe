# SPDX-License-Identifier: Apache-2.0
"""Drawing a run's events: as protocol JSON lines, or as rich text for a human.

Both renderers are `EventHandler`s, so the runner never knows which one it is feeding.
Nothing here imports torch.
"""

from pathlib import Path
from typing import TextIO

from rich.console import Console
from rich.status import Status
from rich.text import Text

from bsharp_transcribe.errors import ErrorCode
from bsharp_transcribe.events import (
    Event,
    FileFailed,
    FileFinished,
    FileSkipped,
    FileStarted,
    ModelLoaded,
    ModelLoading,
    RunFinished,
    RunStarted,
    SkipReason,
)

HINTS = {
    ErrorCode.MODEL_UNAVAILABLE: "Run `bsharp-transcribe doctor` to check the install.",
    ErrorCode.DEVICE_UNAVAILABLE: (
        "Try `--device auto`, or run `bsharp-transcribe doctor` to see what this machine has."
    ),
}
"""What to tell a human after a run that failed for an environment reason."""


class JsonRenderer:
    """Writes each event's `to_json()` as one compact line on `stream`, and nothing else."""

    def __init__(self, stream: TextIO) -> None:
        self.stream = stream

    def __call__(self, event: Event) -> None:
        self.stream.write(event.to_line() + "\n")
        self.stream.flush()


class HumanRenderer:
    """One line per file (its name, then its notes and seconds, or why it was skipped or
    failed), then a summary. A spinner shows model loading and the file in progress when
    the console is a terminal."""

    def __init__(self, console: Console) -> None:
        self.console = console
        self.inputs: tuple[Path, ...] = ()
        self._status: Status | None = None

    def __call__(self, event: Event) -> None:
        self._stop_status()
        match event:
            case RunStarted(inputs=inputs, device=device):
                self.inputs = inputs
                count = f"{len(inputs)} file{'' if len(inputs) == 1 else 's'}"
                where = "" if device == "auto" else f" on {device}"
                self._print(Text(f"Transcribing {count}{where}", style="bold"))
            case ModelLoading():
                self._start_status("Loading the model…")
            case ModelLoaded(seconds=seconds):
                self._print(Text(f"Model loaded in {seconds:.1f} s", style="dim"))
            case FileStarted(input=input_path, duration_seconds=duration):
                self._start_status(f"{input_path.name} ({duration:.0f} s of audio)…")
            case FileFinished(index=index, output=output, notes=notes, seconds=seconds):
                self._print(
                    Text.assemble(
                        ("✓ ", "green"),
                        (self._name(index), "bold"),
                        f"  {notes:,} note{'' if notes == 1 else 's'}",
                        f"  {seconds:.1f} s",
                        (f"  → {output}", "dim"),
                    )
                )
            case FileSkipped(input=input_path, output=output, reason=reason):
                self._print(
                    Text.assemble(
                        ("– ", "yellow"),
                        (input_path.name, "bold"),
                        ("  skipped: ", "yellow"),
                        _skip_reason(reason, output),
                    )
                )
            case FileFailed(input=input_path, error=error):
                self._print(
                    Text.assemble(
                        ("✗ ", "red"),
                        (input_path.name, "bold"),
                        ("  failed: ", "red"),
                        error.message,
                    )
                )
            case RunFinished(succeeded=succeeded, skipped=skipped, failed=failed, seconds=s):
                style = "red" if failed else "green"
                summary = f"{succeeded} transcribed, {skipped} skipped, {failed} failed"
                self._print(Text(f"{summary} in {s:.1f} s", style=f"bold {style}"))

    def close(self) -> None:
        """Stop any spinner, e.g. when the run is interrupted."""
        self._stop_status()

    def _name(self, index: int) -> str:
        return self.inputs[index].name if index < len(self.inputs) else f"file {index}"

    def _print(self, text: Text) -> None:
        self.console.print(text, soft_wrap=True)

    def _start_status(self, message: str) -> None:
        if self.console.is_terminal:
            self._status = self.console.status(message)
            self._status.start()

    def _stop_status(self) -> None:
        if self._status is not None:
            self._status.stop()
            self._status = None


def _skip_reason(reason: SkipReason, output: Path) -> str:
    if reason == SkipReason.OUTPUT_EXISTS:
        return f"{output} already exists (use --force to overwrite)"
    return str(reason)
