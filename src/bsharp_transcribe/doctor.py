# SPDX-License-Identifier: Apache-2.0
"""The environment checks behind `bsharp-transcribe doctor`.

Each check returns a `Check`: ok, info, warn or fail, with what it found and how to fix it.
The checks never load the model weights: the checkpoint is checked by its files, and Transkun
by importing it. Everything that touches the machine goes through `Probes`, so tests can
replace it. torch is imported inside a check, never at module level.
"""

import contextlib
import ctypes
import importlib
import importlib.metadata
import platform
import re
import shutil
import subprocess
import sys
import warnings
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from types import ModuleType
from typing import Any

from bsharp_transcribe.engine import TranskunEngine

SOURCE = "git+https://github.com/mojo5000/bsharp-transcribe"
INSTALL = f"uv tool install --reinstall {SOURCE}"
"""Reinstalls the tool with its locked dependencies; the fix for any missing package."""

PYTHON = (3, 12)
MIN_MEMORY = 4 * 1024**3
SOUNDFILE_FORMATS = ("WAV", "AIFF", "FLAC", "OGG", "MP3")
FFMPEG_HINTS = {
    "Darwin": "brew install ffmpeg",
    "Linux": "sudo apt install ffmpeg",
    "Windows": "winget install Gyan.FFmpeg",
}
FFMPEG_REPAIR_HINTS = {
    "Darwin": "brew upgrade ffmpeg (or brew reinstall ffmpeg)",
    "Linux": "sudo apt install --reinstall ffmpeg",
    "Windows": "winget upgrade Gyan.FFmpeg",
}


class Status(StrEnum):
    OK = "ok"
    INFO = "info"
    WARN = "warn"
    FAIL = "fail"


@dataclass(frozen=True)
class Check:
    """One check's result; `fix` is empty when there is nothing to do."""

    name: str
    status: Status
    detail: str
    fix: str = ""

    def to_json(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "status": str(self.status),
            "detail": self.detail,
            "fix": self.fix,
        }


def _import(name: str) -> ModuleType:
    # pkg_resources warns that it is deprecated each time it is imported.
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return importlib.import_module(name)


def _python_version() -> tuple[int, ...]:
    return tuple(sys.version_info[:3])


def _version(dist: str) -> str | None:
    try:
        return importlib.metadata.version(dist)
    except importlib.metadata.PackageNotFoundError:
        return None


def program_version(path: str) -> str:
    """The first line `path -version` prints. Raises RuntimeError if the program won't run,
    with the first line it printed to stderr (a missing library, say)."""
    try:
        result = subprocess.run(
            [path, "-version"], capture_output=True, text=True, timeout=10, check=False
        )
    except subprocess.TimeoutExpired:
        raise RuntimeError("didn't answer `-version` within 10 s") from None
    except OSError as exc:
        raise RuntimeError(exc.strerror or str(exc)) from None
    if result.returncode != 0:
        first_line = next(iter(result.stderr.strip().splitlines()), "")
        raise RuntimeError(first_line or f"exited with {result.returncode}")
    return next(iter(result.stdout.strip().splitlines()), "")


def available_memory() -> int | None:
    """Bytes of memory the system could give a new process now, or None if unknown."""
    system = platform.system()
    with contextlib.suppress(Exception):
        if system == "Darwin":
            return _darwin_available_memory()
        if system == "Linux":
            return _linux_available_memory()
        if system == "Windows":
            return _windows_available_memory()
    return None


def _darwin_available_memory() -> int | None:
    out = subprocess.run(["vm_stat"], capture_output=True, text=True, timeout=2, check=True).stdout
    page = re.search(r"page size of (\d+) bytes", out)
    if page is None:
        return None
    pages = dict(re.findall(r"^Pages (\w+):\s+(\d+)\.", out, re.MULTILINE))
    free = sum(int(pages.get(kind, 0)) for kind in ("free", "inactive", "speculative"))
    return free * int(page.group(1))


def _linux_available_memory() -> int | None:
    for line in Path("/proc/meminfo").read_text().splitlines():
        if line.startswith("MemAvailable:"):
            return int(line.split()[1]) * 1024
    return None


def _windows_available_memory() -> int | None:
    class MemoryStatus(ctypes.Structure):
        _fields_ = [
            ("dwLength", ctypes.c_ulong),
            ("dwMemoryLoad", ctypes.c_ulong),
            ("ullTotalPhys", ctypes.c_ulonglong),
            ("ullAvailPhys", ctypes.c_ulonglong),
            ("ullTotalPageFile", ctypes.c_ulonglong),
            ("ullAvailPageFile", ctypes.c_ulonglong),
            ("ullTotalVirtual", ctypes.c_ulonglong),
            ("ullAvailVirtual", ctypes.c_ulonglong),
            ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
        ]

    status = MemoryStatus()
    status.dwLength = ctypes.sizeof(MemoryStatus)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):  # type: ignore[attr-defined]
        return None
    return int(status.ullAvailPhys)


@dataclass
class Probes:
    """How the checks see the machine. Every field defaults to the real thing."""

    python_version: Callable[[], tuple[int, ...]] = _python_version
    import_module: Callable[[str], ModuleType] = _import
    version: Callable[[str], str | None] = _version
    which: Callable[[str], str | None] = shutil.which
    program_version: Callable[[str], str] = program_version
    available_memory: Callable[[], int | None] = available_memory
    system: Callable[[], str] = platform.system


def run_checks(probes: Probes | None = None) -> list[Check]:
    """Every check, in the order the table shows them."""
    probes = probes or Probes()
    transkun = _try_import(probes, "transkun")
    torch = _try_import(probes, "torch")
    return [
        check_python(probes),
        check_transkun(probes, transkun),
        check_checkpoint(transkun),
        check_setuptools(probes),
        check_torch(probes, torch),
        check_devices(torch),
        check_soundfile(probes),
        check_pyav(probes),
        check_ffmpeg(probes),
        check_memory(probes),
    ]


def failed(checks: list[Check]) -> bool:
    return any(check.status is Status.FAIL for check in checks)


def _try_import(probes: Probes, name: str) -> ModuleType | ImportError:
    try:
        return probes.import_module(name)
    except ImportError as exc:
        return exc


def _missing(name: str, exc: ImportError) -> str:
    return f"{name} does not import: {str(exc).strip() or type(exc).__name__}"


def check_python(probes: Probes) -> Check:
    found = probes.python_version()
    shown = ".".join(str(part) for part in found)
    if tuple(found[:2]) == PYTHON:
        return Check("Python", Status.OK, shown)
    wanted = ".".join(str(part) for part in PYTHON)
    return Check(
        "Python",
        Status.FAIL,
        f"{shown}; Transkun needs {wanted}",
        f"uv tool install --python {wanted} --reinstall {SOURCE}",
    )


def check_transkun(probes: Probes, transkun: ModuleType | ImportError) -> Check:
    if isinstance(transkun, ImportError):
        return Check("Transkun", Status.FAIL, _missing("transkun", transkun), INSTALL)
    return Check("Transkun", Status.OK, probes.version("transkun") or "version unknown")


def check_checkpoint(transkun: ModuleType | ImportError) -> Check:
    name = f"Checkpoint {TranskunEngine.CHECKPOINT}"
    if isinstance(transkun, ImportError) or not getattr(transkun, "__file__", None):
        return Check(name, Status.FAIL, "transkun is not installed", INSTALL)
    pretrained = Path(transkun.__file__).parent / "pretrained"
    files = [pretrained / f"{TranskunEngine.CHECKPOINT}.{ext}" for ext in ("pt", "conf")]
    missing = [path.name for path in files if not path.is_file()]
    if missing:
        return Check(name, Status.FAIL, f"missing {', '.join(missing)} in {pretrained}", INSTALL)
    size = files[0].stat().st_size / 1024**2
    return Check(name, Status.OK, f"{files[0]} ({size:.0f} MB)")


def check_setuptools(probes: Probes) -> Check:
    version = probes.version("setuptools")
    try:
        probes.import_module("pkg_resources")
    except ImportError:
        found = f"setuptools {version}" if version else "setuptools is not installed, so it"
        return Check(
            "setuptools",
            Status.FAIL,
            f"{found} has no pkg_resources, which Transkun imports (needs setuptools<81)",
            INSTALL,
        )
    return Check("setuptools", Status.OK, f"{version or 'version unknown'} (pkg_resources imports)")


def check_torch(probes: Probes, torch: ModuleType | ImportError) -> Check:
    if isinstance(torch, ImportError):
        return Check("torch", Status.FAIL, _missing("torch", torch), INSTALL)
    version = getattr(torch, "__version__", None) or probes.version("torch") or "version unknown"
    return Check("torch", Status.OK, str(version))


def check_devices(torch: ModuleType | ImportError) -> Check:
    if isinstance(torch, ImportError):
        return Check("Devices", Status.FAIL, "torch is not installed", INSTALL)
    devices = ["cpu"]
    mps = getattr(torch.backends, "mps", None)
    if mps is not None and mps.is_available():
        devices.append("mps")
    if torch.cuda.is_available():
        devices.append(f"cuda ({torch.cuda.get_device_name(0)})")
    auto = "cuda" if torch.cuda.is_available() else "cpu"
    return Check("Devices", Status.OK, f"{', '.join(devices)}; --device auto uses {auto}")


def check_soundfile(probes: Probes) -> Check:
    try:
        soundfile = probes.import_module("soundfile")
    except (ImportError, OSError) as exc:
        detail = f"soundfile does not import: {str(exc).strip() or type(exc).__name__}"
        return Check("soundfile", Status.FAIL, detail, INSTALL)
    formats = set(soundfile.available_formats())
    found = [fmt for fmt in SOUNDFILE_FORMATS if fmt in formats]
    missing = [fmt for fmt in SOUNDFILE_FORMATS if fmt not in formats]
    if missing:
        return Check(
            "soundfile",
            Status.WARN,
            f"reads {', '.join(found) or 'nothing'}; not {', '.join(missing)} (PyAV will try)",
            INSTALL,
        )
    return Check("soundfile", Status.OK, f"reads {', '.join(found)}")


def check_pyav(probes: Probes) -> Check:
    try:
        av = probes.import_module("av")
    except (ImportError, OSError) as exc:
        detail = f"PyAV does not import ({str(exc).strip() or type(exc).__name__}): no m4a/AAC"
        return Check("PyAV", Status.WARN, detail, INSTALL)
    version = getattr(av, "__version__", None) or probes.version("av") or "version unknown"
    return Check("PyAV", Status.OK, f"{version} (m4a/AAC and more)")


def check_ffmpeg(probes: Probes) -> Check:
    """On PATH is not enough: an ffmpeg whose libraries were upgraded from under it is found
    but won't start, and the run would only find out on a file that needs it."""
    path = probes.which("ffmpeg")
    if not path:
        hint = FFMPEG_HINTS.get(probes.system(), "install ffmpeg and put it on PATH")
        return Check(
            "ffmpeg", Status.INFO, "not on PATH; optional, only a last-resort decoder", hint
        )
    try:
        version = probes.program_version(path)
    except RuntimeError as exc:
        hint = FFMPEG_REPAIR_HINTS.get(probes.system(), "reinstall ffmpeg")
        detail = f"{path} won't run ({exc}); optional, only a last-resort decoder"
        return Check("ffmpeg", Status.WARN, detail, hint)
    match = re.match(r"ffmpeg version (\S+)", version)
    shown = f"{path}, {match.group(1)}" if match else path
    return Check("ffmpeg", Status.OK, f"{shown} (optional fallback decoder)")


def check_memory(probes: Probes) -> Check:
    available = probes.available_memory()
    if available is None:
        return Check("Memory", Status.INFO, "could not measure available memory")
    shown = f"{available / 1024**3:.1f} GB available"
    if available >= MIN_MEMORY:
        return Check("Memory", Status.OK, shown)
    return Check(
        "Memory",
        Status.WARN,
        f"{shown}; transcription wants {MIN_MEMORY / 1024**3:.0f} GB",
        "Close other apps before transcribing.",
    )
