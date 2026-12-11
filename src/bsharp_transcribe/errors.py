# SPDX-License-Identifier: Apache-2.0
"""Error codes, exit codes and the error a run reports for a file.

The codes are a closed set: docs/protocol.md lists them, and a reader can switch on them.
Adding a code keeps protocol v1; removing or renaming one bumps the version.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from enum import IntEnum, StrEnum
from typing import Any


class ErrorCode(StrEnum):
    """Why a file failed, or why a serve request was refused."""

    UNREADABLE_AUDIO = "unreadable_audio"
    UNSUPPORTED_FORMAT = "unsupported_format"
    OUTPUT_EXISTS = "output_exists"
    MODEL_UNAVAILABLE = "model_unavailable"
    DEVICE_UNAVAILABLE = "device_unavailable"
    CANCELLED = "cancelled"
    BAD_REQUEST = "bad_request"
    INTERNAL = "internal"

    @property
    def is_environment(self) -> bool:
        """True for a fault in the machine's setup rather than in one file."""
        return self in (ErrorCode.MODEL_UNAVAILABLE, ErrorCode.DEVICE_UNAVAILABLE)


class ExitCode(IntEnum):
    """How the CLI exits."""

    OK = 0
    FILE_FAILED = 1
    USAGE = 2
    ENVIRONMENT = 3

    @classmethod
    def for_run(cls, failures: Iterable[ErrorCode]) -> "ExitCode":
        """The exit code of a run whose failed files had these codes."""
        codes = list(failures)
        if any(code.is_environment for code in codes):
            return cls.ENVIRONMENT
        if codes:
            return cls.FILE_FAILED
        return cls.OK


@dataclass(frozen=True)
class ErrorDetail:
    """The `error` object of a `file_failed` or `error` line."""

    code: ErrorCode
    message: str

    def to_json(self) -> dict[str, Any]:
        return {"code": str(self.code), "message": self.message}


class TranscribeError(Exception):
    """Raised inside the core; the run reports it as a `file_failed` event."""

    def __init__(self, code: ErrorCode, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message

    @property
    def detail(self) -> ErrorDetail:
        return ErrorDetail(self.code, self.message)
