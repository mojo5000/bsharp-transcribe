# SPDX-License-Identifier: Apache-2.0
"""What differs between macOS, Linux and Windows: for now, opening a file in an app.

`open_file` hands a path to the OS: `open [-a APP]` on macOS, `xdg-open` on Linux (and other
Unix-likes), `os.startfile` on Windows. Only macOS can name the app; elsewhere `app` is
ignored with a warning. Nothing here imports torch.
"""

import os
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

OPEN_TIMEOUT_SECONDS = 30


class OpenError(Exception):
    """The OS could not open a file. Callers report it as a warning, never a failed run."""


def _stderr(message: str) -> None:
    print(message, file=sys.stderr)


def open_command(path: Path, app: str | None = None, platform: str = sys.platform) -> list[str]:
    """The command that opens `path` on a Unix-like `platform` (not Windows, which has no
    command: it uses `os.startfile`)."""
    if platform == "darwin":
        return ["open", "-a", app, str(path)] if app else ["open", str(path)]
    return ["xdg-open", str(path)]


def open_file(
    path: Path,
    app: str | None = None,
    *,
    platform: str = sys.platform,
    warn: Callable[[str], None] = _stderr,
) -> None:
    """Open `path` with the OS default app, or on macOS with the app named `app`.

    Elsewhere `app` is ignored and `warn` is told so. Raises `OpenError` if the OS can't
    open the file (no opener installed, an unknown app, the opener failing).
    """
    if app and platform != "darwin":
        warn(f"--app {app} only works on macOS; using the default app instead.")
        app = None
    if platform == "win32":
        try:
            os.startfile(path)  # type: ignore[attr-defined]  # Windows only
        except OSError as exc:
            raise OpenError(f"Could not open {path}: {exc}") from exc
        return

    command = open_command(path, app, platform)
    try:
        subprocess.run(
            command, check=True, capture_output=True, text=True, timeout=OPEN_TIMEOUT_SECONDS
        )
    except subprocess.CalledProcessError as exc:
        reason = (exc.stderr or "").strip() or f"{command[0]} exited with {exc.returncode}"
        raise OpenError(f"Could not open {path}: {reason}") from exc
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise OpenError(f"Could not open {path}: {exc}") from exc
