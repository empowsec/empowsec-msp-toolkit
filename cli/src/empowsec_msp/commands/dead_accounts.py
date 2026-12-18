"""``dead-accounts``: addresses that keep bouncing, and what to do with them."""

from __future__ import annotations

import argparse
from collections.abc import Callable
from typing import Any

from empowsec import APIError, AuthenticationError
from empowsec.models import DeadAccountLifecycle

from ..context import Context
from ..errors import CliError, ExitCode

STATUSES = ("active", "suspected", "inactive", "removal_blocked", "removed")
LIST_COLUMNS = [
    "id",
    "status",
    "company_id",
    "company_name",
    "email",
    "user_active",
    "mail_hard_bounces",
    "phishing_bounced_campaigns",
    "inactive_at",
    "removal_due_at",
    "status_reason",
    "removal_blocked_reason",
    "actions",
]


def add_parsers(subparsers: Any, common: argparse.ArgumentParser) -> None:
    dead = subparsers.add_parser("dead-accounts", help="Dead-account findings and remediation.")
    actions = dead.add_subparsers(dest="action", required=True, metavar="ACTION")

    listing = actions.add_parser("list", parents=[common], help="List lifecycles (default: inactive and blocked).")
    listing.add_argument("--company", help="Only this company (ID or exact name).")
    listing.add_argument("--status", choices=STATUSES)
    listing.add_argument("--email", help="Partial e-mail address match.")
    listing.set_defaults(handler=list_dead_accounts)

    show = actions.add_parser("show", parents=[common], help="One lifecycle with recent evidence.")
    show.add_argument("lifecycle", type=int, help="Lifecycle ID.")
    show.set_defaults(handler=show_dead_account)

    for name, text in (
        ("reactivate", "Reset lifecycles to active (the people are reachable again)."),
        ("dismiss", "Mark lifecycles as false positives."),
        ("remove", "Remove the inactive users from their companies now (needs --confirm)."),
    ):
        parser = actions.add_parser(name, parents=[common], help=text, description=text)
        parser.add_argument("lifecycles", type=int, nargs="+", metavar="LIFECYCLE", help="Lifecycle IDs.")
        if name == "remove":
            parser.add_argument(
                "--confirm", action="store_true", help="Confirm that the users are removed from their companies."
            )
        parser.set_defaults(handler=act_on_dead_accounts, dead_action=name)


def _row(item: DeadAccountLifecycle) -> dict[str, Any]:
    data: dict[str, Any] = dict(item)
    company: dict[str, Any] = data.get("company") or {}
    user: dict[str, Any] = data.get("user") or {}
    counts: dict[str, Any] = data.get("evidence_counts") or {}
    timestamps: dict[str, Any] = data.get("timestamps") or {}
    actions: dict[str, Any] = data.get("available_actions") or {}
    return {
        "id": item["id"],
        "status": item["status"],
        "company_id": company.get("id"),
        "company_name": company.get("name"),
        "email": item.get("email"),
        "user_active": user.get("is_active"),
        "mail_hard_bounces": counts.get("mail_hard_bounces"),
        "phishing_bounced_campaigns": counts.get("phishing_bounced_campaigns"),
        "inactive_at": timestamps.get("inactive_at"),
        "removal_due_at": timestamps.get("removal_due_at"),
        "status_reason": item.get("status_reason"),
        "removal_blocked_reason": item.get("removal_blocked_reason"),
        "actions": " ".join(name for name in ("reactivate", "dismiss", "remove_now") if actions.get(name)),
    }


def list_dead_accounts(ctx: Context, args: argparse.Namespace) -> ExitCode:
    company_id = ctx.company_id(args.company) if args.company else None
    page = ctx.client.dead_accounts.list(company_id=company_id, status=args.status, email=args.email, per_page=100)
    ctx.rows([_row(item) for item in page], LIST_COLUMNS)
    return ExitCode.OK


def show_dead_account(ctx: Context, args: argparse.Namespace) -> ExitCode:
    ctx.object(ctx.client.dead_accounts.get(args.lifecycle))
    return ExitCode.OK


def act_on_dead_accounts(ctx: Context, args: argparse.Namespace) -> ExitCode:
    action: str = args.dead_action
    if action == "remove" and not args.confirm:
        raise CliError(
            "remove takes the users out of their companies at once and cannot be undone: add --confirm.",
            ExitCode.USAGE,
        )
    calls: dict[str, Callable[[int], DeadAccountLifecycle]] = {
        "reactivate": ctx.client.dead_accounts.reactivate,
        "dismiss": ctx.client.dead_accounts.dismiss,
        "remove": ctx.client.dead_accounts.remove_now,
    }
    rows: list[dict[str, Any]] = []
    failed = False
    lifecycle_ids = list(dict.fromkeys(args.lifecycles))
    for lifecycle_id in lifecycle_ids:
        try:
            result = calls[action](lifecycle_id)
        except AuthenticationError:
            raise
        except APIError as error:
            if len(lifecycle_ids) == 1:
                raise  # one ID: the normal error message and exit code
            failed = True
            reason = error.details.get("removal_blocked_reason") or error.message
            rows.append({"id": lifecycle_id, "result": f"failed: {error.code or error.status_code} {reason}"})
            continue
        row = _row(result)
        rows.append(
            {
                "id": lifecycle_id,
                "result": "done",
                "status": row["status"],
                "email": row["email"],
                "company_name": row["company_name"],
            }
        )
    ctx.rows(rows, ["id", "result", "status", "email", "company_name"])
    return ExitCode.PARTIAL if failed else ExitCode.OK
