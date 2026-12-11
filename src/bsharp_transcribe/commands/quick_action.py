# SPDX-License-Identifier: Apache-2.0
"""`bsharp-transcribe install-quick-action` and `uninstall-quick-action`.

They add and remove the "Transcribe to MIDI" Quick Action in `~/Library/Services`; see
`bsharp_transcribe.quick_action`. macOS only: elsewhere both exit 2 with a message.
"""

import sys

import click

from bsharp_transcribe import quick_action
from bsharp_transcribe.errors import ExitCode


def _require_macos() -> None:
    if sys.platform != "darwin":
        click.echo("Quick Actions are a macOS feature; this command does nothing here.", err=True)
        sys.exit(ExitCode.USAGE)


@click.command("install-quick-action")
def install_command() -> None:
    """Add a "Transcribe to MIDI" Quick Action to Finder for the current user."""
    _require_macos()
    cli = quick_action.find_cli()
    if cli is None:
        click.echo(
            f"Can't find the {quick_action.CLI_NAME} command to point the Quick Action at. "
            "Install it with `uv tool install`, then run this again.",
            err=True,
        )
        sys.exit(ExitCode.ENVIRONMENT)
    path = quick_action.install(cli)
    click.echo(f"Installed {path}")
    click.echo(f"It runs {cli}.")
    click.echo(
        f"In Finder, select audio or video files, then choose Quick Actions > {quick_action.NAME}."
    )


@click.command("uninstall-quick-action")
def uninstall_command() -> None:
    """Remove the "Transcribe to MIDI" Quick Action."""
    _require_macos()
    path = quick_action.uninstall()
    if path is None:
        click.echo(f"The {quick_action.NAME} Quick Action isn't installed.")
    else:
        click.echo(f"Removed {path}")


commands = (install_command, uninstall_command)
