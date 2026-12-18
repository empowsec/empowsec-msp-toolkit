"""``seats``: show, set, sync and reconcile seat allocations with the contracts in your PSA."""

from __future__ import annotations

import argparse
import csv
import io
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from empowsec import APIError, AuthenticationError
from empowsec.models import PartnerCompany

from ..context import SEAT_LIMIT_TYPES, Context, normalize_name, seat_limit_type
from ..errors import CliError, ConfigError, ExitCode
from ..mapping import PsaMapping, load_mapping

COMPANY_COLUMN_CANDIDATES = (
    "company",
    "company name",
    "client",
    "client name",
    "customer",
    "customer name",
    "account",
    "account name",
    "company_name",
)
PSA_ID_COLUMN_CANDIDATES = ("psa id", "account id", "customer id", "client id", "company identifier", "identifier")
EMPOWSEC_ID_COLUMN_CANDIDATES = ("empowsec company id", "empowsec id")
SEATS_COLUMN_CANDIDATES = ("seats", "contracted seats", "quantity", "qty", "licenses", "licences", "units")

RECONCILE_COLUMNS = [
    "psa_company",
    "psa_id",
    "company_id",
    "company_name",
    "status",
    "psa_seats",
    "seat_limit",
    "seat_limit_type",
    "seats_used",
    "delta",
    "over_contract",
    "action",
    "result",
]


def add_parsers(subparsers: Any, common: argparse.ArgumentParser) -> None:
    seats = subparsers.add_parser("seats", help="Seat pool and seat allocations.")
    actions = seats.add_subparsers(dest="action", required=True, metavar="ACTION")

    show = actions.add_parser(
        "show", parents=[common], help="Your seat pool, one company's seats, or every company's seats."
    )
    show.add_argument("company", nargs="?", help="Company ID or exact name (leave out for the pool summary).")
    show.add_argument("--per-company", action="store_true", help="Every company's seats (usage report).")
    show.set_defaults(handler=show_seats)

    set_ = actions.add_parser("set", parents=[common], help="Change one company's seat allocation.")
    set_.add_argument("company", help="Company ID or exact name.")
    set_.add_argument("--limit", type=int, help="New seat limit (0 or more; not needed for --type unlimited).")
    set_.add_argument("--type", choices=SEAT_LIMIT_TYPES, help="Limit type (default: keep the current one).")
    set_.add_argument("--dry-run", action="store_true", help="Show the change without making it.")
    set_.set_defaults(handler=set_seats)

    sync = actions.add_parser("sync", parents=[common], help="Recount the seats in use.")
    target = sync.add_mutually_exclusive_group(required=True)
    target.add_argument("company", nargs="?", help="Company ID or exact name.")
    target.add_argument("--all", action="store_true", help="Every company that is not suspended.")
    sync.set_defaults(handler=sync_seats)

    reconcile = actions.add_parser(
        "reconcile",
        parents=[common],
        help="Compare contracted seats from a PSA CSV export with EmpowSec allocations.",
        description=(
            "Reads contracted seats per client from a CSV export of your PSA, compares them with the seat "
            "limits in EmpowSec and prints the differences. --apply sets the EmpowSec limits to the PSA "
            "figures. Rows for the same client are added up."
        ),
    )
    reconcile.add_argument("--from", dest="source", required=True, metavar="CSV", help="CSV export of the PSA.")
    reconcile.add_argument("--mapping", help="Mapping file (PSA names and IDs of EmpowSec companies).")
    reconcile.add_argument("--company-column", help="Column with the client name (default: detected).")
    reconcile.add_argument("--psa-id-column", help="Column with the PSA's client ID (default: detected).")
    reconcile.add_argument(
        "--empowsec-id-column", help="Column with the EmpowSec company ID (default: empowsec_company_id)."
    )
    reconcile.add_argument("--seats-column", help="Column with the contracted seats (default: detected).")
    reconcile.add_argument("--delimiter", help="CSV delimiter (default: detected from , ; or tab).")
    reconcile.add_argument("--apply", action="store_true", help="Set the EmpowSec limits to the PSA figures.")
    reconcile.add_argument(
        "--type", choices=("hard", "soft"), help="Limit type for changed companies (default: keep the current one)."
    )
    reconcile.add_argument(
        "--ignore-unlisted", action="store_true", help="Do not list EmpowSec companies that are not in the CSV."
    )
    reconcile.add_argument(
        "--fail-on-diff", action="store_true", help="Exit with code 10 when differences remain (for monitoring)."
    )
    reconcile.set_defaults(handler=reconcile_seats)


# show / set / sync ---------------------------------------------------------------------------------


def show_seats(ctx: Context, args: argparse.Namespace) -> ExitCode:
    if args.company and args.per_company:
        raise CliError("Give a company or --per-company, not both.", ExitCode.USAGE)
    if args.company:
        ctx.object(ctx.client.companies.seats.get(ctx.company_id(args.company)))
    elif args.per_company:
        report = ctx.client.reports.usage()
        rows = [
            {
                "company_id": company["id"],
                "company_name": company["name"],
                "status": company["status"],
                "seat_limit_type": company["seats"]["limit_type"],
                "seat_limit": company["seats"]["limit"],
                "seats_used": company["seats"]["used"],
                "utilization_percent": company["seats"]["utilization_percent"],
            }
            for company in report["companies"]
        ]
        ctx.rows(rows)
    else:
        ctx.object(ctx.client.seats.summary())
    return ExitCode.OK


def set_seats(ctx: Context, args: argparse.Namespace) -> ExitCode:
    company_id = ctx.company_id(args.company)
    current = ctx.client.companies.seats.get(company_id)
    limit_type = args.type or current["seat_limit_type"]
    if limit_type is None:
        raise CliError("The company has no seat limit type yet: pass --type hard, soft or unlimited.", ExitCode.USAGE)
    if limit_type != "unlimited" and args.limit is None:
        raise CliError("--limit is required unless --type is unlimited.", ExitCode.USAGE)
    if args.limit is not None and args.limit < 0:
        raise CliError("--limit cannot be negative.", ExitCode.USAGE)
    if args.dry_run:
        ctx.object(
            {
                "company_id": company_id,
                "company_name": current["company_name"],
                "seat_limit": current["seat_limit"],
                "seat_limit_type": current["seat_limit_type"],
                "new_seat_limit": args.limit if limit_type != "unlimited" else None,
                "new_seat_limit_type": limit_type,
                "seats_used": current["seats_used"],
                "dry_run": True,
            }
        )
        return ExitCode.OK
    if args.limit is not None and current["seats_used"] is not None and args.limit < current["seats_used"]:
        ctx.note(
            f"Note: {current['seats_used']} seats are in use, more than the new limit of {args.limit}. "
            "With a hard limit the company cannot add users until it is under the limit again."
        )
    allocation = ctx.client.companies.seats.update(
        company_id,
        seat_limit_type=seat_limit_type(limit_type),
        seat_limit=args.limit if limit_type != "unlimited" else None,
    )
    ctx.object(allocation)
    return ExitCode.OK


def sync_seats(ctx: Context, args: argparse.Namespace) -> ExitCode:
    if not args.all:
        ctx.object(ctx.client.companies.seats.sync(ctx.company_id(args.company)))
        return ExitCode.OK
    rows: list[dict[str, Any]] = []
    failed = False
    for company in ctx.all_companies():
        row: dict[str, Any] = {"company_id": company["id"], "company_name": company["name"]}
        if company["status"] == "suspended":
            rows.append({**row, "seats_used": company["seats_used"], "result": "skipped: suspended"})
            continue
        try:
            synced = ctx.client.companies.seats.sync(int(company["id"]))
        except AuthenticationError:
            raise
        except APIError as error:
            failed = True
            rows.append({**row, "seats_used": company["seats_used"], "result": f"failed: {_reason(error)}"})
            continue
        rows.append({**row, "seats_used": synced["seats_used"], "result": "synced"})
    ctx.rows(rows, ["company_id", "company_name", "seats_used", "result"])
    return ExitCode.PARTIAL if failed else ExitCode.OK


def _reason(error: APIError) -> str:
    return f"{error.code or error.status_code} {error.message}".strip()


# reconcile ----------------------------------------------------------------------------------------


@dataclass
class PsaLine:
    line: int
    seats: int
    company: str | None = None
    psa_id: str | None = None
    empowsec_id: int | None = None


@dataclass
class Contract:
    """The contracted seats of one EmpowSec company (or of one unmatched PSA client)."""

    psa_company: str | None
    psa_id: str | None
    seats: int = 0
    lines: list[int] = field(default_factory=list)


def _header_key(name: str) -> str:
    return " ".join(name.replace("_", " ").replace("-", " ").split()).casefold()


def _pick_column(
    headers: Sequence[str], wanted: str | None, candidates: Sequence[str], label: str, *, required: bool
) -> str | None:
    keys = {_header_key(header): header for header in headers}
    if wanted:
        header = keys.get(_header_key(wanted))
        if header is None:
            raise ConfigError(f"The CSV has no column {wanted!r} (columns: {', '.join(headers)}).")
        return header
    for candidate in candidates:
        if candidate in keys:
            return keys[candidate]
    if required:
        raise ConfigError(
            f"Cannot find the {label} column in the CSV (columns: {', '.join(headers)}); "
            f"name it with --{label.replace(' ', '-')}-column."
        )
    return None


_SEATS_PATTERN = re.compile(r"(\d+)(?:[.,]0+)?")


def _parse_seats(value: str, line: int) -> int:
    """A whole number of seats; PSA exports often write quantities as ``25.00`` or ``25,00``."""
    match = _SEATS_PATTERN.fullmatch(value.strip())
    if not match:
        raise ConfigError(f"Line {line}: {value!r} is not a whole, non-negative number of seats.")
    return int(match.group(1))


def read_psa_csv(
    path: str,
    *,
    company_column: str | None = None,
    psa_id_column: str | None = None,
    empowsec_id_column: str | None = None,
    seats_column: str | None = None,
    delimiter: str | None = None,
) -> list[PsaLine]:
    """Read the PSA export. Accepts a UTF-8 BOM (Excel), and ``,`` ``;`` or tab as the delimiter."""
    file = Path(path).expanduser()
    try:
        content = file.read_text(encoding="utf-8-sig")
    except OSError as error:
        raise ConfigError(f"Cannot read {file}: {error.strerror or error}") from error
    except UnicodeDecodeError:
        raise ConfigError(f"{file} is not UTF-8 text; export the CSV as UTF-8.") from None
    if delimiter is None:
        try:
            delimiter = csv.Sniffer().sniff(content[:4096], delimiters=",;\t").delimiter
        except csv.Error:
            delimiter = ","
    reader = csv.DictReader(io.StringIO(content), delimiter=delimiter)
    headers = [header for header in (reader.fieldnames or []) if header is not None]
    if not headers:
        raise ConfigError(f"{file} is empty.")
    seats_col = _pick_column(headers, seats_column, SEATS_COLUMN_CANDIDATES, "seats", required=True)
    company_col = _pick_column(headers, company_column, COMPANY_COLUMN_CANDIDATES, "company", required=False)
    psa_id_col = _pick_column(headers, psa_id_column, PSA_ID_COLUMN_CANDIDATES, "psa id", required=False)
    empowsec_col = _pick_column(
        headers, empowsec_id_column, EMPOWSEC_ID_COLUMN_CANDIDATES, "empowsec id", required=False
    )
    if not (company_col or psa_id_col or empowsec_col):
        raise ConfigError(
            f"Cannot find a client column in the CSV (columns: {', '.join(headers)}); "
            "name it with --company-column, --psa-id-column or --empowsec-id-column."
        )
    lines: list[PsaLine] = []
    for index, record in enumerate(reader, start=2):
        raw_seats = (record.get(seats_col or "") or "").strip()
        values = [(record.get(col) or "").strip() for col in (company_col, psa_id_col, empowsec_col) if col]
        if not raw_seats and not any(values):
            continue  # blank line
        raw_empowsec = (record.get(empowsec_col) or "").strip() if empowsec_col else ""
        if raw_empowsec and not raw_empowsec.isdigit():
            raise ConfigError(f"Line {index}: {raw_empowsec!r} is not an EmpowSec company ID.")
        lines.append(
            PsaLine(
                line=index,
                seats=_parse_seats(raw_seats or "0", index),
                company=((record.get(company_col) or "").strip() or None) if company_col else None,
                psa_id=((record.get(psa_id_col) or "").strip() or None) if psa_id_col else None,
                empowsec_id=int(raw_empowsec) if raw_empowsec else None,
            )
        )
    return lines


def _match(line: PsaLine, mapping: PsaMapping, by_name: dict[str, list[PartnerCompany]]) -> int | None:
    if line.empowsec_id is not None:
        return line.empowsec_id
    if line.psa_id:
        mapped = mapping.company_by_psa_id(line.psa_id)
        if mapped:
            return mapped.company_id
    if line.company:
        mapped = mapping.company_by_psa_name(line.company)
        if mapped:
            return mapped.company_id
        candidates = by_name.get(normalize_name(line.company), [])
        if len(candidates) == 1:
            return int(candidates[0]["id"])
    return None


def reconcile_seats(ctx: Context, args: argparse.Namespace) -> ExitCode:
    mapping = load_mapping(args.mapping or ctx.profile.mapping)
    lines = read_psa_csv(
        args.source,
        company_column=args.company_column,
        psa_id_column=args.psa_id_column,
        empowsec_id_column=args.empowsec_id_column,
        seats_column=args.seats_column,
        delimiter=args.delimiter,
    )
    companies = ctx.all_companies()
    by_id = {int(company["id"]): company for company in companies}
    by_name: dict[str, list[PartnerCompany]] = {}
    for company in companies:
        by_name.setdefault(normalize_name(str(company["name"])), []).append(company)

    contracts: dict[int, Contract] = {}
    unmatched: list[Contract] = []
    for line in lines:
        company_id = _match(line, mapping, by_name)
        if company_id is None or company_id not in by_id:
            unmatched.append(Contract(line.company, line.psa_id, line.seats, [line.line]))
            continue
        contract = contracts.setdefault(company_id, Contract(line.company, line.psa_id))
        contract.seats += line.seats
        contract.lines.append(line.line)

    rows: list[dict[str, Any]] = []
    failures = 0
    for company_id, contract in contracts.items():
        company = by_id[company_id]
        row = _compare(company, contract)
        if row["status"] in ("differs", "unlimited") and args.apply:
            failures += _apply(ctx, row, args.type)
        rows.append(row)
    for contract in unmatched:
        rows.append(
            {
                "psa_company": contract.psa_company,
                "psa_id": contract.psa_id,
                "status": "unmatched",
                "psa_seats": contract.seats,
                "action": "add the client to the mapping file",
                "result": f"no EmpowSec company found (CSV line {contract.lines[0]})",
            }
        )
    if not args.ignore_unlisted:
        for company in companies:
            if int(company["id"]) not in contracts:
                rows.append(
                    {
                        "company_id": company["id"],
                        "company_name": company["name"],
                        "status": "not_in_psa",
                        "seat_limit": company["seat_limit"],
                        "seat_limit_type": company["seat_limit_type"],
                        "seats_used": company["seats_used"],
                        "action": "check the contract",
                    }
                )
    ctx.rows(rows, RECONCILE_COLUMNS)
    if failures:
        return ExitCode.PARTIAL
    remaining = sum(
        1 for row in rows if row["status"] in ("differs", "unlimited", "unmatched") and row.get("result") != "applied"
    )
    if args.fail_on_diff and remaining:
        return ExitCode.DIFFERENCES
    return ExitCode.OK


def _compare(company: PartnerCompany, contract: Contract) -> dict[str, Any]:
    limit = company["seat_limit"]
    limit_type = company["seat_limit_type"]
    used = company["seats_used"]
    row: dict[str, Any] = {
        "psa_company": contract.psa_company,
        "psa_id": contract.psa_id,
        "company_id": company["id"],
        "company_name": company["name"],
        "psa_seats": contract.seats,
        "seat_limit": limit,
        "seat_limit_type": limit_type,
        "seats_used": used,
        "over_contract": bool(used is not None and used > contract.seats),
        "action": "",
        "result": "",
    }
    if limit_type == "unlimited":
        row.update(status="unlimited", action="pass --type hard or soft to set a limit")
    elif limit != contract.seats:
        row.update(status="differs", delta=contract.seats - (limit or 0), action=f"set limit to {contract.seats}")
    else:
        row.update(status="in_sync", delta=0)
    return row


def _apply(ctx: Context, row: dict[str, Any], forced_type: str | None) -> int:
    """Set one company's limit to the PSA figure; returns 1 when it failed."""
    limit_type = forced_type or row["seat_limit_type"] or "hard"
    if limit_type == "unlimited":
        row["result"] = "skipped: unlimited (pass --type)"
        return 0
    if row["seat_limit_type"] == "unlimited":
        row["action"] = f"set {limit_type} limit to {row['psa_seats']}"
    try:
        ctx.client.companies.seats.update(
            int(row["company_id"]), seat_limit_type=seat_limit_type(limit_type), seat_limit=int(row["psa_seats"])
        )
    except AuthenticationError:
        raise
    except APIError as error:
        row["result"] = f"failed: {_reason(error)}"
        return 1
    row["result"] = "applied"
    return 0
