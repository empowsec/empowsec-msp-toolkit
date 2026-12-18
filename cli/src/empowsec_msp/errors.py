"""Exit codes and the error type of the command line tool."""

from __future__ import annotations

from enum import IntEnum


class ExitCode(IntEnum):
    """Process exit codes. Scripts can rely on them; they do not change within a major version."""

    OK = 0
    ERROR = 1
    """Unexpected error."""
    USAGE = 2
    """Wrong command line (unknown option, missing argument, ``remove`` without ``--confirm``)."""
    CONFIG = 3
    """Configuration problem: no credentials, unknown profile, unreadable input file."""
    AUTH = 4
    """The API refused the credential (401) or the credential lacks a scope or plan feature (403)."""
    NOT_FOUND = 5
    """A company, user or lifecycle does not exist or is not yours (404, or no match for a name)."""
    REFUSED = 6
    """The API refused the request (422 or another 4xx), for example ``INSUFFICIENT_SEATS``."""
    RATE_LIMITED = 7
    """Still rate limited (429) after the retries."""
    UNAVAILABLE = 8
    """Server error (5xx) after the retries, or no connection / timeout."""
    PARTIAL = 9
    """A batch command finished, but some of its steps failed (see the ``result`` column)."""
    DIFFERENCES = 10
    """``seats reconcile --fail-on-diff`` found differences."""


class CliError(Exception):
    """An error the tool reports with a message and an exit code, without a traceback."""

    def __init__(self, message: str, exit_code: ExitCode = ExitCode.ERROR) -> None:
        super().__init__(message)
        self.message = message
        self.exit_code = exit_code


class ConfigError(CliError):
    """A configuration problem (exit code 3)."""

    def __init__(self, message: str) -> None:
        super().__init__(message, ExitCode.CONFIG)
