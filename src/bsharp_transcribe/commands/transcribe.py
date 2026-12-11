# SPDX-License-Identifier: Apache-2.0
"""`bsharp-transcribe transcribe`: run one job from the command line.

The batch runner does the work; this module turns arguments into a `Job`, picks a renderer
(rich text, or protocol JSON lines with `--json`) and maps the run to an exit code per
docs/protocol.md. Ctrl-C lets the file in progress finish, fails the rest as cancelled and
exits 130; a second Ctrl-C quits at once. With `--open` (or `--app`), each MIDI file written
in the run is opened once the run has finished; a file that won't open is a warning only.
"""

import contextlib
import signal
import sys
import threading
from collections.abc import Iterator
from pathlib import Path

import click
from rich.console import Console

from bsharp_transcribe.engine import Engine, TranskunEngine
from bsharp_transcribe.events import DEVICES, Event, EventHandler, FileFinished, Job
from bsharp_transcribe.platform import OpenError, open_file
from bsharp_transcribe.render import HINTS, HumanRenderer, JsonRenderer
from bsharp_transcribe.runner import run

EXIT_INTERRUPTED = 130


def make_engine() -> Engine:
    """The engine a CLI run uses; tests replace it with a fake."""
    return TranskunEngine()


@click.command("transcribe")
@click.argument(
    "inputs", nargs=-1, required=True, type=click.Path(path_type=Path), metavar="INPUTS..."
)
@click.option(
    "--out",
    "--out-dir",
    "out_dir",
    type=click.Path(file_okay=False, path_type=Path),
    help="Write the MIDI files here instead of beside each input.",
)
@click.option(
    "--device",
    type=click.Choice(DEVICES),
    default="auto",
    show_default=True,
    help="Where to run the model.",
)
@click.option("--force", is_flag=True, help="Overwrite MIDI files that already exist.")
@click.option(
    "--json",
    "as_json",
    is_flag=True,
    help="Print protocol v1 JSON lines on stdout and nothing else (logs go to stderr).",
)
@click.option("--open", "open_outputs", is_flag=True, help="Open the MIDI files written when done.")
@click.option(
    "--app",
    metavar="NAME",
    help="Open them in this app instead of the default (macOS only; implies --open).",
)
def command(
    inputs: tuple[Path, ...],
    out_dir: Path | None,
    device: str,
    force: bool,
    as_json: bool,
    open_outputs: bool,
    app: str | None,
) -> None:
    """Transcribe audio files (or folders of them) to MIDI."""
    job = Job(inputs=inputs, out_dir=out_dir, force=force, device=device)
    stderr = Console(stderr=True, highlight=False)
    stdout = sys.stdout
    interrupt = _Interrupt(stderr)
    human = None if as_json else HumanRenderer(Console(file=stdout, highlight=False))
    renderer = JsonRenderer(stdout) if human is None else human
    written = _Written(renderer)
    # With --json, anything a library prints goes to stderr so stdout stays protocol lines.
    quiet = contextlib.redirect_stdout(sys.stderr) if as_json else contextlib.nullcontext()
    try:
        with quiet, interrupt.installed():
            summary = run(job, make_engine(), written, cancelled=interrupt.requested)
    except KeyboardInterrupt:
        if human is not None:
            human.close()
        stderr.print("Interrupted.")
        sys.exit(EXIT_INTERRUPTED)

    for code in dict.fromkeys(summary.failures):
        if code in HINTS:
            stderr.print(HINTS[code])
    if open_outputs or app:
        _open_all(written.outputs, app, stderr)
    sys.exit(EXIT_INTERRUPTED if interrupt.requested() else int(summary.exit_code))


class _Written:
    """Passes each event on to `renderer`, noting the outputs of files that finished."""

    def __init__(self, renderer: EventHandler) -> None:
        self.renderer = renderer
        self.outputs: list[Path] = []

    def __call__(self, event: Event) -> None:
        if isinstance(event, FileFinished):
            self.outputs.append(event.output)
        self.renderer(event)


def _open_all(outputs: list[Path], app: str | None, console: Console) -> None:
    """Open each output, warning (once per message) about whatever goes wrong."""
    warned: set[str] = set()

    def warn(message: str) -> None:
        if message not in warned:
            warned.add(message)
            console.print(f"Warning: {message}", markup=False)

    for output in outputs:
        try:
            open_file(output, app, warn=warn)
        except OpenError as exc:
            warn(str(exc))


class _Interrupt:
    """The first Ctrl-C asks the run to stop after the current file; the next one raises
    KeyboardInterrupt as usual."""

    def __init__(self, console: Console) -> None:
        self.console = console
        self._requested = False

    def requested(self) -> bool:
        return self._requested

    def _handle(self, signum: int, frame: object) -> None:
        self._requested = True
        signal.signal(signal.SIGINT, signal.default_int_handler)
        self.console.print("Stopping after the current file (Ctrl-C again to quit now)…")

    @contextlib.contextmanager
    def installed(self) -> Iterator[None]:
        if threading.current_thread() is not threading.main_thread():
            yield
            return
        previous = signal.signal(signal.SIGINT, self._handle)
        try:
            yield
        finally:
            signal.signal(signal.SIGINT, previous)
