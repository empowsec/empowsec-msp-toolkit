"""``companies``: list, show, create, update, suspend and unsuspend client companies."""

from __future__ import annotations

import argparse
from typing import Any

from empowsec import NOT_GIVEN

from ..context import SEAT_LIMIT_TYPES, Context
from ..errors import CliError, ExitCode

COMPANY_COLUMNS = [
    "id",
    "name",
    "status",
    "seat_limit_type",
    "seat_limit",
    "seats_used",
    "contact_email",
    "is_own_organization",
    "created_at",
]


def add_parsers(subparsers: Any, common: argparse.ArgumentParser) -> None:
    companies = subparsers.add_parser("companies", help="List and manage client companies.")
    actions = companies.add_subparsers(dest="action", required=True, metavar="ACTION")

    listing = actions.add_parser("list", parents=[common], help="List companies (every page).")
    listing.add_argument("--search", help="Partial match on the company name.")
    listing.add_argument("--status", help="For example active or suspended.")
    listing.set_defaults(handler=list_companies)

    show = actions.add_parser("show", parents=[common], help="One company with contact and suspension details.")
    show.add_argument("company", help="Company ID or exact name.")
    show.set_defaults(handler=show_company)

    create = actions.add_parser("create", parents=[common], help="Create a company.")
    create.add_argument("--name", required=True)
    create.add_argument("--contact-email", required=True)
    create.add_argument("--seat-limit-type", required=True, choices=SEAT_LIMIT_TYPES)
    create.add_argument("--seat-limit", type=int, help="Seats (at least 1; ignored for unlimited).")
    create.add_argument("--phone")
    create.add_argument("--website")
    create.add_argument("--industry")
    create.set_defaults(handler=create_company)

    update = actions.add_parser(
        "update", parents=[common], help="Change a company; only the options you give are sent."
    )
    update.add_argument("company", help="Company ID or exact name.")
    update.add_argument("--name")
    update.add_argument("--contact-email")
    update.add_argument("--phone", help='Phone number ("" clears it).')
    update.add_argument("--website", help='Website URL ("" clears it).')
    update.add_argument("--industry", help='Industry ("" clears it).')
    update.add_argument("--seat-limit-type", choices=SEAT_LIMIT_TYPES)
    update.add_argument("--seat-limit", type=int)
    update.set_defaults(handler=update_company)

    suspend = actions.add_parser("suspend", parents=[common], help="Suspend a company.")
    suspend.add_argument("company", help="Company ID or exact name.")
    suspend.add_argument("--reason", required=True, help="Why (up to 500 characters).")
    suspend.set_defaults(handler=suspend_company)

    unsuspend = actions.add_parser("unsuspend", parents=[common], help="Lift a suspension your account set.")
    unsuspend.add_argument("company", help="Company ID or exact name.")
    unsuspend.set_defaults(handler=unsuspend_company)


def list_companies(ctx: Context, args: argparse.Namespace) -> ExitCode:
    page = ctx.client.companies.list(search=args.search, status=args.status, per_page=100)
    ctx.rows(list(page), COMPANY_COLUMNS)
    return ExitCode.OK


def show_company(ctx: Context, args: argparse.Namespace) -> ExitCode:
    ctx.object(ctx.client.companies.get(ctx.company_id(args.company)))
    return ExitCode.OK


def create_company(ctx: Context, args: argparse.Namespace) -> ExitCode:
    if args.seat_limit_type != "unlimited" and args.seat_limit is None:
        raise CliError("--seat-limit is required unless --seat-limit-type is unlimited.", ExitCode.USAGE)
    company = ctx.client.companies.create(
        name=args.name,
        contact_email=args.contact_email,
        seat_limit_type=args.seat_limit_type,
        seat_limit=args.seat_limit if args.seat_limit is not None else NOT_GIVEN,
        phone=args.phone if args.phone is not None else NOT_GIVEN,
        website=args.website if args.website is not None else NOT_GIVEN,
        industry=args.industry if args.industry is not None else NOT_GIVEN,
    )
    ctx.object(company)
    return ExitCode.OK


def _clearable(value: str | None) -> Any:
    if value is None:
        return NOT_GIVEN
    return value or None


def update_company(ctx: Context, args: argparse.Namespace) -> ExitCode:
    fields = {
        "name": args.name if args.name is not None else NOT_GIVEN,
        "contact_email": args.contact_email if args.contact_email is not None else NOT_GIVEN,
        "phone": _clearable(args.phone),
        "website": _clearable(args.website),
        "industry": _clearable(args.industry),
        "seat_limit_type": args.seat_limit_type if args.seat_limit_type is not None else NOT_GIVEN,
        "seat_limit": args.seat_limit if args.seat_limit is not None else NOT_GIVEN,
    }
    if all(value is NOT_GIVEN for value in fields.values()):
        raise CliError("Nothing to change: give at least one option, for example --name.", ExitCode.USAGE)
    company_id = ctx.company_id(args.company)
    ctx.object(ctx.client.companies.patch(company_id, **fields))
    return ExitCode.OK


def suspend_company(ctx: Context, args: argparse.Namespace) -> ExitCode:
    if len(args.reason) > 500:
        raise CliError("--reason is limited to 500 characters.", ExitCode.USAGE)
    ctx.object(ctx.client.companies.suspend(ctx.company_id(args.company), reason=args.reason))
    return ExitCode.OK


def unsuspend_company(ctx: Context, args: argparse.Namespace) -> ExitCode:
    ctx.object(ctx.client.companies.unsuspend(ctx.company_id(args.company)))
    return ExitCode.OK
