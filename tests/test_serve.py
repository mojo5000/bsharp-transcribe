# SPDX-License-Identifier: Apache-2.0
import json
import queue
import shutil
import threading
from pathlib import Path

import numpy as np
import pytest
from click.testing import CliRunner

from bsharp_transcribe.cli import main
from bsharp_transcribe.commands import serve as serve_command
from bsharp_transcribe.events import PROTOCOL_VERSION
from bsharp_transcribe.serve import Worker

FIXTURES = Path(__file__).resolve().parent / "fixtures"
TIMEOUT = 10


class FakeResult:
    note_count = 7
    pedal_count = 1

    def write(self, path: Path) -> None:
        path.write_bytes(b"MThd")


class FakeEngine:
    """An Engine that never touches torch. `on_transcribe(call)` runs inside each transcribe."""

    name = "transkun"
    version = "2.0.1"
    sample_rate = 16_000

    def __init__(self, on_transcribe=None) -> None:
        self.on_transcribe = on_transcribe
        self.device = None
        self.loads: list[str] = []
        self.calls = 0

    @property
    def loaded(self) -> bool:
        return self.device is not None

    def load(self, device: str = "auto") -> str:
        self.loads.append(device)
        print("library chatter on stdout")
        self.device = "cpu" if device == "auto" else device
        return self.device

    def transcribe(self, audio: np.ndarray) -> FakeResult:
        self.calls += 1
        if self.on_transcribe is not None:
            self.on_transcribe(self.calls)
        return FakeResult()


class Stdin:
    """A stdin the test writes to: `readline` blocks until a line arrives or it is closed."""

    def __init__(self) -> None:
        self._lines: queue.Queue[str] = queue.Queue()

    def send(self, request: dict | str) -> None:
        line = request if isinstance(request, str) else json.dumps(request)
        self._lines.put(line + "\n")

    def close(self) -> None:
        self._lines.put("")

    def readline(self) -> str:
        return self._lines.get()


class Stdout:
    """A stdout that records whole lines and lets the test wait for one."""

    def __init__(self) -> None:
        self._buffer = ""
        self._condition = threading.Condition()
        self.lines: list[dict] = []
        self.flushes = 0

    def write(self, text: str) -> int:
        with self._condition:
            self._buffer += text
            *complete, self._buffer = self._buffer.split("\n")
            self.lines.extend(json.loads(line) for line in complete)
            self._condition.notify_all()
        return len(text)

    def flush(self) -> None:
        self.flushes += 1

    def wait_for(self, **fields) -> dict:
        def match() -> dict | None:
            for line in self.lines:
                if all(line.get(k) == v for k, v in fields.items()):
                    return line
            return None

        with self._condition:
            assert self._condition.wait_for(lambda: match() is not None, timeout=TIMEOUT), (
                f"no line with {fields}; got {self.lines}"
            )
            return match()


class Session:
    """A worker running on a thread, driven through in-memory streams."""

    def __init__(self, engine: FakeEngine, device: str = "auto") -> None:
        self.engine = engine
        self.stdin = Stdin()
        self.stdout = Stdout()
        self.made = 0
        self.worker = Worker(self.stdin, self.stdout, self._make, device=device, version="9.9")
        self.code: int | None = None
        self.thread = threading.Thread(target=self._serve, daemon=True)
        self.thread.start()

    def _make(self) -> FakeEngine:
        self.made += 1
        return self.engine

    def _serve(self) -> None:
        self.code = self.worker.serve()

    def finish(self) -> int | None:
        self.stdin.close()
        self.thread.join(TIMEOUT)
        assert not self.thread.is_alive()
        return self.code

    def events(self, job_id: str) -> list[str]:
        return [line["event"] for line in self.stdout.lines if line["id"] == job_id]


@pytest.fixture
def session():
    sessions: list[Session] = []

    def start(engine: FakeEngine | None = None, **kwargs) -> Session:
        sessions.append(Session(engine or FakeEngine(), **kwargs))
        return sessions[-1]

    yield start
    for s in sessions:
        if s.thread.is_alive():
            s.finish()


def audio(folder: Path, name: str) -> Path:
    path = folder / name
    shutil.copy(FIXTURES / "tone_pcm24.wav", path)
    return path


def transcribe(job_id: str, *inputs: Path, **fields) -> dict:
    return {"v": 1, "op": "transcribe", "id": job_id, "inputs": [str(p) for p in inputs], **fields}


def test_ready_comes_first_then_pong_and_eof_exits_zero(session):
    s = session()
    s.stdout.wait_for(event="ready")
    s.stdin.send({"v": 1, "op": "ping"})
    s.stdout.wait_for(event="pong")
    assert s.finish() == 0
    assert s.stdout.lines == [
        {"v": PROTOCOL_VERSION, "event": "ready", "id": None, "version": "9.9"},
        {"v": PROTOCOL_VERSION, "event": "pong", "id": None},
    ]
    assert s.stdout.flushes == 2
    assert s.made == 0


def test_two_jobs_load_the_engine_once_and_tag_their_events_in_order(session, tmp_path):
    s = session()
    s.stdin.send(transcribe("job-1", audio(tmp_path, "a.wav")))
    s.stdin.send(transcribe("job-2", audio(tmp_path, "b.wav"), audio(tmp_path, "c.wav")))
    s.stdout.wait_for(event="run_finished", id="job-2")
    assert s.finish() == 0

    assert s.made == 1
    assert s.engine.loads == ["auto"]
    assert [line["id"] for line in s.stdout.lines[1:]] == ["job-1"] * 6 + ["job-2"] * 6
    assert s.events("job-1") == [
        "run_started",
        "model_loading",
        "model_loaded",
        "file_started",
        "file_finished",
        "run_finished",
    ]
    assert s.events("job-2") == [
        "run_started",
        "file_started",
        "file_finished",
        "file_started",
        "file_finished",
        "run_finished",
    ]
    assert (tmp_path / "c.transkun.mid").exists()


def test_cancel_during_a_job_stops_it_between_files(session, tmp_path):
    release = threading.Event()

    def block_first(call: int) -> None:
        if call == 1:
            assert release.wait(TIMEOUT)

    s = session(FakeEngine(on_transcribe=block_first))
    inputs = [audio(tmp_path, f"{n}.wav") for n in "abc"]
    s.stdin.send(transcribe("job-1", *inputs))
    s.stdout.wait_for(event="file_started", id="job-1", index=0)
    s.stdin.send({"v": 1, "op": "cancel", "id": "job-1"})
    # Requests are handled in order, so the pong means the cancel has been seen.
    s.stdin.send({"v": 1, "op": "ping"})
    s.stdout.wait_for(event="pong")
    release.set()
    finished = s.stdout.wait_for(event="run_finished", id="job-1")

    assert s.events("job-1")[-4:] == ["file_finished", "file_failed", "file_failed", "run_finished"]
    failed = [line for line in s.stdout.lines if line["event"] == "file_failed"]
    assert [line["index"] for line in failed] == [1, 2]
    assert {line["error"]["code"] for line in failed} == {"cancelled"}
    assert (finished["succeeded"], finished["failed"]) == (1, 2)
    assert s.engine.calls == 1

    # The worker keeps going, and the id is free again.
    s.stdin.send(transcribe("job-1", tmp_path / "d.wav"))
    assert s.stdout.wait_for(event="run_finished", id="job-1", failed=1)
    assert s.finish() == 0


def test_cancelling_a_queued_job_still_starts_and_finishes_it(session, tmp_path):
    release = threading.Event()
    s = session(FakeEngine(on_transcribe=lambda call: release.wait(TIMEOUT)))
    s.stdin.send(transcribe("job-1", audio(tmp_path, "a.wav")))
    s.stdin.send(transcribe("job-2", audio(tmp_path, "b.wav")))
    s.stdout.wait_for(event="file_started", id="job-1")
    s.stdin.send({"v": 1, "op": "cancel", "id": "job-2"})
    s.stdin.send({"v": 1, "op": "ping"})
    s.stdout.wait_for(event="pong")
    release.set()
    s.stdout.wait_for(event="run_finished", id="job-2")

    assert s.events("job-1")[-2:] == ["file_finished", "run_finished"]
    assert s.events("job-2") == ["run_started", "file_failed", "run_finished"]
    assert s.finish() == 0


def test_a_garbage_line_answers_an_error_and_the_next_request_still_works(session):
    s = session()
    s.stdin.send("this is not json")
    error = s.stdout.wait_for(event="error")
    s.stdin.send({"v": 1, "op": "ping"})
    s.stdout.wait_for(event="pong")
    assert s.finish() == 0
    assert error["id"] is None
    assert error["error"]["code"] == "bad_request"
    assert error["error"]["message"]


@pytest.mark.parametrize(
    ("request_line", "reply_id"),
    [
        ("[1, 2]", None),
        ('{"v":1,"op":"pause","id":"job-3"}', "job-3"),
        ('{"v":2,"op":"ping"}', None),
        ('{"v":1,"op":"transcribe","inputs":["a.wav"]}', None),
        ('{"v":1,"op":"transcribe","id":"job-4","inputs":[]}', "job-4"),
        ('{"v":1,"op":"transcribe","id":"job-5","inputs":["a.wav"],"device":"tpu"}', "job-5"),
        ('{"v":1,"op":"cancel","id":"nope"}', "nope"),
        ('{"v":1,"op":"cancel"}', None),
    ],
)
def test_a_request_the_worker_cannot_act_on_gets_bad_request(session, request_line, reply_id):
    s = session()
    s.stdin.send(request_line)
    error = s.stdout.wait_for(event="error")
    assert s.finish() == 0
    assert error["id"] == reply_id
    assert error["error"]["code"] == "bad_request"
    assert s.made == 0


def test_a_request_without_v_is_read_as_v1(session):
    s = session()
    s.stdin.send({"op": "ping"})
    s.stdout.wait_for(event="pong")
    assert s.finish() == 0


def test_reusing_a_live_jobs_id_is_refused(session, tmp_path):
    release = threading.Event()
    s = session(FakeEngine(on_transcribe=lambda call: release.wait(TIMEOUT)))
    s.stdin.send(transcribe("job-1", audio(tmp_path, "a.wav")))
    s.stdout.wait_for(event="file_started", id="job-1")
    s.stdin.send(transcribe("job-1", audio(tmp_path, "b.wav")))
    error = s.stdout.wait_for(event="error", id="job-1")
    release.set()
    s.stdout.wait_for(event="run_finished", id="job-1")
    assert s.finish() == 0
    assert error["error"]["code"] == "bad_request"
    assert s.events("job-1").count("run_started") == 1


def test_shutdown_cancels_queued_jobs_and_exits_zero(session, tmp_path):
    release = threading.Event()
    s = session(FakeEngine(on_transcribe=lambda call: release.wait(TIMEOUT)))
    s.stdin.send(transcribe("job-1", audio(tmp_path, "a.wav"), audio(tmp_path, "b.wav")))
    s.stdin.send(transcribe("job-2", audio(tmp_path, "c.wav")))
    s.stdout.wait_for(event="file_started", id="job-1")
    s.stdin.send({"v": 1, "op": "shutdown"})
    s.stdin.send({"v": 1, "op": "ping"})
    release.set()
    s.thread.join(TIMEOUT)
    assert s.code == 0

    assert s.events("job-1") == [
        "run_started",
        "model_loading",
        "model_loaded",
        "file_started",
        "file_finished",
        "file_failed",
        "run_finished",
    ]
    assert s.events("job-2") == ["run_started", "file_failed", "run_finished"]
    # Nothing after shutdown is read.
    assert all(line["event"] != "pong" for line in s.stdout.lines)


def test_serve_device_is_the_default_a_job_can_override(session, tmp_path):
    s = session(device="cuda")
    s.stdin.send(transcribe("job-1", audio(tmp_path, "a.wav")))
    s.stdout.wait_for(event="run_finished", id="job-1")
    assert s.finish() == 0
    assert s.engine.loads == ["cuda"]

    s = session(device="cuda")
    s.stdin.send(transcribe("job-1", audio(tmp_path, "b.wav"), device="cpu"))
    s.stdout.wait_for(event="run_finished", id="job-1")
    assert s.finish() == 0
    assert s.engine.loads == ["cpu"]


def test_a_worker_refuses_an_unknown_default_device():
    with pytest.raises(ValueError):
        Worker(Stdin(), Stdout(), FakeEngine, device="tpu")


def test_the_serve_command_pings_and_exits_zero_on_eof(monkeypatch):
    made = []
    monkeypatch.setattr(serve_command, "make_engine", lambda: made.append(1) or FakeEngine())
    result = CliRunner().invoke(main, ["serve"], input='{"v":1,"op":"ping"}\n')
    assert result.exit_code == 0, result.output
    lines = [json.loads(line) for line in result.stdout.splitlines()]
    assert [line["event"] for line in lines] == ["ready", "pong"]
    assert isinstance(lines[0]["version"], str)
    assert made == []


def test_the_serve_command_keeps_library_output_off_stdout(monkeypatch, tmp_path, capsys):
    stdin = Stdin()
    stdout = Stdout()
    # stdin ends while the file is transcribed, after the engine has loaded (and printed).
    engine = FakeEngine(on_transcribe=lambda call: stdin.close())
    monkeypatch.setattr(serve_command, "make_engine", lambda: engine)
    monkeypatch.setattr("sys.stdin", stdin)
    monkeypatch.setattr("sys.stdout", stdout)
    stdin.send(transcribe("job-1", audio(tmp_path, "a.wav")))
    with pytest.raises(SystemExit) as exit_info:
        serve_command.command.main(["--device", "cpu"], standalone_mode=False)
    assert exit_info.value.code == 0
    assert engine.loads == ["cpu"]
    assert [line["event"] for line in stdout.lines][-2:] == ["file_finished", "run_finished"]
    assert "library chatter" in capsys.readouterr().err


def test_the_serve_command_rejects_an_unknown_device():
    result = CliRunner().invoke(main, ["serve", "--device", "tpu"])
    assert result.exit_code == 2
