# SPDX-License-Identifier: Apache-2.0
import shutil
from pathlib import Path

import numpy as np
import pytest

from bsharp_transcribe.errors import ErrorCode, ExitCode, TranscribeError
from bsharp_transcribe.events import (
    FileFailed,
    FileFinished,
    FileSkipped,
    FileStarted,
    Job,
    ModelLoaded,
    RunFinished,
    RunStarted,
    SkipReason,
)
from bsharp_transcribe.runner import expand_inputs, output_path, run

FIXTURES = Path(__file__).resolve().parent / "fixtures"
# A 0.25 s tone at 16 kHz (see fixtures/make_fixtures.py).
RATE = 16_000


class FakeResult:
    note_count = 3
    pedal_count = 1

    def write(self, path: Path) -> None:
        path.write_bytes(b"MThd")


class FakeEngine:
    """An Engine that never touches torch; it records what the runner asked of it."""

    name = "transkun"
    version = "2.0.1"
    sample_rate = RATE

    def __init__(self, load_error: Exception | None = None, fail_on: int | None = None) -> None:
        self.load_error = load_error
        self.fail_on = fail_on
        self.loads: list[str] = []
        self.transcribed: list[np.ndarray] = []
        self.device: str | None = None

    @property
    def loaded(self) -> bool:
        return self.device is not None

    def load(self, device: str = "auto") -> str:
        self.loads.append(device)
        if self.load_error is not None:
            raise self.load_error
        self.device = "cpu" if device == "auto" else device
        return self.device

    def transcribe(self, audio: np.ndarray) -> FakeResult:
        self.transcribed.append(audio)
        if self.fail_on == len(self.transcribed):
            raise RuntimeError("boom")
        return FakeResult()


@pytest.fixture
def take(tmp_path: Path) -> Path:
    path = tmp_path / "take.wav"
    shutil.copy(FIXTURES / "tone_pcm24.wav", path)
    return path


def audio_file(folder: Path, name: str) -> Path:
    path = folder / name
    shutil.copy(FIXTURES / "tone_pcm24.wav", path)
    return path


def run_job(job: Job, engine: FakeEngine, **kwargs):
    events = []
    summary = run(job, engine, events.append, **kwargs)
    return events, summary


def kinds(events) -> list[str]:
    return [event.event for event in events]


def test_a_mixed_batch_emits_the_protocol_order_and_counts(tmp_path, capsys):
    ok = audio_file(tmp_path, "ok.wav")
    exists = audio_file(tmp_path, "exists.wav")
    (tmp_path / "exists.transkun.mid").write_bytes(b"old")
    unreadable = tmp_path / "notes.wav"
    unreadable.write_text("not audio")
    engine = FakeEngine()

    events, summary = run_job(Job(inputs=(ok, exists, unreadable)), engine)

    assert kinds(events) == [
        "run_started",
        "model_loading",
        "model_loaded",
        "file_started",
        "file_finished",
        "file_skipped",
        "file_failed",
        "run_finished",
    ]
    started, _, loaded, file_started, finished, skipped, failed, finished_run = events
    assert isinstance(started, RunStarted)
    assert started.inputs == (ok, exists, unreadable)
    assert (started.device, started.model, started.model_version) == ("auto", "transkun", "2.0.1")
    assert isinstance(loaded, ModelLoaded) and loaded.seconds >= 0
    assert isinstance(file_started, FileStarted)
    assert (file_started.index, file_started.input) == (0, ok)
    assert file_started.output == tmp_path / "ok.transkun.mid"
    assert file_started.duration_seconds == pytest.approx(0.25, abs=0.01)
    assert isinstance(finished, FileFinished)
    assert (finished.index, finished.notes, finished.pedal_events) == (0, 3, 1)
    assert (tmp_path / "ok.transkun.mid").read_bytes() == b"MThd"
    assert skipped == FileSkipped(
        index=1,
        input=exists,
        output=tmp_path / "exists.transkun.mid",
        reason=SkipReason.OUTPUT_EXISTS,
    )
    assert (tmp_path / "exists.transkun.mid").read_bytes() == b"old"
    assert isinstance(failed, FileFailed)
    assert (failed.index, failed.input, failed.error.code) == (
        2,
        unreadable,
        ErrorCode.UNREADABLE_AUDIO,
    )
    assert isinstance(finished_run, RunFinished)
    assert (finished_run.succeeded, finished_run.skipped, finished_run.failed) == (1, 1, 1)
    assert finished_run.seconds == summary.seconds
    assert (summary.succeeded, summary.skipped, summary.failed) == (1, 1, 1)
    assert summary.failures == (ErrorCode.UNREADABLE_AUDIO,)
    assert summary.exit_code == ExitCode.FILE_FAILED
    assert engine.loads == ["auto"]
    # run() never prints: everything a user sees comes from the events.
    assert capsys.readouterr() == ("", "")


def test_every_event_serialises_to_a_protocol_line(take):
    events, _ = run_job(Job(inputs=(take,)), FakeEngine())

    for event in events:
        assert event.to_json()["v"] == 1
        assert event.to_line().startswith('{"v":1,')


def test_an_all_skipped_run_never_loads_the_engine(tmp_path, take):
    (tmp_path / "take.transkun.mid").write_bytes(b"old")
    engine = FakeEngine()

    events, summary = run_job(Job(inputs=(take,)), engine)

    assert kinds(events) == ["run_started", "file_skipped", "run_finished"]
    assert engine.loads == []
    assert summary.exit_code == ExitCode.OK


def test_force_overwrites_an_existing_output(tmp_path, take):
    (tmp_path / "take.transkun.mid").write_bytes(b"old")

    events, summary = run_job(Job(inputs=(take,), force=True), FakeEngine())

    assert "file_finished" in kinds(events)
    assert (tmp_path / "take.transkun.mid").read_bytes() == b"MThd"
    assert summary.succeeded == 1


def test_out_dir_is_created_and_receives_the_outputs(tmp_path, take):
    out_dir = tmp_path / "midi" / "nested"

    events, _ = run_job(Job(inputs=(take,), out_dir=out_dir), FakeEngine())

    finished = next(e for e in events if isinstance(e, FileFinished))
    assert finished.output == out_dir / "take.transkun.mid"
    assert finished.output.read_bytes() == b"MThd"
    assert not (tmp_path / "take.transkun.mid").exists()


def test_an_existing_output_in_out_dir_is_skipped(tmp_path, take):
    out_dir = tmp_path / "midi"
    out_dir.mkdir()
    (out_dir / "take.transkun.mid").write_bytes(b"old")

    events, _ = run_job(Job(inputs=(take,), out_dir=out_dir), FakeEngine())

    assert kinds(events) == ["run_started", "file_skipped", "run_finished"]


def test_a_folder_expands_to_its_audio_files_sorted_and_not_recursively(tmp_path):
    folder = tmp_path / "takes"
    folder.mkdir()
    for name in ("b.WAV", "a.m4a", "c.caf", "e.opus", "f.webm", "notes.txt", ".hidden.wav"):
        (folder / name).write_bytes(b"")
    (folder / "sub").mkdir()
    (folder / "sub" / "d.wav").write_bytes(b"")
    loose = tmp_path / "loose.xyz"

    assert expand_inputs([folder, loose]) == [
        folder / "a.m4a",
        folder / "b.WAV",
        folder / "c.caf",
        folder / "e.opus",
        folder / "f.webm",
        loose,
    ]


def test_run_started_lists_the_expanded_inputs(tmp_path):
    folder = tmp_path / "takes"
    folder.mkdir()
    a = audio_file(folder, "a.wav")
    b = audio_file(folder, "b.flac")

    events, summary = run_job(Job(inputs=(folder,)), FakeEngine())

    assert events[0].inputs == (a, b)
    assert summary.succeeded == 2


def test_output_path_is_beside_the_input_or_in_out_dir():
    assert output_path(Path("music/take.wav"), None) == Path("music/take.transkun.mid")
    assert output_path(Path("music/take.wav"), Path("midi")) == Path("midi/take.transkun.mid")


def test_a_transcribe_error_fails_that_file_and_the_run_goes_on(tmp_path):
    first = audio_file(tmp_path, "first.wav")
    second = audio_file(tmp_path, "second.wav")

    events, summary = run_job(Job(inputs=(first, second)), FakeEngine(fail_on=1))

    assert kinds(events) == [
        "run_started",
        "model_loading",
        "model_loaded",
        "file_started",
        "file_failed",
        "file_started",
        "file_finished",
        "run_finished",
    ]
    assert events[4].error.code == ErrorCode.INTERNAL
    assert "boom" in events[4].error.message
    assert not (tmp_path / "first.transkun.mid").exists()
    assert not list(tmp_path.glob(".*.partial"))
    assert (summary.succeeded, summary.failed) == (1, 1)


def test_a_model_load_failure_fails_every_file_that_needs_it_without_retrying(tmp_path):
    first = audio_file(tmp_path, "first.wav")
    done = audio_file(tmp_path, "done.wav")
    (tmp_path / "done.transkun.mid").write_bytes(b"old")
    last = audio_file(tmp_path, "last.wav")
    engine = FakeEngine(load_error=TranscribeError(ErrorCode.MODEL_UNAVAILABLE, "no checkpoint"))

    events, summary = run_job(Job(inputs=(first, done, last)), engine)

    assert kinds(events) == [
        "run_started",
        "model_loading",
        "file_failed",
        "file_skipped",
        "file_failed",
        "run_finished",
    ]
    assert [e.error.code for e in events if isinstance(e, FileFailed)] == [
        ErrorCode.MODEL_UNAVAILABLE,
        ErrorCode.MODEL_UNAVAILABLE,
    ]
    assert engine.loads == ["auto"]
    assert summary.exit_code == ExitCode.ENVIRONMENT


def test_cancelling_between_files_fails_the_rest_as_cancelled(tmp_path):
    files = [audio_file(tmp_path, f"{name}.wav") for name in ("a", "b", "c")]
    engine = FakeEngine()

    events, summary = run_job(
        Job(inputs=tuple(files)), engine, cancelled=lambda: len(engine.transcribed) >= 1
    )

    assert kinds(events) == [
        "run_started",
        "model_loading",
        "model_loaded",
        "file_started",
        "file_finished",
        "file_failed",
        "file_failed",
        "run_finished",
    ]
    assert [(e.index, e.error.code) for e in events if isinstance(e, FileFailed)] == [
        (1, ErrorCode.CANCELLED),
        (2, ErrorCode.CANCELLED),
    ]
    assert (summary.succeeded, summary.failed) == (1, 2)


def test_a_job_cancelled_before_it_starts_still_starts_and_finishes(take):
    engine = FakeEngine()

    events, _ = run_job(Job(inputs=(take,)), engine, cancelled=lambda: True)

    assert kinds(events) == ["run_started", "file_failed", "run_finished"]
    assert engine.loads == []


def test_a_loaded_engine_is_reused_without_loading_events(take):
    engine = FakeEngine()
    engine.load("cpu")

    events, _ = run_job(Job(inputs=(take,)), engine)

    assert kinds(events) == ["run_started", "file_started", "file_finished", "run_finished"]
    assert events[0].device == "cpu"
    assert engine.loads == ["cpu"]


def test_an_output_path_that_is_a_directory_fails_even_with_force(tmp_path, take):
    (tmp_path / "take.transkun.mid").mkdir()

    events, _ = run_job(Job(inputs=(take,), force=True), FakeEngine())

    assert events[1].error.code == ErrorCode.OUTPUT_EXISTS


def test_two_inputs_with_the_same_output_fail_the_second(tmp_path):
    wav = audio_file(tmp_path, "take.wav")
    flac = audio_file(tmp_path, "take.flac")

    events, summary = run_job(Job(inputs=(wav, flac)), FakeEngine())

    assert events[-2].error.code == ErrorCode.OUTPUT_EXISTS
    assert (summary.succeeded, summary.failed) == (1, 1)


def test_a_missing_input_fails_as_unreadable(tmp_path):
    events, _ = run_job(Job(inputs=(tmp_path / "gone.wav",)), FakeEngine())

    assert events[1].error.code == ErrorCode.UNREADABLE_AUDIO
