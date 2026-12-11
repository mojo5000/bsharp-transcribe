# SPDX-License-Identifier: Apache-2.0
import os
import plistlib
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from click.testing import CliRunner

from bsharp_transcribe import quick_action
from bsharp_transcribe.cli import main

on_macos = pytest.mark.skipif(sys.platform != "darwin", reason="runs macOS's zsh and plutil")


@pytest.fixture
def home(tmp_path, monkeypatch) -> Path:
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    # Path.home() reads USERPROFILE on Windows, not HOME.
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setattr(sys, "platform", "darwin")
    return home


@pytest.fixture
def pbs(monkeypatch) -> list[list[str]]:
    """Records calls to pbs instead of making them."""
    calls: list[list[str]] = []
    monkeypatch.setattr(quick_action, "PBS", Path(sys.executable))
    monkeypatch.setattr(quick_action.subprocess, "run", lambda args, **kwargs: calls.append(args))
    return calls


@pytest.fixture
def cli(tmp_path, monkeypatch) -> Path:
    path = tmp_path / "my tools" / "bsharp-transcribe"
    path.parent.mkdir()
    path.write_text("#!/bin/sh\n")
    path.chmod(0o755)
    monkeypatch.setattr(quick_action, "find_cli", lambda: path)
    return path


def invoke(*args: str):
    return CliRunner().invoke(main, list(args))


def script(bundle: Path) -> str:
    workflow = plistlib.loads((bundle / "Contents" / "document.wflow").read_bytes())
    [step] = workflow["actions"]
    return step["action"]["ActionParameters"]["COMMAND_STRING"]


def test_the_shipped_bundle_is_a_finder_quick_action_for_audio_and_movies():
    bundle = quick_action.resources.files(quick_action) / quick_action.BUNDLE
    info = plistlib.loads((bundle / "Contents" / "Info.plist").read_bytes())
    [service] = info["NSServices"]
    assert service["NSMenuItem"]["default"] == "Transcribe to MIDI"
    assert service["NSMessage"] == "runWorkflowAsService"
    assert service["NSRequiredContext"]["NSApplicationIdentifier"] == "com.apple.finder"
    assert service["NSSendFileTypes"] == ["public.audio", "public.movie"]

    workflow = plistlib.loads((bundle / "Contents" / "document.wflow").read_bytes())
    [step] = workflow["actions"]
    parameters = step["action"]["ActionParameters"]
    assert parameters["shell"] == "/bin/zsh"
    assert parameters["inputMethod"] == 1  # the selected files arrive as "$@"
    assert quick_action.CLI_PLACEHOLDER in parameters["COMMAND_STRING"]
    assert workflow["workflowMetaData"]["workflowTypeIdentifier"] == (
        "com.apple.Automator.servicesMenu"
    )


def test_install_writes_the_bundle_with_the_cli_path_substituted(home, pbs, cli):
    result = invoke("install-quick-action")

    assert result.exit_code == 0, result.output
    bundle = home / "Library" / "Services" / "Transcribe to MIDI.workflow"
    assert f"Installed {bundle}" in result.output
    assert str(cli) in result.output
    assert (bundle / "Contents" / "Info.plist").is_file()
    command = script(bundle)
    assert quick_action.CLI_PLACEHOLDER not in command
    assert f"cli='{cli}'" in command  # quoted: the path has a space
    assert '"$cli" transcribe --json -- "$@"' in command
    assert pbs == [[sys.executable, "-update"]]


def test_install_replaces_an_earlier_copy(home, pbs, cli):
    stale = home / "Library" / "Services" / "Transcribe to MIDI.workflow" / "Contents"
    stale.mkdir(parents=True)
    (stale / "leftover").write_text("old")

    assert invoke("install-quick-action").exit_code == 0

    assert not (stale / "leftover").exists()
    assert f"cli='{cli}'" in script(stale.parent)


def test_install_without_a_cli_to_point_at_exits_3(home, pbs, monkeypatch):
    monkeypatch.setattr(quick_action, "find_cli", lambda: None)

    result = invoke("install-quick-action")

    assert result.exit_code == 3
    assert "uv tool install" in result.stderr
    assert not (home / "Library" / "Services").exists()


def test_uninstall_removes_the_bundle(home, pbs, cli):
    invoke("install-quick-action")
    pbs.clear()

    result = invoke("uninstall-quick-action")

    assert result.exit_code == 0
    assert "Removed" in result.output
    assert not quick_action.installed_path().exists()
    assert pbs == [[sys.executable, "-update"]]


def test_uninstall_when_not_installed_says_so(home, pbs):
    result = invoke("uninstall-quick-action")

    assert result.exit_code == 0
    assert "isn't installed" in result.output
    assert pbs == []


@pytest.mark.parametrize("command", ["install-quick-action", "uninstall-quick-action"])
def test_off_macos_the_commands_exit_2(home, pbs, cli, monkeypatch, command):
    monkeypatch.setattr(sys, "platform", "linux")

    result = invoke(command)

    assert result.exit_code == 2
    assert "macOS" in result.stderr
    assert not (home / "Library").exists()
    assert pbs == []


def test_find_cli_prefers_the_script_beside_this_python(tmp_path, monkeypatch):
    bin_dir = tmp_path / "venv" / "bin"
    bin_dir.mkdir(parents=True)
    (bin_dir / "bsharp-transcribe").write_text("")
    monkeypatch.setattr(sys, "executable", str(bin_dir / "python"))

    assert quick_action.find_cli() == bin_dir / "bsharp-transcribe"


@pytest.mark.skipif(
    sys.platform == "win32", reason="which needs a PATHEXT extension; Quick Actions are macOS-only"
)
def test_find_cli_falls_back_to_path(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "executable", str(tmp_path / "python"))
    on_path = tmp_path / "bin"
    on_path.mkdir()
    (on_path / "bsharp-transcribe").write_text("")
    (on_path / "bsharp-transcribe").chmod(0o755)
    monkeypatch.setenv("PATH", str(on_path))

    assert quick_action.find_cli() == on_path / "bsharp-transcribe"

    monkeypatch.setenv("PATH", str(tmp_path / "nowhere"))
    assert quick_action.find_cli() is None


def run_script(tmp_path: Path, cli_body: str) -> str:
    """Run the installed script with a fake CLI and a fake osascript; return what it notified."""
    cli = tmp_path / "bsharp-transcribe"
    cli.write_text("#!/bin/sh\n" + cli_body)
    cli.chmod(0o755)
    notified = tmp_path / "notified"
    osascript = tmp_path / "osascript"
    osascript.write_text(f'#!/bin/sh\nfor a; do last="$a"; done; printf %s "$last" > {notified}\n')
    osascript.chmod(0o755)
    body = script(quick_action.install(cli)).replace("/usr/bin/osascript", str(osascript))
    zsh = shutil.which("zsh") or "/bin/zsh"
    env = {"PATH": "/usr/bin:/bin", "HOME": os.environ["HOME"]}
    subprocess.run([zsh, "-c", body, "zsh", "/music/a.wav"], check=True, env=env)
    return notified.read_text()


@on_macos
def test_the_script_notifies_the_counts_from_run_finished(home, tmp_path, monkeypatch):
    monkeypatch.setattr(quick_action, "PBS", tmp_path / "no-pbs")
    finished = '{"v":1,"event":"run_finished","id":null,"succeeded":2,"skipped":1,"failed":0}'
    body = f'echo \'{{"v":1,"event":"run_started"}}\'\necho \'{finished}\'\nexit 0\n'

    assert run_script(tmp_path, body) == "2 transcribed, 1 skipped, 0 failed"


@on_macos
def test_the_script_notifies_stderr_when_the_run_never_finishes(home, tmp_path, monkeypatch):
    monkeypatch.setattr(quick_action, "PBS", tmp_path / "no-pbs")
    body = "echo 'warming up' >&2\necho 'No audio decoder found.' >&2\nexit 3\n"

    assert run_script(tmp_path, body) == "Transcription failed: No audio decoder found."
