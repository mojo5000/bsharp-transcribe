# SPDX-License-Identifier: Apache-2.0
import io
import shutil
import sys
from pathlib import Path

import numpy as np
import pytest
from cli_kit import prompts
from click.testing import CliRunner

from bsharp_transcribe import doctor, menu
from bsharp_transcribe.cli import main
from bsharp_transcribe.commands import transcribe
from bsharp_transcribe.errors import ErrorCode, TranscribeError
from bsharp_transcribe.runner import AUDIO_EXTENSIONS

FIXTURES = Path(__file__).resolve().parent / "fixtures"


class FakeResult:
    note_count = 12
    pedal_count = 0

    def write(self, path: Path) -> None:
        path.write_bytes(b"MThd")


class FakeEngine:
    """An Engine that never touches torch."""

    name = "transkun"
    version = "2.0.1"
    sample_rate = 16_000

    def __init__(self) -> None:
        self.device = None
        self.load_error = None
        self.on_transcribe = None
        self.calls = 0

    @property
    def loaded(self) -> bool:
        return self.device is not None

    def load(self, device: str = "auto") -> str:
        if self.load_error is not None:
            raise self.load_error
        self.device = "cpu" if device == "auto" else device
        return self.device

    def transcribe(self, audio: np.ndarray) -> FakeResult:
        self.calls += 1
        if self.on_transcribe is not None:
            self.on_transcribe()
        return FakeResult()


@pytest.fixture
def engine(monkeypatch) -> FakeEngine:
    fake = FakeEngine()
    monkeypatch.setattr(transcribe, "make_engine", lambda: fake)
    return fake


class Answers:
    """Scripted answers for clikit's prompts, recording each question asked."""

    def __init__(self, monkeypatch, paths=(), confirms=(), device="auto") -> None:
        self.paths = list(paths)
        self.confirms = list(confirms)
        self.asked: list[str] = []
        self.browsed: list[dict] = []
        monkeypatch.setattr(prompts, "browse", self._browse)
        monkeypatch.setattr(prompts, "confirm", self._confirm)
        monkeypatch.setattr(prompts, "select", lambda message, **kw: device)

    def _browse(self, message, **kw):
        self.asked.append(message)
        self.browsed.append(kw)
        return self.paths.pop(0)

    def _confirm(self, message, **kw):
        self.asked.append(message)
        return self.confirms.pop(0)


def audio(folder: Path, name: str) -> Path:
    path = folder / name
    shutil.copy(FIXTURES / "tone_pcm24.wav", path)
    return path


def run_menu(*choices: str, session: menu.Session | None = None) -> menu.Session:
    session = session or menu.Session()
    queued = iter([*choices, "__quit__"])
    menu.build_menu(session).run(_choose=lambda m, path: next(queued))
    return session


def test_menu_items_and_shortcuts():
    items = menu.build_menu().items()
    assert [(item.display_label(), item.shortcut) for item in items] == [
        ("(T)ranscribe", "t"),
        ("(D)octor", "d"),
        ("(O)pen last result", "o"),
    ]


def test_no_args_without_a_tty_prints_help_and_exits_2():
    result = CliRunner().invoke(main, [])
    assert result.exit_code == 2
    assert "Usage:" in result.output
    assert "transcribe" in result.output


def test_no_args_in_a_tty_opens_the_menu(monkeypatch):
    opened = []
    monkeypatch.setattr(menu, "run_menu", lambda: opened.append(True))
    tty = io.StringIO()
    tty.isatty = lambda: True
    monkeypatch.setattr(sys, "stdin", tty)
    main.main(args=[], standalone_mode=False)
    assert opened == [True]


def test_arguments_run_the_cli_not_the_menu(monkeypatch):
    monkeypatch.setattr(menu, "run_menu", lambda: pytest.fail("menu opened"))
    result = CliRunner().invoke(main, ["transcribe", "--help"])
    assert result.exit_code == 0


def test_transcribe_writes_the_midi_and_returns_to_the_menu(tmp_path, monkeypatch, engine):
    wav = audio(tmp_path, "piece.wav")
    answers = Answers(monkeypatch, paths=[wav], confirms=[False])
    session = run_menu("(T)ranscribe")
    output = tmp_path / "piece.transkun.mid"
    assert output.read_bytes() == b"MThd"
    assert session.last_outputs == [output]
    assert answers.asked == ["File or folder to transcribe", "Add another?"]


def test_transcribe_takes_several_inputs(tmp_path, monkeypatch, engine):
    folder = tmp_path / "my folder"
    folder.mkdir()
    audio(folder, "a.wav")
    audio(folder, "b.wav")
    single = audio(tmp_path, "c.wav")
    Answers(monkeypatch, paths=[folder, single], confirms=[True, False])
    session = run_menu("(T)ranscribe")
    assert [p.name for p in session.last_outputs] == [
        "a.transkun.mid",
        "b.transkun.mid",
        "c.transkun.mid",
    ]


def test_browse_offers_audio_files_and_folders_from_the_working_folder(
    tmp_path, monkeypatch, engine
):
    monkeypatch.chdir(tmp_path)
    wav = audio(tmp_path, "piece.wav")
    answers = Answers(monkeypatch, paths=[wav], confirms=[False])
    run_menu("(T)ranscribe")
    (asked,) = answers.browsed
    assert asked["start"] == tmp_path
    assert asked["kind"] == "any"
    assert asked["extensions"] == AUDIO_EXTENSIONS


def test_each_pick_opens_where_the_last_left_off(tmp_path, monkeypatch, engine):
    folder = tmp_path / "takes"
    folder.mkdir()
    first = audio(folder, "a.wav")
    second = audio(tmp_path, "b.wav")
    answers = Answers(monkeypatch, paths=[first, folder, second], confirms=[True, True, False])
    run_menu("(T)ranscribe")
    # After a file, its folder with it selected; after a folder, the folder it's in.
    assert [kw["start"] for kw in answers.browsed[1:]] == [first, tmp_path]


def test_folder_without_audio_says_so_and_returns(tmp_path, monkeypatch, engine, capsys):
    (tmp_path / "notes.txt").write_text("hi")
    Answers(monkeypatch, paths=[tmp_path], confirms=[False])
    session = run_menu("(T)ranscribe")
    assert "No audio files in" in capsys.readouterr().out
    assert engine.calls == 0
    assert session.last_outputs == []


def test_existing_output_asks_before_overwriting(tmp_path, monkeypatch, engine, capsys):
    wav = audio(tmp_path, "piece.wav")
    output = tmp_path / "piece.transkun.mid"
    output.write_bytes(b"old")
    answers = Answers(monkeypatch, paths=[wav], confirms=[False, False])
    run_menu("(T)ranscribe")
    assert answers.asked[-1] == "piece.transkun.mid already exists. Overwrite it?"
    assert output.read_bytes() == b"old"
    assert "skipped" in capsys.readouterr().out

    Answers(monkeypatch, paths=[wav], confirms=[False, True])
    run_menu("(T)ranscribe")
    assert output.read_bytes() == b"MThd"


def test_device_choice_reaches_the_engine(tmp_path, monkeypatch, engine):
    wav = audio(tmp_path, "piece.wav")
    Answers(monkeypatch, paths=[wav], confirms=[False], device="mps")
    run_menu("(T)ranscribe")
    assert engine.device == "mps"


def test_model_missing_shows_the_doctors_fix(tmp_path, monkeypatch, engine, capsys):
    engine.load_error = TranscribeError(ErrorCode.MODEL_UNAVAILABLE, "checkpoint missing")
    monkeypatch.setattr(
        menu,
        "_checks",
        lambda: [
            doctor.Check("Python", doctor.Status.OK, "3.12.8"),
            doctor.Check("Checkpoint", doctor.Status.FAIL, "missing", "uv tool install it"),
        ],
    )
    wav = audio(tmp_path, "piece.wav")
    Answers(monkeypatch, paths=[wav], confirms=[False])
    run_menu("(T)ranscribe")
    out = capsys.readouterr().out
    assert "checkpoint missing" in out
    assert "uv tool install it" in out
    assert "3.12.8" not in out


def test_ctrl_c_during_a_run_returns_to_the_menu(tmp_path, monkeypatch, engine, capsys):
    def interrupt() -> None:
        raise KeyboardInterrupt

    engine.on_transcribe = interrupt
    wav = audio(tmp_path, "piece.wav")
    Answers(monkeypatch, paths=[wav], confirms=[False])
    opened = []
    monkeypatch.setattr(menu, "check_install", lambda: opened.append("doctor"))
    run_menu("(T)ranscribe", "(D)octor")
    assert "Interrupted." in capsys.readouterr().out
    assert not (tmp_path / "piece.transkun.mid").exists()


def test_doctor_renders_the_checks(monkeypatch, capsys):
    monkeypatch.setattr(
        menu, "_checks", lambda: [doctor.Check("Python", doctor.Status.OK, "3.12.8")]
    )
    run_menu("(D)octor")
    out = capsys.readouterr().out
    assert "3.12.8" in out
    assert "All good" in out


def test_open_last_result_opens_the_last_runs_outputs(tmp_path, monkeypatch, capsys):
    opened = []
    monkeypatch.setattr(menu, "open_file", lambda path, **kw: opened.append(path))
    run_menu("(O)pen last result")
    assert "Nothing transcribed yet" in capsys.readouterr().out
    assert opened == []

    output = tmp_path / "piece.transkun.mid"
    run_menu("(O)pen last result", session=menu.Session(last_outputs=[output]))
    assert opened == [output]


def test_open_failure_is_a_warning(tmp_path, monkeypatch, capsys):
    def fail(path, **kw):
        raise menu.OpenError(f"Could not open {path}")

    monkeypatch.setattr(menu, "open_file", fail)
    run_menu("(O)pen last result", session=menu.Session(last_outputs=[tmp_path / "x.mid"]))
    assert "Could not open" in capsys.readouterr().out


def test_t_then_a_wav_then_enter_in_a_live_menu(tmp_path, monkeypatch, engine):
    # End-to-end through clikit's real prompts: t, Enter on the first entry in the
    # browser (the wav), Enter through the defaults (no other input, auto device), then q.
    from prompt_toolkit.application.current import create_app_session
    from prompt_toolkit.input.defaults import create_pipe_input
    from prompt_toolkit.output import DummyOutput

    audio(tmp_path, "piece.wav")
    monkeypatch.chdir(tmp_path)
    session = menu.Session()
    with create_pipe_input() as inp, create_app_session(input=inp, output=DummyOutput()):
        inp.send_text("t")
        inp.send_text("\r")  # the browser's first entry: piece.wav
        inp.send_text("\r")  # Add another? (No)
        inp.send_text("\r")  # Device (auto)
        inp.send_text("q")
        menu.build_menu(session).run()
    assert (tmp_path / "piece.transkun.mid").read_bytes() == b"MThd"
    assert session.last_outputs == [tmp_path / "piece.transkun.mid"]
