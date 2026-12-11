# SPDX-License-Identifier: Apache-2.0
import dataclasses
import json
import re
from collections import defaultdict
from pathlib import Path

import pytest

from bsharp_transcribe.errors import ErrorCode, ErrorDetail, ExitCode, TranscribeError
from bsharp_transcribe.events import (
    EVENT_TYPES,
    ErrorReply,
    FileFailed,
    FileFinished,
    FileSkipped,
    FileStarted,
    Job,
    ModelLoaded,
    ModelLoading,
    Pong,
    RunFinished,
    RunStarted,
    SkipReason,
)

PROTOCOL_DOC = Path(__file__).resolve().parents[1] / "docs" / "protocol.md"
COMMON_FIELDS = ["v", "event", "id"]

SAMPLES = {
    RunStarted: RunStarted(
        inputs=(Path("a.wav"), Path("b.m4a")), device="cpu", model="transkun", model_version="2.0.1"
    ),
    ModelLoading: ModelLoading(),
    ModelLoaded: ModelLoaded(seconds=3.5),
    FileStarted: FileStarted(
        index=0, input=Path("a.wav"), output=Path("a.mid"), duration_seconds=60.0
    ),
    FileFinished: FileFinished(
        index=0, output=Path("a.mid"), notes=10, pedal_events=2, seconds=8.0
    ),
    FileSkipped: FileSkipped(
        index=1, input=Path("b.m4a"), output=Path("b.mid"), reason=SkipReason.OUTPUT_EXISTS
    ),
    FileFailed: FileFailed(
        index=1, input=Path("b.m4a"), error=ErrorDetail(ErrorCode.UNREADABLE_AUDIO, "bad")
    ),
    RunFinished: RunFinished(succeeded=1, skipped=1, failed=0, seconds=12.0),
    Pong: Pong(),
    ErrorReply: ErrorReply(id="job-9", error=ErrorDetail(ErrorCode.BAD_REQUEST, "unknown op")),
}


def _sections() -> list[tuple[int, str, list[str]]]:
    """The doc as (heading level, heading text, body lines), code fences included."""
    sections: list[tuple[int, str, list[str]]] = [(0, "", [])]
    in_fence = False
    for line in PROTOCOL_DOC.read_text().splitlines():
        if line.startswith("```"):
            in_fence = not in_fence
        if not in_fence and (match := re.match(r"(#+) (.*)", line)):
            sections.append((len(match[1]), match[2].strip(), []))
        else:
            sections[-1][2].append(line)
    return sections


def _section(heading: str) -> list[str]:
    for _, text, body in _sections():
        if text == heading:
            return body
    raise AssertionError(f"docs/protocol.md has no heading {heading!r}")


def _table_keys(body: list[str]) -> list[str]:
    """The first column of the first table in a section, backticks stripped."""
    rows = [line for line in body if line.startswith("|")]
    return [row.split("|")[1].strip().strip("`") for row in rows[2:]]


def _doc_event_names() -> list[str]:
    names, parent = [], None
    for level, text, _ in _sections():
        if level == 2:
            parent = text
        elif level == 3 and parent == "Events":
            names.append(text.strip("`"))
    return names


def _doc_event_fields(name: str) -> list[str]:
    return _table_keys(_section(f"`{name}`"))


def _example_lines(heading: str) -> list[dict]:
    """The JSON lines in a section's code blocks, `>`/`<` markers dropped."""
    lines, in_fence, fence = [], False, ""
    for line in _section(heading):
        if line.startswith("```"):
            in_fence, fence = not in_fence, line[3:]
            continue
        if in_fence and fence != "console" and line.strip():
            lines.append(json.loads(re.sub(r"^[<>] ", "", line)))
    return lines


def test_samples_cover_every_event_type():
    assert set(SAMPLES) == set(EVENT_TYPES)


def test_doc_lists_exactly_the_event_types_in_order():
    assert _doc_event_names() == [cls.event for cls in EVENT_TYPES]


def test_common_fields_table_matches():
    assert _table_keys(_section("Common fields")) == COMMON_FIELDS


@pytest.mark.parametrize("cls", EVENT_TYPES, ids=lambda cls: cls.event)
def test_event_fields_match_the_doc_table(cls):
    body = SAMPLES[cls].to_json()
    assert list(body)[:3] == COMMON_FIELDS
    assert body["v"] == 1
    assert body["event"] == cls.event
    assert list(body)[3:] == _doc_event_fields(cls.event)


def test_error_object_table_matches():
    detail = ErrorDetail(ErrorCode.INTERNAL, "boom")
    assert list(detail.to_json()) == _table_keys(_section("The error object"))


def test_error_codes_table_matches_the_enum():
    assert _table_keys(_section("Error codes")) == [code.value for code in ErrorCode]


def test_skip_reasons_table_matches_the_enum():
    assert _table_keys(_section("Skip reasons")) == [reason.value for reason in SkipReason]


def test_job_table_matches():
    assert list(Job(inputs=(Path("a.wav"),)).to_json()) == _table_keys(_section("The job"))


def test_exit_codes_table_matches_the_enum():
    assert _table_keys(_section("Exit codes")) == [str(code.value) for code in ExitCode]


def _check_event_line(line: dict) -> None:
    assert line["v"] == 1
    assert list(line)[:3] == COMMON_FIELDS
    assert list(line)[3:] == _doc_event_fields(line["event"])
    if "error" in line:
        assert list(line["error"]) == _table_keys(_section("The error object"))
        assert line["error"]["code"] in {code.value for code in ErrorCode}


def _check_runs_add_up(events: list[dict]) -> None:
    runs: dict[str | None, list[dict]] = defaultdict(list)
    for event in events:
        runs[event["id"]].append(event)
        if event["event"] == "run_finished":
            run = runs.pop(event["id"])
            inputs = run[0]["inputs"]
            assert run[0]["event"] == "run_started"
            counts = [e["event"] for e in run]
            assert counts.count("file_finished") == event["succeeded"]
            assert counts.count("file_skipped") == event["skipped"]
            assert counts.count("file_failed") == event["failed"]
            assert event["succeeded"] + event["skipped"] + event["failed"] == len(inputs)


def test_cli_example_matches_the_tables():
    events = _example_lines("Example: a two-file CLI run")
    assert len(events[0]["inputs"]) == 2
    for line in events:
        _check_event_line(line)
        assert line["id"] is None
    _check_runs_add_up(events)


def test_serve_example_matches_the_tables():
    lines = _example_lines("Example: a serve session")
    ops = set(_table_keys(_section("Serve requests")))
    requests = [line for line in lines if "op" in line]
    events = [line for line in lines if "event" in line]
    assert len(requests) + len(events) == len(lines)
    for request in requests:
        assert request["v"] == 1
        if request["op"] == "transcribe":
            job = Job.from_json(request)
            assert set(request) - {"v", "op", "id"} == set(job.to_json())
        elif request["op"] in ("cancel", "pause"):
            assert request["id"]
    assert {r["op"] for r in requests} >= ops
    for line in events:
        _check_event_line(line)
    job_events = [e for e in events if e["event"] not in ("pong", "error")]
    assert all(e["id"] for e in job_events)
    _check_runs_add_up(job_events)


def test_paths_and_errors_serialise_to_plain_json():
    assert SAMPLES[RunStarted].to_json()["inputs"] == ["a.wav", "b.m4a"]
    assert SAMPLES[FileFailed].to_json()["error"] == {"code": "unreadable_audio", "message": "bad"}
    assert SAMPLES[FileSkipped].to_json()["reason"] == "output_exists"
    assert SAMPLES[ErrorReply].to_json()["id"] == "job-9"
    assert SAMPLES[Pong].to_json() == {"v": 1, "event": "pong", "id": None}


def test_to_line_is_compact_json_on_one_line():
    event = FileStarted(
        id="job-1", index=0, input=Path("Für Elise.wav"), output=Path("out.mid"), duration_seconds=1
    )
    line = event.to_line()
    assert "\n" not in line
    assert ": " not in line
    assert "Für Elise" in line
    assert json.loads(line) == event.to_json()


def test_events_are_frozen():
    with pytest.raises(dataclasses.FrozenInstanceError):
        SAMPLES[ModelLoaded].seconds = 1.0  # type: ignore[misc]


def test_job_coerces_paths_and_defaults():
    job = Job(inputs=["a.wav"], out_dir="midi")  # type: ignore[arg-type]
    assert job.inputs == (Path("a.wav"),)
    assert job.out_dir == Path("midi")
    assert job.to_json() == {
        "inputs": ["a.wav"],
        "out_dir": "midi",
        "force": False,
        "device": "auto",
    }


@pytest.mark.parametrize(
    "kwargs",
    [{"inputs": ()}, {"inputs": (Path("a.wav"),), "device": "tpu"}],
    ids=["empty", "device"],
)
def test_job_rejects_bad_values(kwargs):
    with pytest.raises(ValueError):
        Job(**kwargs)


def test_job_from_json_round_trips_and_ignores_unknown_fields():
    job = Job(inputs=(Path("a.wav"),), out_dir=Path("midi"), force=True, device="cpu")
    request = {"v": 1, "op": "transcribe", "id": "job-1", "extra": 1, **job.to_json()}
    assert Job.from_json(request) == job
    assert Job.from_json({"inputs": ["a.wav"]}) == Job(inputs=(Path("a.wav"),))


@pytest.mark.parametrize(
    "data",
    [
        {},
        {"inputs": "a.wav"},
        {"inputs": ["a.wav"], "out_dir": 3},
        {"inputs": ["a.wav"], "force": "yes"},
        {"inputs": ["a.wav"], "device": None},
    ],
)
def test_job_from_json_rejects_bad_types(data):
    with pytest.raises(ValueError):
        Job.from_json(data)


@pytest.mark.parametrize(
    ("failures", "expected"),
    [
        ([], ExitCode.OK),
        ([ErrorCode.UNREADABLE_AUDIO], ExitCode.FILE_FAILED),
        ([ErrorCode.CANCELLED, ErrorCode.MODEL_UNAVAILABLE], ExitCode.ENVIRONMENT),
        ([ErrorCode.DEVICE_UNAVAILABLE], ExitCode.ENVIRONMENT),
    ],
)
def test_exit_code_for_run(failures, expected):
    assert ExitCode.for_run(failures) is expected


def test_transcribe_error_carries_its_detail():
    error = TranscribeError(ErrorCode.UNSUPPORTED_FORMAT, "can't decode x.ape")
    assert str(error) == "can't decode x.ape"
    assert error.detail == ErrorDetail(ErrorCode.UNSUPPORTED_FORMAT, "can't decode x.ape")
