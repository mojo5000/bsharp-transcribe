# SPDX-License-Identifier: Apache-2.0
"""The serve worker: protocol v1 requests on stdin, each job's events on stdout.

A reader thread parses requests, so a `ping` or a `cancel` is answered while a job runs. The
calling thread runs the queued jobs one at a time, in the order received, through the batch
runner, with one engine created for the first job and kept for the rest. Every line written
is flushed at once, under a lock, so lines from the two threads never interleave. See
docs/protocol.md. Nothing here imports torch.
"""

import dataclasses
import importlib.metadata
import json
import queue
import threading
from collections.abc import Callable
from typing import Any, Protocol, TextIO

from bsharp_transcribe.engine import Engine
from bsharp_transcribe.errors import ErrorCode, ErrorDetail
from bsharp_transcribe.events import (
    DEVICES,
    PROTOCOL_VERSION,
    ErrorReply,
    Event,
    Job,
    Pong,
)
from bsharp_transcribe.runner import run

OPS = ("transcribe", "cancel", "ping", "shutdown")


class _Line(Protocol):
    def to_line(self) -> str: ...


class _LineReader(Protocol):
    def readline(self) -> str: ...


def package_version() -> str:
    """The installed version of bsharp-transcribe, for the `ready` line."""
    try:
        return importlib.metadata.version("bsharp-transcribe")
    except importlib.metadata.PackageNotFoundError:
        return "unknown"


class BadRequest(Exception):
    """A request the worker can't act on; it answers with an `error` line."""

    def __init__(self, message: str, request_id: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.request_id = request_id


@dataclasses.dataclass
class _QueuedJob:
    id: str
    job: Job
    cancelled: threading.Event = dataclasses.field(default_factory=threading.Event)


class Worker:
    """Reads requests from `stdin` and writes events to `stdout` until `shutdown` or EOF.

    `make_engine` is called once, when the first job runs. `device` is the device a job uses
    when its request doesn't name one.
    """

    def __init__(
        self,
        stdin: _LineReader,
        stdout: TextIO,
        make_engine: Callable[[], Engine],
        device: str = "auto",
        version: str | None = None,
    ) -> None:
        if device not in DEVICES:
            raise ValueError(f"device must be one of {', '.join(DEVICES)}, not {device!r}")
        self.stdin = stdin
        self.stdout = stdout
        self.make_engine = make_engine
        self.device = device
        self.version = package_version() if version is None else version
        self._engine: Engine | None = None
        self._write_lock = threading.Lock()
        self._jobs_lock = threading.Lock()
        self._live: dict[str, _QueuedJob] = {}
        self._queue: queue.Queue[_QueuedJob | None] = queue.Queue()

    def serve(self) -> int:
        """Write `ready`, run jobs until stdin ends or a `shutdown` arrives, and return 0."""
        self._write_raw(
            {"v": PROTOCOL_VERSION, "event": "ready", "id": None, "version": self.version}
        )
        reader = threading.Thread(target=self._read, name="serve-reader", daemon=True)
        reader.start()
        while (queued := self._queue.get()) is not None:
            try:
                self._run(queued)
            finally:
                with self._jobs_lock:
                    self._live.pop(queued.id, None)
        reader.join()
        return 0

    # The reader thread.

    def _read(self) -> None:
        try:
            for line in iter(self.stdin.readline, ""):
                if not line.strip():
                    continue
                try:
                    if self._handle(line) == "shutdown":
                        break
                except BadRequest as exc:
                    self._bad_request(exc.message, exc.request_id)
                except Exception as exc:
                    self._write(
                        ErrorReply(
                            error=ErrorDetail(ErrorCode.INTERNAL, f"{type(exc).__name__}: {exc}")
                        )
                    )
        finally:
            self._stop()

    def _handle(self, line: str) -> str:
        """Act on one request line and return its op."""
        try:
            request = json.loads(line)
        except json.JSONDecodeError as exc:
            raise BadRequest(f"Not a JSON line: {exc.msg}.") from None
        if not isinstance(request, dict):
            raise BadRequest("A request must be a JSON object.")
        request_id = request.get("id")
        if not isinstance(request_id, str):
            request_id = None
        version = request.get("v", PROTOCOL_VERSION)
        if version != PROTOCOL_VERSION:
            raise BadRequest(f"Unsupported protocol version {version!r}.", request_id)
        op = request.get("op")
        if op not in OPS:
            raise BadRequest(f"Unknown op {op!r}.", request_id)

        if op == "ping":
            self._write(Pong())
        elif op == "transcribe":
            self._enqueue(request, request_id)
        elif op == "cancel":
            self._cancel(request_id)
        return op

    def _enqueue(self, request: dict[str, Any], request_id: str | None) -> None:
        if not request_id:
            raise BadRequest("A transcribe request needs a string id.", request_id)
        try:
            job = Job.from_json({"device": self.device, **request})
        except ValueError as exc:
            raise BadRequest(f"Bad job: {exc}.", request_id) from None
        with self._jobs_lock:
            if request_id in self._live:
                raise BadRequest(f"Job {request_id!r} is already queued or running.", request_id)
            queued = _QueuedJob(request_id, job)
            self._live[request_id] = queued
            self._queue.put(queued)

    def _cancel(self, request_id: str | None) -> None:
        if request_id is None:
            raise BadRequest("A cancel request needs a string id.")
        with self._jobs_lock:
            queued = self._live.get(request_id)
        if queued is None:
            raise BadRequest(f"No job {request_id!r} is queued or running.", request_id)
        queued.cancelled.set()

    def _stop(self) -> None:
        """Cancel every live job and let the job loop finish once the queue drains."""
        with self._jobs_lock:
            for queued in self._live.values():
                queued.cancelled.set()
            self._queue.put(None)

    # The job loop.

    def _run(self, queued: _QueuedJob) -> None:
        def on_event(event: Event) -> None:
            self._write(dataclasses.replace(event, id=queued.id))

        try:
            # Creating the engine is cheap; the runner loads it on the first file that needs it.
            if self._engine is None:
                self._engine = self.make_engine()
            run(queued.job, self._engine, on_event, cancelled=queued.cancelled.is_set)
        except Exception as exc:
            self._write(
                ErrorReply(
                    id=queued.id,
                    error=ErrorDetail(ErrorCode.INTERNAL, f"{type(exc).__name__}: {exc}"),
                )
            )

    # Output.

    def _bad_request(self, message: str, request_id: str | None) -> None:
        self._write(ErrorReply(id=request_id, error=ErrorDetail(ErrorCode.BAD_REQUEST, message)))

    def _write(self, line: _Line) -> None:
        self._write_text(line.to_line())

    def _write_raw(self, body: dict[str, Any]) -> None:
        self._write_text(json.dumps(body, ensure_ascii=False, separators=(",", ":")))

    def _write_text(self, text: str) -> None:
        with self._write_lock:
            self.stdout.write(text + "\n")
            self.stdout.flush()
