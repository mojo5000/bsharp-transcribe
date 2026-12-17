# SPDX-License-Identifier: Apache-2.0
"""The batch runner: the one place batch behaviour lives.

`run()` expands a job's inputs, plans each output, loads the engine once (and only if a file
needs it), transcribes the files in turn and reports everything through protocol events. The
CLI, the menu and `serve` all call it. It never prints: whatever a user sees is drawn from
the events. Nothing here imports torch; the engine does that when it loads.
"""

import os
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path

from bsharp_transcribe.audio import load_audio
from bsharp_transcribe.engine import Engine, MidiResult
from bsharp_transcribe.errors import ErrorCode, ErrorDetail, ExitCode, TranscribeError
from bsharp_transcribe.events import (
    EventHandler,
    FileFailed,
    FileFinished,
    FileSkipped,
    FileStarted,
    Job,
    ModelLoaded,
    ModelLoading,
    RunFinished,
    RunStarted,
    SkipReason,
)

AUDIO_EXTENSIONS = frozenset(
    {".wav", ".aif", ".aiff", ".aifc", ".caf", ".flac", ".ogg", ".oga", ".opus", ".mp3"}
    | {".m4a", ".aac", ".wma", ".wv", ".mka"}
    | {".mp4", ".m4v", ".mov", ".mkv", ".webm", ".avi", ".3gp"}
)
"""What a folder input expands to. A file named directly is tried whatever its extension."""

OUTPUT_SUFFIX = ".transkun.mid"

CANCELLED = ErrorDetail(ErrorCode.CANCELLED, "The job was cancelled.")


@dataclass(frozen=True)
class RunSummary:
    """What a run did, the same counts as its `run_finished` event."""

    succeeded: int
    skipped: int
    failed: int
    seconds: float
    failures: tuple[ErrorCode, ...] = field(default=())

    @property
    def exit_code(self) -> ExitCode:
        return ExitCode.for_run(self.failures)


def expand_inputs(inputs: Iterable[Path]) -> list[Path]:
    """Each input as given, with a folder replaced by its audio files.

    A folder expands non-recursively to the files in it with a known audio extension, sorted
    by name, hidden files left out. Anything else (a file, or a path that doesn't exist) is
    kept as given, so the run reports it.
    """
    expanded: list[Path] = []
    for path in inputs:
        if path.is_dir():
            expanded.extend(
                sorted(
                    child
                    for child in path.iterdir()
                    if child.is_file()
                    and not child.name.startswith(".")
                    and child.suffix.lower() in AUDIO_EXTENSIONS
                )
            )
        else:
            expanded.append(path)
    return expanded


def output_path(input_path: Path, out_dir: Path | None) -> Path:
    """`<stem>.transkun.mid`, beside the input or in `out_dir`."""
    name = input_path.stem + OUTPUT_SUFFIX
    return (out_dir / name) if out_dir is not None else input_path.with_name(name)


def run(
    job: Job,
    engine: Engine,
    on_event: EventHandler,
    cancelled: Callable[[], bool] = lambda: False,
) -> RunSummary:
    """Transcribe every input of `job` with `engine`, reporting progress to `on_event`.

    A file that fails is reported and the run goes on. `cancelled` is checked before each
    file; once it returns True, every file not yet started fails as cancelled. The engine is
    loaded on the first file that needs it, so a run whose files are all skipped never loads
    it; if loading fails, every later file that needs it fails with the same error.
    """
    started = time.monotonic()
    inputs = expand_inputs(job.inputs)
    on_event(
        RunStarted(
            inputs=tuple(inputs),
            device=getattr(engine, "device", None) or job.device,
            model=engine.name,
            model_version=engine.version,
        )
    )

    succeeded = skipped = 0
    failures: list[ErrorCode] = []
    load_error: ErrorDetail | None = None
    claimed: dict[Path, Path] = {}

    def fail(index: int, input_path: Path, error: ErrorDetail) -> None:
        failures.append(error.code)
        on_event(FileFailed(index=index, input=input_path, error=error))

    def ensure_loaded() -> None:
        nonlocal load_error
        if getattr(engine, "loaded", False):
            return
        on_event(ModelLoading())
        load_started = time.monotonic()
        try:
            engine.load(job.device)
        except Exception as exc:
            load_error = _detail(exc)
            raise
        on_event(ModelLoaded(seconds=time.monotonic() - load_started))

    for index, input_path in enumerate(inputs):
        if cancelled():
            for later, later_path in enumerate(inputs[index:], start=index):
                fail(later, later_path, CANCELLED)
            break

        output = output_path(input_path, job.out_dir)
        if output in claimed:
            fail(
                index,
                input_path,
                ErrorDetail(
                    ErrorCode.OUTPUT_EXISTS,
                    f"{output} is also the output of {claimed[output]} in this run.",
                ),
            )
            continue
        claimed[output] = input_path

        if output.is_dir():
            fail(
                index,
                input_path,
                ErrorDetail(ErrorCode.OUTPUT_EXISTS, f"{output} is a directory."),
            )
            continue
        if output.exists() and not job.force:
            skipped += 1
            on_event(
                FileSkipped(
                    index=index,
                    input=input_path,
                    output=output,
                    reason=SkipReason.OUTPUT_EXISTS,
                )
            )
            continue
        if load_error is not None:
            fail(index, input_path, load_error)
            continue

        try:
            audio, duration = load_audio(input_path, engine.sample_rate)
            ensure_loaded()
        except Exception as exc:
            fail(index, input_path, _detail(exc))
            continue

        on_event(
            FileStarted(index=index, input=input_path, output=output, duration_seconds=duration)
        )
        file_started = time.monotonic()
        try:
            result = engine.transcribe(audio)
            _write(result, output)
        except Exception as exc:
            fail(index, input_path, _detail(exc, output))
            continue
        succeeded += 1
        on_event(
            FileFinished(
                index=index,
                output=output,
                notes=result.note_count,
                pedal_events=result.pedal_count,
                seconds=time.monotonic() - file_started,
            )
        )

    summary = RunSummary(
        succeeded=succeeded,
        skipped=skipped,
        failed=len(failures),
        seconds=time.monotonic() - started,
        failures=tuple(failures),
    )
    on_event(
        RunFinished(
            succeeded=summary.succeeded,
            skipped=summary.skipped,
            failed=summary.failed,
            seconds=summary.seconds,
        )
    )
    return summary


def _write(result: MidiResult, output: Path) -> None:
    """Write beside the output and rename, so a failed write never leaves a partial file
    that a later run would skip as existing."""
    output.parent.mkdir(parents=True, exist_ok=True)
    partial = output.with_name(f".{output.name}.partial")
    try:
        result.write(partial)
        os.replace(partial, output)
    finally:
        partial.unlink(missing_ok=True)


def _detail(exc: Exception, output: Path | None = None) -> ErrorDetail:
    """The error a file reports for `exc`."""
    if isinstance(exc, TranscribeError):
        return exc.detail
    if isinstance(exc, OSError) and output is not None and output.exists():
        return ErrorDetail(ErrorCode.OUTPUT_EXISTS, f"Could not overwrite {output}: {exc}")
    return ErrorDetail(ErrorCode.INTERNAL, f"{type(exc).__name__}: {exc}")
