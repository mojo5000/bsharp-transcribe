# SPDX-License-Identifier: Apache-2.0
"""The interactive menu: `bsharp-transcribe` with no arguments, in a terminal.

A blockhead-clikit `Menu` over the same actions as the CLI. Each item asks its questions,
then calls the runner or the doctor checks and draws the result with the CLI's renderers,
so the menu adds prompts, not behaviour. Ctrl-C during a run returns to the menu; `q`
quits. Nothing is remembered between sessions. Nothing here imports torch.
"""

import contextlib
import shlex
from dataclasses import dataclass, field
from pathlib import Path

from cli_kit import Menu, prompts, ui, use_theme

from bsharp_transcribe import doctor
from bsharp_transcribe.commands import doctor as doctor_command
from bsharp_transcribe.commands import transcribe as transcribe_command
from bsharp_transcribe.errors import ErrorCode
from bsharp_transcribe.events import DEVICES, Job
from bsharp_transcribe.platform import OpenError, open_file
from bsharp_transcribe.render import HINTS, HumanRenderer
from bsharp_transcribe.runner import expand_inputs, output_path, run

TITLE = "bsharp-transcribe"
THEME = "clay"


@dataclass
class Session:
    """What the menu remembers while it is open: the MIDI files the last run wrote."""

    last_outputs: list[Path] = field(default_factory=list)


def build_menu(session: Session | None = None) -> Menu:
    session = session or Session()
    menu = Menu(TITLE)
    menu.add("Transcribe", lambda: transcribe(session), shortcut="t")
    menu.add("Doctor", check_install, shortcut="d")
    menu.add("Open last result", lambda: open_last(session), shortcut="o")
    return menu


def run_menu() -> None:
    use_theme(THEME)
    ui.banner(TITLE, "Turn a recording of a piano piece into MIDI.")
    build_menu().run()


def transcribe(session: Session) -> None:
    """Ask for the inputs, the device and whether to overwrite, then run the job."""
    inputs = ask_inputs()
    if not inputs:
        return
    files = expand_inputs(inputs)
    device = prompts.select("Device", choices=list(DEVICES), default="auto")
    existing = [path for path in files if output_path(path, None).exists()]
    force = bool(existing) and prompts.confirm(_overwrite_question(existing), default=False)
    run_job(Job(inputs=tuple(inputs), force=force, device=device), session)


def ask_inputs() -> list[Path]:
    """One or more files or folders that exist; a folder with no audio files is left out."""
    inputs: list[Path] = []
    while True:
        answer = prompts.path("File or folder to transcribe").strip()
        path = _parse_path(answer)
        if path is None:
            ui.error(f"Not found: {answer}" if answer else "Enter a file or folder.")
            continue
        if path.is_dir() and not expand_inputs([path]):
            ui.warn(f"No audio files in {path}.")
        else:
            inputs.append(path)
        if not prompts.confirm("Add another?", default=False):
            return inputs


def run_job(job: Job, session: Session) -> None:
    """Run `job` as `bsharp-transcribe transcribe` would, drawing it with the human renderer.

    The first Ctrl-C lets the file in progress finish and cancels the rest; the second
    stops at once. Either way the menu comes back.
    """
    renderer = HumanRenderer(ui.console)
    written = transcribe_command._Written(renderer)
    interrupt = transcribe_command._Interrupt(ui.console)
    try:
        with interrupt.installed():
            summary = run(
                job, transcribe_command.make_engine(), written, cancelled=interrupt.requested
            )
    except KeyboardInterrupt:
        renderer.close()
        ui.warn("Interrupted.")
        return
    finally:
        if written.outputs:
            session.last_outputs = list(written.outputs)

    for code in dict.fromkeys(summary.failures):
        if code == ErrorCode.MODEL_UNAVAILABLE:
            show_failed_checks()
        elif code in HINTS:
            ui.info(HINTS[code])


def show_failed_checks() -> None:
    """The doctor's table for just the checks that failed, so the fix is on screen."""
    failed = [check for check in _checks() if check.status is doctor.Status.FAIL]
    if failed:
        doctor_command.render(failed, ui.console)
    else:
        ui.info(HINTS[ErrorCode.MODEL_UNAVAILABLE])


def check_install() -> None:
    doctor_command.render(_checks(), ui.console)


def open_last(session: Session) -> None:
    if not session.last_outputs:
        ui.info("Nothing transcribed yet: run Transcribe first.")
        return
    for output in session.last_outputs:
        try:
            open_file(output, warn=ui.warn)
        except OpenError as exc:
            ui.warn(str(exc))


def _parse_path(answer: str) -> Path | None:
    """The path typed, or pasted or dragged in from a file manager (quoted, or with escaped
    spaces), if it exists."""
    candidates = [answer]
    with contextlib.suppress(ValueError):
        candidates += shlex.split(answer)[:1]
    for candidate in candidates:
        path = Path(candidate).expanduser()
        if candidate and path.exists():
            return path
    return None


def _checks() -> list[doctor.Check]:
    with ui.status("Checking the install…"):
        return doctor.run_checks(doctor_command.make_probes())


def _overwrite_question(existing: list[Path]) -> str:
    if len(existing) == 1:
        return f"{output_path(existing[0], None).name} already exists. Overwrite it?"
    return f"{len(existing)} MIDI files already exist. Overwrite them?"
