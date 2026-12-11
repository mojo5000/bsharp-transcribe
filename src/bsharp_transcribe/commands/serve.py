# SPDX-License-Identifier: Apache-2.0
"""`bsharp-transcribe serve`: a long-lived worker speaking protocol v1 on stdin and stdout.

The worker itself lives in `bsharp_transcribe.serve`; this module wires it to the process's
streams. stdout carries protocol lines only, so anything a library prints goes to stderr.
"""

import contextlib
import sys

import click

from bsharp_transcribe.engine import Engine, TranskunEngine
from bsharp_transcribe.events import DEVICES
from bsharp_transcribe.serve import Worker


def make_engine() -> Engine:
    """The engine the worker keeps across jobs; tests replace it with a fake."""
    return TranskunEngine()


@click.command("serve")
@click.option(
    "--device",
    type=click.Choice(DEVICES),
    default="auto",
    show_default=True,
    help="Where to run the model when a job doesn't say.",
)
def command(device: str) -> None:
    """Read protocol v1 requests on stdin and write each job's events on stdout."""
    stdout = sys.stdout
    with contextlib.redirect_stdout(sys.stderr):
        code = Worker(sys.stdin, stdout, make_engine, device=device).serve()
    sys.exit(code)
