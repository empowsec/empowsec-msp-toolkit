"""``usage export``: one billing line per client company, for import into your PSA.

The Partner API usage report is a snapshot of the current seat allocation and use; it takes no date
range. ``--month`` labels the lines with the billing period they are for. Run the export on a schedule
(for example on the first day of each month for the month before) and keep the files.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
from pathlib import Path
from typing import Any, TextIO

from ..context import Context
from ..errors import CliError, ConfigError, ExitCode
from ..mapping import QUANTITY_RULES, PsaMapping, load_mapping
from ..output import render_rows

USAGE_COLUMNS = [
    "billing_month",
    "company_id",
    "company_name",
    "status",
    "psa_id",
    "psa_name",
    "agreement",
    "product_code",
    "quantity",
    "quantity_rule",
    "seat_limit_type",
    "seat_limit",
    "seats_used",
    "active_users",
    "utilization_percent",
    "snapshot_at",
]
_MONTH = re.compile(r"(\d{4})-(0[1-9]|1[0-2])")


def add_parsers(subparsers: Any, common: argparse.ArgumentParser) -> None:
    usage = subparsers.add_parser("usage", help="Usage export for PSA billing.")
    actions = usage.add_subparsers(dest="action", required=True, metavar="ACTION")
    export = actions.add_parser(
        "export",
        parents=[common],
        help="One billing line per client company (CSV or JSON).",
        description=(
            "Exports seats per client company from the usage report, with PSA product codes from a mapping "
            "file. The report is a snapshot taken now; --month labels the billing period. "
            "Output: CSV unless --format json or table."
        ),
    )
    export.add_argument("--month", help="Billing month YYYY-MM (default: the current month, UTC).")
    export.add_argument("--mapping", help="Mapping file with product codes and PSA identifiers.")
    export.add_argument(
        "--quantity",
        choices=QUANTITY_RULES,
        help="What is billed: seats_used (default), seat_limit, max (the larger of both) or active_users.",
    )
    export.add_argument(
        "--active-users",
        action="store_true",
        help="Also count the active users of each company (one extra request per company).",
    )
    export.add_argument("--skip-suspended", action="store_true", help="Leave suspended companies out.")
    export.add_argument("--skip-zero", action="store_true", help="Leave out lines with a quantity of 0.")
    export.add_argument("--out", help="Write to this file instead of standard output.")
    export.set_defaults(handler=export_usage)


def billing_month(value: str | None, today: dt.date) -> str:
    if value is None:
        return f"{today.year:04d}-{today.month:02d}"
    if not _MONTH.fullmatch(value):
        raise CliError(f"--month must look like 2026-12, got {value!r}.", ExitCode.USAGE)
    return value


def _quantity(rule: str, limit: int | None, used: int | None, active: int | None) -> int | None:
    if rule == "seat_limit":
        return limit
    if rule == "max":
        return max(limit or 0, used or 0)
    if rule == "active_users":
        return active
    return used


def build_lines(
    report: dict[str, Any],
    mapping: PsaMapping,
    *,
    month: str,
    snapshot_at: str,
    quantity_rule: str | None,
    active_users: dict[int, int] | None,
    skip_suspended: bool,
    skip_zero: bool,
) -> list[dict[str, Any]]:
    lines: list[dict[str, Any]] = []
    skip_statuses = set(mapping.skip_statuses) | ({"suspended"} if skip_suspended else set())
    for company in report.get("companies", []):
        company_id = int(company["id"])
        settings = mapping.for_company(company_id)
        status = company.get("status")
        if settings.skip or (status is not None and str(status).casefold() in skip_statuses):
            continue
        seats = company.get("seats") or {}
        rule = quantity_rule or settings.quantity or mapping.quantity
        active = active_users.get(company_id) if active_users is not None else None
        quantity = _quantity(rule, seats.get("limit"), seats.get("used"), active)
        if skip_zero and not quantity:
            continue
        lines.append(
            {
                "billing_month": month,
                "company_id": company_id,
                "company_name": company.get("name"),
                "status": status,
                "psa_id": settings.psa_id,
                "psa_name": settings.psa_name or company.get("name"),
                "agreement": settings.agreement,
                "product_code": settings.product_code or mapping.default_product_code,
                "quantity": quantity,
                "quantity_rule": rule,
                "seat_limit_type": seats.get("limit_type"),
                "seat_limit": seats.get("limit"),
                "seats_used": seats.get("used"),
                "active_users": active,
                "utilization_percent": seats.get("utilization_percent"),
                "snapshot_at": snapshot_at,
            }
        )
    return lines


def export_usage(ctx: Context, args: argparse.Namespace) -> ExitCode:
    now = dt.datetime.now(dt.timezone.utc).replace(microsecond=0)
    month = billing_month(args.month, now.date())
    if month > f"{now.year:04d}-{now.month:02d}":
        raise CliError(f"--month {month} is in the future.", ExitCode.USAGE)
    mapping = load_mapping(args.mapping or ctx.profile.mapping)
    rule = args.quantity
    needs_active = args.active_users or rule == "active_users" or (rule is None and mapping.uses_active_users())

    usage_report = ctx.client.reports.usage()
    report: dict[str, Any] = dict(usage_report)
    active_users: dict[int, int] | None = None
    if needs_active:
        active_users = {}
        for company in usage_report["companies"]:
            page = ctx.client.companies.users.list(int(company["id"]), active=True, per_page=1)
            active_users[int(company["id"])] = page.total
    lines = build_lines(
        report,
        mapping,
        month=month,
        snapshot_at=now.isoformat().replace("+00:00", "Z"),
        quantity_rule=rule,
        active_users=active_users,
        skip_suspended=args.skip_suspended,
        skip_zero=args.skip_zero,
    )
    fmt = ctx.explicit_output or "csv"
    columns = [c for c in USAGE_COLUMNS if c != "active_users" or active_users is not None]

    def write(stream: TextIO) -> None:
        if fmt == "json":
            document = {
                "billing_month": month,
                "snapshot_at": now.isoformat().replace("+00:00", "Z"),
                "summary": report.get("summary"),
                "true_up": report.get("true_up"),
                "lines": [{key: line[key] for key in columns} for line in lines],
            }
            stream.write(json.dumps(document, indent=2) + "\n")
        else:
            render_rows(lines, fmt, stream, columns)

    if args.out:
        path = Path(args.out).expanduser()
        try:
            with path.open("w", encoding="utf-8", newline="") as handle:
                write(handle)
        except OSError as error:
            raise ConfigError(f"Cannot write {path}: {error.strerror or error}") from error
        ctx.note(f"Wrote {len(lines)} lines for {month} to {path}.")
    else:
        write(ctx.stdout)
    return ExitCode.OK
