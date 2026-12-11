# SPDX-License-Identifier: Apache-2.0
import json
import shutil
import signal
import sys
from pathlib import Path

import numpy as np
import pytest
from click.testing import CliRunner

from bsharp_transcribe.cli import main
from bsharp_transcribe.commands import transcribe
from bsharp_transcribe.errors import ErrorCode, TranscribeError
from bsharp_transcribe.events import EVENT_TYPES, PROTOCOL_VERSION

FIXTURES = Path(__file__).resolve().parent / "fixtures"
EVENT_NAMES = {t.event for t in EVENT_TYPES}


class FakeResult:
    note_count = 1234
    pedal_count = 2

    def write(self, path: Path) -> None:
        path.write_bytes(b"MThd")


class FakeEngine:
    """An Engine that never touches torch."""

    name = "transkun"
    version = "2.0.1"
    sample_rate = 16_000

    def __init__(self, load_error=None, on_transcribe=None) -> None:
        self.load_error = load_error
        self.on_transcribe = on_transcribe
        self.device = None
        self.calls = 0

    @property
    def loaded(self) -> bool:
        return self.device is not None

    def load(self, device: str = "auto") -> str:
        if self.load_error is not None:
            raise self.load_error
        print("library chatter on stdout")
        self.device = "cpu" if device == "auto" else device
        return self.device

    def transcribe(self, audio: np.ndarray) -> FakeResult:
        self.calls += 1
        if self.on_transcribe is not None:
            self.on_transcribe(self.calls)
        return FakeResult()


@pytest.fixture
def engine(monkeypatch) -> FakeEngine:
    fake = FakeEngine()
    monkeypatch.setattr(transcribe, "make_engine", lambda: fake)
    return fake


def audio(folder: Path, name: str) -> Path:
    path = folder / name
    shutil.copy(FIXTURES / "tone_pcm24.wav", path)
    return path


def invoke(*args: str):
    return CliRunner().invoke(main, ["transcribe", *args])


def lines(stdout: str) -> list[dict]:
    parsed = [json.loads(line) for line in stdout.splitlines()]
    for line in parsed:
        assert line["v"] == PROTOCOL_VERSION
        assert line["id"] is None
        assert line["event"] in EVENT_NAMES
    return parsed


def test_json_prints_only_protocol_lines_ending_with_run_finished(tmp_path, engine):
    take = audio(tmp_path, "take.wav")

    result = invoke("--json", str(take))

    assert result.exit_code == 0, result.stderr
    events = lines(result.stdout)
    assert [e["event"] for e in events] == [
        "run_started",
        "model_loading",
        "model_loaded",
        "file_started",
        "file_finished",
        "run_finished",
    ]
    assert events[-1]["succeeded"] == 1
    assert (tmp_path / "take.transkun.mid").exists()
    assert "library chatter on stdout" in result.stderr


def test_one_failed_file_exits_1_and_the_rest_still_run(tmp_path, engine):
    good = audio(tmp_path, "a.wav")
    bad = tmp_path / "notes.txt"
    bad.write_text("not audio")

    result = invoke("--json", str(bad), str(good))

    assert result.exit_code == 1
    events = lines(result.stdout)
    failed = [e for e in events if e["event"] == "file_failed"]
    assert [e["input"] for e in failed] == [str(bad)]
    assert events[-1] == events[-1] | {"event": "run_finished", "succeeded": 1, "failed": 1}


def test_missing_model_exits_3_with_a_doctor_hint(tmp_path, engine):
    engine.load_error = TranscribeError(ErrorCode.MODEL_UNAVAILABLE, "checkpoint missing")
    take = audio(tmp_path, "take.wav")

    result = invoke("--json", str(take))

    assert result.exit_code == 3
    events = lines(result.stdout)
    assert events[-2]["error"]["code"] == "model_unavailable"
    assert "bsharp-transcribe doctor" in result.stderr


def test_missing_model_hint_in_human_mode(tmp_path, engine):
    engine.load_error = TranscribeError(ErrorCode.MODEL_UNAVAILABLE, "checkpoint missing")

    result = invoke(str(audio(tmp_path, "take.wav")))

    assert result.exit_code == 3
    assert "take.wav  failed: checkpoint missing" in result.stdout
    assert "bsharp-transcribe doctor" in result.stderr


def test_human_mode_prints_a_line_per_file_and_a_summary(tmp_path, engine):
    done = audio(tmp_path, "done.wav")
    (tmp_path / "done.transkun.mid").write_bytes(b"MThd")
    fresh = audio(tmp_path, "fresh.wav")
    missing = tmp_path / "gone.wav"

    result = invoke(str(done), str(fresh), str(missing))

    assert result.exit_code == 1
    out = result.stdout
    assert "done.wav  skipped:" in out and "already exists (use --force" in out
    assert "fresh.wav  1,234 notes" in out
    assert "gone.wav  failed:" in out
    assert "1 transcribed, 1 skipped, 1 failed in" in out
    assert not out.lstrip().startswith("{")


def test_force_and_out_dir_reach_the_job(tmp_path, engine):
    take = audio(tmp_path, "take.wav")
    out = tmp_path / "midi"
    out.mkdir()
    (out / "take.transkun.mid").write_bytes(b"old")

    result = invoke("--json", "--force", "--out", str(out), "--device", "cpu", str(take))

    assert result.exit_code == 0, result.stderr
    events = lines(result.stdout)
    assert events[-2]["output"] == str(out / "take.transkun.mid")
    assert engine.device == "cpu"


@pytest.fixture
def opened(monkeypatch) -> list[tuple[Path, str | None]]:
    """Every file the command opens; nothing really opens."""
    seen: list[tuple[Path, str | None]] = []
    monkeypatch.setattr(transcribe, "open_file", lambda path, app, warn: seen.append((path, app)))
    return seen


def test_open_opens_only_the_files_written_after_the_run(tmp_path, engine, opened):
    written = audio(tmp_path, "a.wav")
    kept = audio(tmp_path, "b.wav")
    (tmp_path / "b.transkun.mid").write_bytes(b"old")

    result = invoke("--json", "--open", str(written), str(kept), str(tmp_path / "missing.wav"))

    assert result.exit_code != 0
    assert lines(result.stdout)[-1]["event"] == "run_finished"
    assert opened == [(tmp_path / "a.transkun.mid", None)]


def test_app_opens_in_the_named_app(tmp_path, engine, opened):
    result = invoke("--json", "--open", "--app", "bsharp", str(audio(tmp_path, "take.wav")))
    assert result.exit_code == 0, result.stderr
    assert opened == [(tmp_path / "take.transkun.mid", "bsharp")]


def test_app_implies_open(tmp_path, engine, opened):
    result = invoke("--json", "--app", "bsharp", str(audio(tmp_path, "take.wav")))
    assert result.exit_code == 0, result.stderr
    assert opened == [(tmp_path / "take.transkun.mid", "bsharp")]


def test_nothing_opens_without_open(tmp_path, engine, opened):
    result = invoke("--json", str(audio(tmp_path, "take.wav")))
    assert result.exit_code == 0, result.stderr
    assert opened == []


def test_a_file_that_wont_open_is_a_warning_not_a_failure(tmp_path, engine, monkeypatch):
    def fail(path, app, warn):
        warn("--app bsharp only works on macOS; using the default app instead.")
        raise transcribe.OpenError(f"Could not open {path}: no opener")

    monkeypatch.setattr(transcribe, "open_file", fail)
    first = audio(tmp_path, "a.wav")
    second = audio(tmp_path, "b.wav")

    result = invoke("--json", "--app", "bsharp", str(first), str(second))

    assert result.exit_code == 0
    assert [e["event"] for e in lines(result.stdout)][-1] == "run_finished"
    assert result.stderr.count("only works on macOS") == 1
    assert "Could not open" in result.stderr and "a.transkun.mid" in result.stderr
    assert "b.transkun.mid" in result.stderr


@pytest.mark.parametrize("args", [[], ["--device", "tpu", "a.wav"], ["--bogus", "a.wav"]])
def test_usage_errors_exit_2_with_nothing_on_stdout(args, engine):
    result = invoke("--json", *args)
    assert result.exit_code == 2
    assert result.stdout == ""


@pytest.mark.skipif(sys.platform == "win32", reason="no SIGINT delivery to self")
def test_ctrl_c_finishes_the_current_file_then_exits_130(tmp_path, engine):
    first = audio(tmp_path, "a.wav")
    second = audio(tmp_path, "b.wav")
    engine.on_transcribe = lambda call: call == 1 and signal.raise_signal(signal.SIGINT)
    # Whatever handler was there before, not default_int_handler: a process started in the
    # background (blockhead's trunk check) begins with SIGINT ignored.
    before = signal.getsignal(signal.SIGINT)

    result = invoke("--json", str(first), str(second))

    assert result.exit_code == 130
    events = lines(result.stdout)
    assert [e["event"] for e in events][-3:] == ["file_finished", "file_failed", "run_finished"]
    assert events[-2]["error"]["code"] == "cancelled"
    assert engine.calls == 1
    assert signal.getsignal(signal.SIGINT) is before
