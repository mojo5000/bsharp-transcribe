# SPDX-License-Identifier: Apache-2.0
import subprocess
from pathlib import Path

import pytest

from bsharp_transcribe import platform
from bsharp_transcribe.platform import OpenError, open_file

MIDI = Path("/music/take.transkun.mid")


@pytest.fixture
def calls(monkeypatch) -> list[list[str]]:
    """Every command `open_file` runs; none of them really runs."""
    seen: list[list[str]] = []

    def fake_run(command, **kwargs):
        assert kwargs["check"] is True
        seen.append(command)
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(platform.subprocess, "run", fake_run)
    return seen


@pytest.fixture
def started(monkeypatch) -> list[Path]:
    seen: list[Path] = []
    monkeypatch.setattr(platform.os, "startfile", seen.append, raising=False)
    return seen


def test_macos_opens_with_the_default_app(calls):
    open_file(MIDI, platform="darwin")
    assert calls == [["open", str(MIDI)]]


def test_macos_opens_in_a_named_app(calls):
    warnings: list[str] = []
    open_file(MIDI, "bsharp", platform="darwin", warn=warnings.append)
    assert calls == [["open", "-a", "bsharp", str(MIDI)]]
    assert warnings == []


def test_linux_uses_xdg_open(calls):
    open_file(MIDI, platform="linux")
    assert calls == [["xdg-open", str(MIDI)]]


def test_linux_ignores_app_with_a_warning(calls):
    warnings: list[str] = []
    open_file(MIDI, "bsharp", platform="linux", warn=warnings.append)
    assert calls == [["xdg-open", str(MIDI)]]
    assert len(warnings) == 1
    assert "--app bsharp" in warnings[0] and "macOS" in warnings[0]


def test_windows_uses_startfile(calls, started):
    open_file(MIDI, platform="win32")
    assert started == [MIDI]
    assert calls == []


def test_windows_ignores_app_with_a_warning(calls, started):
    warnings: list[str] = []
    open_file(MIDI, "bsharp", platform="win32", warn=warnings.append)
    assert started == [MIDI]
    assert len(warnings) == 1


def test_a_failing_opener_raises_open_error_with_its_message(monkeypatch):
    def fake_run(command, **kwargs):
        raise subprocess.CalledProcessError(
            1, command, "", "Unable to find application named 'nope'\n"
        )

    monkeypatch.setattr(platform.subprocess, "run", fake_run)
    with pytest.raises(OpenError, match="Unable to find application named 'nope'"):
        open_file(MIDI, "nope", platform="darwin")


@pytest.mark.parametrize(
    "error", [FileNotFoundError("xdg-open"), subprocess.TimeoutExpired("xdg-open", 30)]
)
def test_a_missing_or_stuck_opener_raises_open_error(monkeypatch, error):
    def fake_run(command, **kwargs):
        raise error

    monkeypatch.setattr(platform.subprocess, "run", fake_run)
    with pytest.raises(OpenError, match="Could not open"):
        open_file(MIDI, platform="linux")


def test_windows_failure_raises_open_error(monkeypatch):
    def fail(path):
        raise OSError("no association")

    monkeypatch.setattr(platform.os, "startfile", fail, raising=False)
    with pytest.raises(OpenError, match="no association"):
        open_file(MIDI, platform="win32")
