# SPDX-License-Identifier: Apache-2.0
"""The `bsharp-transcribe` command line: a click group that auto-registers subcommands.

Every module in `bsharp_transcribe.commands` that exposes a `command` (or a `commands` tuple,
for a pair such as install and uninstall) is added to the group, so a new subcommand is a new
file and needs no edit here. With no subcommand it opens the menu when stdin is a terminal,
and otherwise prints the help and exits 2. Nothing here imports torch.
"""

import importlib
import pkgutil
import sys

import click

from bsharp_transcribe import commands

EXIT_USAGE = 2


@click.group(invoke_without_command=True)
@click.version_option(package_name="bsharp-transcribe", message="%(version)s")
@click.pass_context
def main(ctx: click.Context) -> None:
    """Turn a recording of a piano piece into MIDI.

    Run with no arguments in a terminal for a menu.
    """
    if ctx.invoked_subcommand is not None:
        return
    if not sys.stdin.isatty():
        click.echo(ctx.get_help())
        ctx.exit(EXIT_USAGE)
    from bsharp_transcribe.menu import run_menu

    run_menu()


def _register_commands() -> None:
    for info in pkgutil.iter_modules(commands.__path__):
        module = importlib.import_module(f"{commands.__name__}.{info.name}")
        found = getattr(module, "commands", None) or (getattr(module, "command", None),)
        for command in found:
            if isinstance(command, click.Command):
                main.add_command(command)


_register_commands()
