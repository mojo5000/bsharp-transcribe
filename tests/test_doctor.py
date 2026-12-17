# SPDX-License-Identifier: Apache-2.0
import json
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest
from click.testing import CliRunner

from bsharp_transcribe import doctor
from bsharp_transcribe.cli import main
from bsharp_transcribe.commands import doctor as doctor_command
from bsharp_transcribe.doctor import INSTALL, Probes, Status


def _module(name: str, **attrs) -> ModuleType:
    module = ModuleType(name)
    for key, value in attrs.items():
        setattr(module, key, value)
    return module


def _torch(mps: bool = False, cuda: bool = False) -> ModuleType:
    return _module(
        "torch",
        __version__="2.12.1",
        backends=SimpleNamespace(mps=SimpleNamespace(is_available=lambda: mps)),
        cuda=SimpleNamespace(is_available=lambda: cuda, get_device_name=lambda i: "RTX 4090"),
    )


class Machine:
    """A healthy machine; tests break one part of it at a time."""

    def __init__(self, tmp_path: Path) -> None:
        package = tmp_path / "transkun"
        (package / "pretrained").mkdir(parents=True)
        (package / "__init__.py").write_text("")
        (package / "pretrained" / "2.0.pt").write_bytes(b"\0" * 2 * 1024**2)
        (package / "pretrained" / "2.0.conf").write_text("[Model]\n")
        self.pretrained = package / "pretrained"
        self.modules: dict[str, ModuleType] = {
            "transkun": _module("transkun", __file__=str(package / "__init__.py")),
            "pkg_resources": _module("pkg_resources"),
            "torch": _torch(mps=True),
            "soundfile": _module(
                "soundfile",
                available_formats=lambda: dict.fromkeys(doctor.SOUNDFILE_FORMATS, "x"),
            ),
            "av": _module("av", __version__="19.0.2"),
        }
        self.versions = {"transkun": "2.0.1", "setuptools": "75.8.0"}
        self.python = (3, 12, 9)
        self.ffmpeg: str | None = "/opt/homebrew/bin/ffmpeg"
        self.ffmpeg_version: str | Exception = "ffmpeg version 9.1 Copyright (c) 2000-2026"
        self.memory: int | None = 16 * 1024**3
        self.system = "Darwin"
        self.imported: list[str] = []

    def import_module(self, name: str) -> ModuleType:
        self.imported.append(name)
        if name not in self.modules:
            raise ModuleNotFoundError(f"No module named '{name}'")
        return self.modules[name]

    def probes(self) -> Probes:
        return Probes(
            python_version=lambda: self.python,
            import_module=self.import_module,
            version=self.versions.get,
            which=lambda cmd: self.ffmpeg if cmd == "ffmpeg" else None,
            program_version=self.program_version,
            available_memory=lambda: self.memory,
            system=lambda: self.system,
        )

    def program_version(self, path: str) -> str:
        if isinstance(self.ffmpeg_version, Exception):
            raise self.ffmpeg_version
        return self.ffmpeg_version

    def checks(self) -> dict[str, doctor.Check]:
        return {check.name: check for check in doctor.run_checks(self.probes())}


@pytest.fixture
def machine(tmp_path, monkeypatch) -> Machine:
    machine = Machine(tmp_path)
    monkeypatch.setattr(doctor_command, "make_probes", machine.probes)
    return machine


def test_healthy_machine_is_all_ok(machine):
    checks = machine.checks()
    assert list(checks) == [
        "Python",
        "Transkun",
        "Checkpoint 2.0",
        "setuptools",
        "torch",
        "Devices",
        "soundfile",
        "PyAV",
        "ffmpeg",
        "Memory",
    ]
    assert {check.status for check in checks.values()} == {Status.OK}
    assert all(check.fix == "" for check in checks.values())
    assert checks["Transkun"].detail == "2.0.1"
    assert str(machine.pretrained / "2.0.pt") in checks["Checkpoint 2.0"].detail
    assert checks["Devices"].detail == "cpu, mps; --device auto uses cpu"


def test_all_ok_exits_0_and_prints_the_table(machine):
    result = CliRunner().invoke(main, ["doctor"])
    assert result.exit_code == 0, result.output
    for name in ("Python", "Transkun", "Checkpoint 2.0", "Devices", "ffmpeg", "All good"):
        assert name in result.output


def test_transkun_missing_fails_with_install_fix_and_exits_3(machine):
    del machine.modules["transkun"]
    checks = machine.checks()
    assert checks["Transkun"].status is Status.FAIL
    assert checks["Transkun"].fix.startswith("uv tool install ")
    assert checks["Checkpoint 2.0"].status is Status.FAIL

    result = CliRunner().invoke(main, ["doctor"])
    assert result.exit_code == 3
    assert "fail" in result.output
    assert "uv tool install" in result.output


def test_json_lists_the_same_checks(machine):
    del machine.modules["transkun"]
    result = CliRunner().invoke(main, ["doctor", "--json"])
    assert result.exit_code == 3
    body = json.loads(result.stdout)
    assert body["v"] == 1
    assert [c["name"] for c in body["checks"]] == list(machine.checks())
    assert all(set(c) == {"name", "status", "detail", "fix"} for c in body["checks"])
    transkun = next(c for c in body["checks"] if c["name"] == "Transkun")
    assert transkun["status"] == "fail"
    assert transkun["fix"] == INSTALL


def test_json_all_ok_exits_0(machine):
    result = CliRunner().invoke(main, ["doctor", "--json"])
    assert result.exit_code == 0
    assert {c["status"] for c in json.loads(result.stdout)["checks"]} == {"ok"}


@pytest.mark.parametrize(
    ("system", "hint"),
    [
        ("Darwin", "brew install ffmpeg"),
        ("Linux", "sudo apt install ffmpeg"),
        ("Windows", "winget install Gyan.FFmpeg"),
    ],
)
def test_ffmpeg_missing_is_info_with_per_os_hint(machine, system, hint):
    machine.ffmpeg = None
    machine.system = system
    check = machine.checks()["ffmpeg"]
    assert check.status is Status.INFO
    assert check.fix == hint


def test_ffmpeg_missing_does_not_fail_the_run(machine):
    machine.ffmpeg = None
    result = CliRunner().invoke(main, ["doctor"])
    assert result.exit_code == 0


def test_ffmpeg_shows_its_path_and_version(machine):
    check = machine.checks()["ffmpeg"]
    assert check.status is Status.OK
    assert check.detail == "/opt/homebrew/bin/ffmpeg, 9.1 (optional fallback decoder)"


@pytest.mark.parametrize(
    ("system", "hint"),
    [
        ("Darwin", "brew upgrade ffmpeg (or brew reinstall ffmpeg)"),
        ("Linux", "sudo apt install --reinstall ffmpeg"),
        ("Windows", "winget upgrade Gyan.FFmpeg"),
    ],
)
def test_ffmpeg_that_wont_run_warns_with_the_reason(machine, system, hint):
    # What a Homebrew ffmpeg does once a library it links is upgraded from under it.
    machine.ffmpeg_version = RuntimeError(
        "dyld[42136]: Library not loaded: /opt/homebrew/opt/jpeg-xl/lib/libjxl.0.11.dylib"
    )
    machine.system = system
    check = machine.checks()["ffmpeg"]
    assert check.status is Status.WARN
    assert "won't run" in check.detail
    assert "libjxl.0.11.dylib" in check.detail
    assert check.fix == hint
    assert CliRunner().invoke(main, ["doctor"]).exit_code == 0


@pytest.mark.skipif(sys.platform == "win32", reason="runs a shell script as the program")
@pytest.mark.parametrize(
    ("script", "outcome"),
    [
        ("echo 'ffmpeg version 9.1 Copyright'", "ffmpeg version 9.1 Copyright"),
        ("echo 'Library not loaded: libjxl' >&2; exit 134", "Library not loaded: libjxl"),
        ("exit 3", "exited with 3"),
    ],
)
def test_program_version_runs_the_program(tmp_path, script, outcome):
    program = tmp_path / "ffmpeg"
    program.write_text(f"#!/bin/sh\n{script}\n")
    program.chmod(0o755)
    if outcome.startswith("ffmpeg"):
        assert doctor.program_version(str(program)) == outcome
    else:
        with pytest.raises(RuntimeError, match=outcome):
            doctor.program_version(str(program))


def test_program_version_of_a_program_that_cant_start(tmp_path):
    with pytest.raises(RuntimeError):
        doctor.program_version(str(tmp_path / "missing"))


def test_pyav_missing_warns_and_does_not_fail(machine):
    del machine.modules["av"]
    check = machine.checks()["PyAV"]
    assert check.status is Status.WARN
    assert check.fix == INSTALL
    assert CliRunner().invoke(main, ["doctor"]).exit_code == 0


def test_wrong_python_fails(machine):
    machine.python = (3, 13, 1)
    check = machine.checks()["Python"]
    assert check.status is Status.FAIL
    assert "--python 3.12" in check.fix


def test_missing_checkpoint_file_fails(machine):
    (machine.pretrained / "2.0.conf").unlink()
    check = machine.checks()["Checkpoint 2.0"]
    assert check.status is Status.FAIL
    assert "2.0.conf" in check.detail
    assert check.fix == INSTALL


def test_setuptools_without_pkg_resources_fails(machine):
    del machine.modules["pkg_resources"]
    machine.versions["setuptools"] = "81.0.0"
    check = machine.checks()["setuptools"]
    assert check.status is Status.FAIL
    assert "81.0.0" in check.detail
    assert "<81" in check.detail


def test_torch_missing_fails_torch_and_devices(machine):
    del machine.modules["torch"]
    checks = machine.checks()
    assert checks["torch"].status is Status.FAIL
    assert checks["Devices"].status is Status.FAIL


def test_cuda_is_listed_and_picked_by_auto(machine):
    machine.modules["torch"] = _torch(cuda=True)
    assert machine.checks()["Devices"].detail == "cpu, cuda (RTX 4090); --device auto uses cuda"


def test_soundfile_without_mp3_warns(machine):
    machine.modules["soundfile"].available_formats = lambda: {"WAV": "", "FLAC": ""}
    check = machine.checks()["soundfile"]
    assert check.status is Status.WARN
    assert "MP3" in check.detail


def test_low_memory_warns(machine):
    machine.memory = 2 * 1024**3
    check = machine.checks()["Memory"]
    assert check.status is Status.WARN
    assert "2.0 GB" in check.detail


def test_unknown_memory_is_info(machine):
    machine.memory = None
    assert machine.checks()["Memory"].status is Status.INFO


def test_checks_never_load_the_weights(machine):
    # The fake torch has no `load`, so a check that loaded the checkpoint would raise.
    machine.checks()
    assert "moduleconf" not in machine.imported
    assert machine.imported.count("torch") == 1


def test_darwin_available_memory_parses_vm_stat(monkeypatch):
    out = (
        "Mach Virtual Memory Statistics: (page size of 16384 bytes)\n"
        "Pages free:                               10000.\n"
        "Pages active:                             50000.\n"
        "Pages inactive:                           20000.\n"
        "Pages speculative:                         1000.\n"
    )
    monkeypatch.setattr(
        doctor.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout=out, returncode=0)
    )
    assert doctor._darwin_available_memory() == 31000 * 16384
