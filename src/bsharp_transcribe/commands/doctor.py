# SPDX-License-Identifier: Apache-2.0
"""`bsharp-transcribe doctor`: check the install and say how to fix what's wrong.

Prints a table of the checks in `bsharp_transcribe.doctor`, or with `--json` one object,
`{"v": 1, "checks": [{name, status, detail, fix}]}`. Exits 0 when nothing failed and 3
(environment error, docs/protocol.md) otherwise; warn and info never fail the run.
"""

import contextlib
import json
import sys

import click
from rich.console import Console
from rich.table import Table
from rich.text import Text

from bsharp_transcribe import doctor
from bsharp_transcribe.errors import ExitCode
from bsharp_transcribe.events import PROTOCOL_VERSION

STYLES = {
    doctor.Status.OK: "green",
    doctor.Status.INFO: "blue",
    doctor.Status.WARN: "yellow",
    doctor.Status.FAIL: "bold red",
}


def make_probes() -> doctor.Probes:
    """The probes a CLI run uses; tests replace them with fakes."""
    return doctor.Probes()


@click.command("doctor")
@click.option("--json", "as_json", is_flag=True, help="Print the checks as one JSON object.")
def command(as_json: bool) -> None:
    """Check the install: Python, Transkun and its checkpoint, devices and decoders."""
    # With --json, anything a library prints goes to stderr so stdout stays one JSON object.
    quiet = contextlib.redirect_stdout(sys.stderr) if as_json else contextlib.nullcontext()
    with quiet:
        checks = doctor.run_checks(make_probes())

    if as_json:
        body = {"v": PROTOCOL_VERSION, "checks": [check.to_json() for check in checks]}
        click.echo(json.dumps(body, separators=(",", ":")))
    else:
        render(checks, Console(highlight=False))
    sys.exit(int(ExitCode.ENVIRONMENT if doctor.failed(checks) else ExitCode.OK))


def render(checks: list[doctor.Check], console: Console) -> None:
    table = Table(box=None, pad_edge=False, header_style="bold")
    table.add_column("Check", no_wrap=True)
    table.add_column("Status", no_wrap=True)
    table.add_column("Detail", overflow="fold")
    table.add_column("Fix", overflow="fold")
    for check in checks:
        table.add_row(
            check.name,
            Text(str(check.status), style=STYLES[check.status]),
            check.detail,
            Text(check.fix, style="cyan"),
        )
    console.print(table)

    counts = {status: sum(c.status is status for c in checks) for status in doctor.Status}
    if counts[doctor.Status.FAIL]:
        summary = f"{counts[doctor.Status.FAIL]} failed, {counts[doctor.Status.WARN]} warnings"
        console.print(Text(summary, style="bold red"))
    elif counts[doctor.Status.WARN]:
        console.print(Text(f"OK, with {counts[doctor.Status.WARN]} warnings", style="yellow"))
    else:
        console.print(Text("All good", style="bold green"))
