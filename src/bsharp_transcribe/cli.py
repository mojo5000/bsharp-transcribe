"""The `bsharp-transcribe` command line: a click group that auto-registers subcommands.

Every module in `bsharp_transcribe.commands` that exposes a `command` (or a `commands` tuple,
for a pair such as install and uninstall) is added to the group, so a new subcommand is a new
file and needs no edit here. Nothing here imports torch.
"""

import importlib
import pkgutil

import click

from bsharp_transcribe import commands


@click.group()
@click.version_option(package_name="bsharp-transcribe", message="%(version)s")
def main() -> None:
    """Turn a recording of a piano piece into MIDI."""


def _register_commands() -> None:
    for info in pkgutil.iter_modules(commands.__path__):
        module = importlib.import_module(f"{commands.__name__}.{info.name}")
        found = getattr(module, "commands", None) or (getattr(module, "command", None),)
        for command in found:
            if isinstance(command, click.Command):
                main.add_command(command)


_register_commands()
