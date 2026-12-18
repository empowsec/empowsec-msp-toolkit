"""``reports``: training, phishing, SMS and voice results per client company."""

from __future__ import annotations

import argparse
import datetime as dt
from collections.abc import Callable
from typing import Any

from empowsec import PermissionDeniedError

from ..context import Context
from ..errors import CliError, ExitCode

REPORTS = ("training", "phishing", "sms", "voice")


def _date(value: str) -> str:
    try:
        dt.date.fromisoformat(value)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{value!r} is not a date (YYYY-MM-DD)") from None
    return value


def add_parsers(subparsers: Any, common: argparse.ArgumentParser) -> None:
    reports = subparsers.add_parser("reports", help="Training and phishing results per client company.")
    kinds = reports.add_subparsers(dest="report", required=True, metavar="REPORT")
    descriptions = {
        "training": "Training assignments created in the range: completed and completion rate per company.",
        "phishing": "E-mail phishing simulations: sent, clicked and click rate per company.",
        "sms": "SMS simulations: sent, delivered, clicked per company.",
        "voice": "Voice simulations: calls placed, answered, key presses per company.",
    }
    for kind in REPORTS:
        parser = kinds.add_parser(kind, parents=[common], help=descriptions[kind], description=descriptions[kind])
        parser.add_argument(
            "--company",
            action="append",
            metavar="COMPANY",
            help="Only this company (ID or exact name); repeat for several.",
        )
        parser.add_argument("--start", type=_date, help="Start date YYYY-MM-DD (default: three months ago).")
        parser.add_argument("--end", type=_date, help="End date YYYY-MM-DD, inclusive (default: today).")
        parser.add_argument(
            "--summary", action="store_true", help="The totals across your companies instead of per company."
        )
        parser.set_defaults(handler=run_report)


def _fetch(ctx: Context, kind: str) -> Callable[..., Any]:
    reports = ctx.client.reports
    return {"training": reports.training, "phishing": reports.phishing, "sms": reports.sms, "voice": reports.voice}[
        kind
    ]


def run_report(ctx: Context, args: argparse.Namespace) -> ExitCode:
    if args.start and args.end and args.end < args.start:
        raise CliError("--end must be on or after --start.", ExitCode.USAGE)
    report = dict(_fetch(ctx, args.report)(start_date=args.start, end_date=args.end))
    date_range = report.get("date_range") or {}
    if args.summary:
        if args.company:
            raise CliError("--summary covers every company; leave out --company.", ExitCode.USAGE)
        ctx.object(
            {
                "report": args.report,
                "start": date_range.get("start"),
                "end": date_range.get("end"),
                **report.get("summary", {}),
            }
        )
        return ExitCode.OK

    names: dict[int, str] = {}
    try:
        names = {int(company["id"]): str(company["name"]) for company in ctx.all_companies()}
    except PermissionDeniedError:
        if args.company and not all(ref.strip().isdigit() for ref in args.company):
            raise
        ctx.note("Note: the credential cannot read companies (companies:read), so company names are left empty.")
    wanted = {ctx.company_id(ref) for ref in args.company} if args.company else None

    rows: list[dict[str, Any]] = []
    for item in report.get("by_company", []):
        company_id = int(item["company_id"])
        if wanted is not None and company_id not in wanted:
            continue
        rows.append(
            {
                "company_id": company_id,
                "company_name": names.get(company_id, ""),
                **{key: value for key, value in item.items() if key != "company_id"},
                "start": date_range.get("start"),
                "end": date_range.get("end"),
            }
        )
    ctx.rows(rows)
    return ExitCode.OK
