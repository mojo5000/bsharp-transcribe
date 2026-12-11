# SPDX-License-Identifier: Apache-2.0
"""The "Transcribe to MIDI" Quick Action: an Automator bundle shipped as package data.

Its one step is a zsh script that runs `bsharp-transcribe transcribe --json` on the files
selected in Finder and posts a notification with the counts from `run_finished`. A Quick
Action runs with a bare PATH that lacks `~/.local/bin`, so `install` writes the CLI's
absolute path into the script in place of `CLI_PLACEHOLDER`. macOS only.
"""

import plistlib
import shlex
import shutil
import subprocess
import sys
from importlib import resources
from pathlib import Path

NAME = "Transcribe to MIDI"
BUNDLE = f"{NAME}.workflow"
CLI_PLACEHOLDER = "@BSHARP_TRANSCRIBE_CLI@"
CLI_NAME = "bsharp-transcribe"
PBS = Path("/System/Library/CoreServices/pbs")


def services_dir() -> Path:
    """Where macOS looks for the current user's Quick Actions."""
    return Path.home() / "Library" / "Services"


def installed_path() -> Path:
    return services_dir() / BUNDLE


def find_cli() -> Path | None:
    """The absolute path of the `bsharp-transcribe` script this Python runs from, else the
    one on PATH. The first is right for a uv tool or a venv: its scripts sit beside its
    python, which is not resolved, since a venv's python is a symlink to the base one."""
    beside = Path(sys.executable).parent / CLI_NAME
    if beside.is_file():
        return beside.absolute()
    found = shutil.which(CLI_NAME)
    return None if found is None else Path(found).absolute()


def install(cli: Path) -> Path:
    """Copy the bundle into the user's Services folder, replacing any earlier copy, with
    `cli` written into its script. Returns the installed bundle's path."""
    target = installed_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        shutil.rmtree(target)
    with resources.as_file(resources.files(__package__) / BUNDLE) as source:
        shutil.copytree(source, target)
    document = target / "Contents" / "document.wflow"
    workflow = plistlib.loads(document.read_bytes())
    for step in workflow["actions"]:
        parameters = step["action"]["ActionParameters"]
        parameters["COMMAND_STRING"] = parameters["COMMAND_STRING"].replace(
            CLI_PLACEHOLDER, shlex.quote(str(cli))
        )
    document.write_bytes(plistlib.dumps(workflow))
    _refresh_services()
    return target


def uninstall() -> Path | None:
    """Remove the installed bundle. Returns its path, or None if it wasn't installed."""
    target = installed_path()
    if not target.exists():
        return None
    shutil.rmtree(target)
    _refresh_services()
    return target


def _refresh_services() -> None:
    """Ask macOS to rescan Services so the menu changes now rather than at next login.
    Best effort: the change still lands at next login if this fails."""
    if PBS.exists():
        subprocess.run([str(PBS), "-update"], check=False, capture_output=True)
