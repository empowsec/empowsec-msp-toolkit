"""Entry point: ``empowsec-msp``."""

from __future__ import annotations

import argparse
import logging
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import TextIO

from empowsec import (
    APIConnectionError,
    APIError,
    AuthenticationError,
    ConfigurationError,
    InternalServerError,
    NotFoundError,
    PermissionDeniedError,
    RateLimitError,
)

from . import __version__
from .commands import companies, dead_accounts, onboard, profiles, reports, seats, usage
from .config import load_config
from .context import Context
from .errors import CliError, ExitCode
from .output import FORMATS

EPILOG = """\
credentials: a Partner API key (rsk_...) in EMPOWSEC_API_KEY, or a profile (empowsec-msp profile add).
exit codes: 0 ok, 2 usage, 3 configuration, 4 authentication/permission, 5 not found, 6 refused by the API,
            7 rate limited, 8 server or network error, 9 some steps failed, 10 differences (--fail-on-diff).
documentation: https://github.com/empowsec/empowsec-msp-toolkit  API: https://app.empowsec.com/docs
"""


def _common_options(*, suppress: bool) -> argparse.ArgumentParser:
    """Options accepted before and after the command. Defaults are filled in by :func:`main`."""
    default = argparse.SUPPRESS if suppress else None
    parser = argparse.ArgumentParser(add_help=False)
    group = parser.add_argument_group("common options")
    group.add_argument("-p", "--profile", default=default, help="Profile (default: EMPOWSEC_MSP_PROFILE or default).")
    group.add_argument(
        "-o", "--output", "--format", dest="output", choices=FORMATS, default=default, help="table, json or csv."
    )
    group.add_argument("--base-url", default=default, help="API origin (default https://app.empowsec.com).")
    group.add_argument("--config", default=default, help="Configuration file (default: EMPOWSEC_MSP_CONFIG).")
    group.add_argument(
        "-v", "--verbose", action="store_true", default=default, help="Log requests (credentials are redacted)."
    )
    return parser


def build_parser() -> argparse.ArgumentParser:
    common = _common_options(suppress=True)
    parser = argparse.ArgumentParser(
        prog="empowsec-msp",
        description="Tools for MSPs and partners on the empowsec Partner API.",
        epilog=EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
        parents=[common],
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    subparsers = parser.add_subparsers(dest="command", required=True, metavar="COMMAND")
    companies.add_parsers(subparsers, common)
    onboard.add_parsers(subparsers, common)
    seats.add_parsers(subparsers, common)
    usage.add_parsers(subparsers, common)
    reports.add_parsers(subparsers, common)
    dead_accounts.add_parsers(subparsers, common)
    profiles.add_parsers(subparsers, common)
    return parser


def _describe_api_error(error: APIError) -> str:
    parts = [f"HTTP {error.status_code}"]
    if error.code:
        parts.append(error.code)
    if error.request_id:
        parts.append(f"request id {error.request_id}")
    lines = [f"error: {error.message} ({', '.join(parts)})"]
    for field, messages in error.errors.items():
        for message in messages:
            lines.append(f"  {field}: {message}")
    if isinstance(error, AuthenticationError):
        lines.append("  Check the API key or OAuth client: rsk_ keys and partner OAuth clients only.")
    elif isinstance(error, PermissionDeniedError):
        if error.required_scopes:
            lines.append(f"  The credential needs one of these scopes: {', '.join(error.required_scopes)}")
        if error.code == "API_NOT_INCLUDED":
            lines.append("  API access is not part of your partner plan.")
    elif isinstance(error, RateLimitError):
        lines.append("  60 requests a minute per credential; try again later.")
    return "\n".join(lines)


def _exit_code(error: Exception) -> ExitCode:
    if isinstance(error, (AuthenticationError, PermissionDeniedError)):
        return ExitCode.AUTH
    if isinstance(error, NotFoundError):
        return ExitCode.NOT_FOUND
    if isinstance(error, RateLimitError):
        return ExitCode.RATE_LIMITED
    if isinstance(error, (InternalServerError, APIConnectionError)):
        return ExitCode.UNAVAILABLE
    if isinstance(error, APIError):
        return ExitCode.REFUSED if error.status_code < 500 else ExitCode.UNAVAILABLE
    return ExitCode.ERROR


def main(argv: Sequence[str] | None = None, *, stdout: TextIO | None = None, stderr: TextIO | None = None) -> int:
    out = stdout or sys.stdout
    err = stderr or sys.stderr
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exit_:
        return int(exit_.code or 0) if isinstance(exit_.code, int) else ExitCode.USAGE

    handler = None
    if getattr(args, "verbose", False):
        handler = logging.StreamHandler(err)
        handler.setFormatter(logging.Formatter("%(name)s: %(message)s"))
        logger = logging.getLogger("empowsec")
        logger.addHandler(handler)
        logger.setLevel(logging.DEBUG)

    ctx: Context | None = None
    try:
        config_path = getattr(args, "config", None)
        config = load_config(Path(config_path).expanduser() if config_path else None)
        ctx = Context(
            config=config,
            profile_name=getattr(args, "profile", None),
            explicit_output=getattr(args, "output", None),
            base_url=getattr(args, "base_url", None),
            stdout=out,
            stderr=err,
        )
        return int(args.handler(ctx, args))
    except CliError as error:
        err.write(f"error: {error.message}\n")
        return int(error.exit_code)
    except ConfigurationError as error:
        err.write(f"error: {error}\n")
        return int(ExitCode.CONFIG)
    except APIError as error:
        err.write(_describe_api_error(error) + "\n")
        return int(_exit_code(error))
    except APIConnectionError as error:
        err.write(f"error: no answer from the API: {error.message}\n")
        return int(ExitCode.UNAVAILABLE)
    except KeyboardInterrupt:
        err.write("interrupted\n")
        return 130
    finally:
        if ctx is not None:
            ctx.close()
        if handler is not None:
            logging.getLogger("empowsec").removeHandler(handler)
