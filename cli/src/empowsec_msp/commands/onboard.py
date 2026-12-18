"""``onboard``: create a client company, its seats and its first admin users in one step.

Safe to run again: a company that already exists (same name) is not created twice, its seat allocation
is only changed when it differs, and admins that are already members are left as they are. ``--dry-run``
only reads and prints what would happen.

The client file (YAML) holds one client or a list under ``clients``::

    clients:
      - name: Acme Example Ltd
        contact_email: it@acme.example.com
        seat_limit_type: hard        # hard | soft | unlimited
        seats: 50
        industry: Manufacturing      # optional: phone, website, industry
        admins:
          - name: Jane Example
            email: jane.example@acme.example.com

Passwords never go in the file. New admins get the password from the environment variable named by
``--admin-password-env``, or a random one they replace with "Forgot password" (or single sign-on).
"""

from __future__ import annotations

import argparse
import os
import secrets
import string
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml
from empowsec import NOT_GIVEN, APIError, AuthenticationError, ErrorCode, InvitationSentError

from ..context import SEAT_LIMIT_TYPES, Context, seat_limit_type
from ..errors import CliError, ConfigError, ExitCode

ADMIN_ROLE = "Company Admin"
COLUMNS = ["client", "step", "target", "result", "detail"]


@dataclass
class AdminSpec:
    name: str
    email: str
    job_title: str | None = None
    department: str | None = None


@dataclass
class ClientSpec:
    name: str
    contact_email: str
    seat_limit_type: str
    seats: int | None = None
    phone: str | None = None
    website: str | None = None
    industry: str | None = None
    admins: list[AdminSpec] = field(default_factory=list)


def add_parsers(subparsers: Any, common: argparse.ArgumentParser) -> None:
    parser = subparsers.add_parser(
        "onboard",
        parents=[common],
        help="Create a client company with seats and first admins (idempotent).",
        description=(__doc__ or "").split("\n\n")[1].replace("\n", " "),
    )
    parser.add_argument("--file", help="YAML file with one client or a list of clients.")
    parser.add_argument("--name", help="Company name.")
    parser.add_argument("--contact-email", help="Company contact e-mail address.")
    parser.add_argument("--seat-limit-type", choices=SEAT_LIMIT_TYPES, default=None, help="Default hard.")
    parser.add_argument("--seats", type=int, help="Seat limit (not needed for unlimited).")
    parser.add_argument("--phone")
    parser.add_argument("--website")
    parser.add_argument("--industry")
    parser.add_argument("--admin-name", help="First admin's name.")
    parser.add_argument("--admin-email", help="First admin's e-mail address.")
    parser.add_argument(
        "--admin-password-env",
        metavar="VARIABLE",
        help="Environment variable with the password for new admins (default: a random password).",
    )
    parser.add_argument(
        "--show-password",
        action="store_true",
        help="Print generated passwords to standard error (they are not shown otherwise).",
    )
    parser.add_argument("--dry-run", action="store_true", help="Only read, and print what would be done.")
    parser.set_defaults(handler=onboard)


# Input -----------------------------------------------------------------------------------------------


def _text(item: Mapping[str, Any], key: str, where: str, *, required: bool = False) -> str | None:
    value = item.get(key)
    if value is None or (isinstance(value, str) and not value.strip()):
        if required:
            raise ConfigError(f"{where}: {key} is required.")
        return None
    if not isinstance(value, (str, int)) or isinstance(value, bool):
        raise ConfigError(f"{where}: {key} must be text.")
    return str(value).strip()


def _client_from_mapping(item: Any, where: str) -> ClientSpec:
    if not isinstance(item, Mapping):
        raise ConfigError(f"{where}: each client must be a mapping.")
    allowed = {"name", "contact_email", "seat_limit_type", "seats", "phone", "website", "industry", "admin", "admins"}
    forbidden = sorted({"password", "admin_password"} & set(item))
    if forbidden:
        raise ConfigError(f"{where}: passwords do not belong in the file; use --admin-password-env.")
    unknown = sorted(set(item) - allowed)
    if unknown:
        raise ConfigError(f"{where}: unknown keys {', '.join(map(str, unknown))}.")
    seats = item.get("seats")
    if seats is not None and (not isinstance(seats, int) or isinstance(seats, bool)):
        raise ConfigError(f"{where}: seats must be a whole number.")
    admins_raw = item.get("admins") or ([item["admin"]] if item.get("admin") else [])
    if not isinstance(admins_raw, list):
        raise ConfigError(f"{where}: admins must be a list.")
    admins: list[AdminSpec] = []
    for index, admin in enumerate(admins_raw, start=1):
        admin_where = f"{where}, admin {index}"
        if not isinstance(admin, Mapping):
            raise ConfigError(f"{admin_where}: must be a mapping with name and email.")
        if "password" in admin:
            raise ConfigError(f"{admin_where}: passwords do not belong in the file; use --admin-password-env.")
        admins.append(
            AdminSpec(
                name=_text(admin, "name", admin_where, required=True) or "",
                email=_text(admin, "email", admin_where, required=True) or "",
                job_title=_text(admin, "job_title", admin_where),
                department=_text(admin, "department", admin_where),
            )
        )
    return _validated(
        ClientSpec(
            name=_text(item, "name", where, required=True) or "",
            contact_email=_text(item, "contact_email", where, required=True) or "",
            seat_limit_type=_text(item, "seat_limit_type", where) or "hard",
            seats=seats,
            phone=_text(item, "phone", where),
            website=_text(item, "website", where),
            industry=_text(item, "industry", where),
            admins=admins,
        ),
        where,
    )


def _validated(spec: ClientSpec, where: str) -> ClientSpec:
    if spec.seat_limit_type not in SEAT_LIMIT_TYPES:
        raise ConfigError(f"{where}: seat_limit_type must be hard, soft or unlimited.")
    if spec.seat_limit_type != "unlimited" and (spec.seats is None or spec.seats < 1):
        raise ConfigError(f"{where}: seats (1 or more) is required unless seat_limit_type is unlimited.")
    if spec.seat_limit_type == "unlimited":
        spec.seats = None
    return spec


def load_clients(path: str) -> list[ClientSpec]:
    file = Path(path).expanduser()
    try:
        data = yaml.safe_load(file.read_text(encoding="utf-8-sig"))
    except OSError as error:
        raise ConfigError(f"Cannot read {file}: {error.strerror or error}") from error
    except yaml.YAMLError as error:
        raise ConfigError(f"{file} is not valid YAML: {error}") from error
    if isinstance(data, Mapping) and "clients" in data:
        items = data["clients"]
        if not isinstance(items, list) or not items:
            raise ConfigError(f"{file}: clients must be a non-empty list.")
    elif isinstance(data, Mapping):
        items = [data]
    else:
        raise ConfigError(f"{file}: expected one client or a list under clients.")
    return [_client_from_mapping(item, f"{file}, client {index}") for index, item in enumerate(items, start=1)]


def clients_from_args(args: argparse.Namespace) -> list[ClientSpec]:
    flag_values = [
        args.name,
        args.contact_email,
        args.seat_limit_type,
        args.seats,
        args.phone,
        args.website,
        args.industry,
        args.admin_name,
        args.admin_email,
    ]
    if args.file:
        if any(value is not None for value in flag_values):
            raise CliError("Use --file or the company options, not both.", ExitCode.USAGE)
        return load_clients(args.file)
    if not args.name or not args.contact_email:
        raise CliError("Give --file, or at least --name and --contact-email.", ExitCode.USAGE)
    if bool(args.admin_name) != bool(args.admin_email):
        raise CliError("Give --admin-name and --admin-email together.", ExitCode.USAGE)
    limit_type = args.seat_limit_type or "hard"
    if limit_type != "unlimited" and (args.seats is None or args.seats < 1):
        raise CliError("--seats (1 or more) is required unless --seat-limit-type is unlimited.", ExitCode.USAGE)
    admins = [AdminSpec(name=args.admin_name, email=args.admin_email)] if args.admin_email else []
    spec = ClientSpec(
        name=args.name.strip(),
        contact_email=args.contact_email.strip(),
        seat_limit_type=limit_type,
        seats=args.seats,
        phone=args.phone,
        website=args.website,
        industry=args.industry,
        admins=admins,
    )
    return [_validated(spec, "options")]


# Passwords -------------------------------------------------------------------------------------------


def generate_password(length: int = 24) -> str:
    """A random password that meets the API's rules (upper and lower case and a number)."""
    alphabet = string.ascii_letters + string.digits
    while True:
        password = "".join(secrets.choice(alphabet) for _ in range(length))
        if (
            any(c.islower() for c in password)
            and any(c.isupper() for c in password)
            and any(c.isdigit() for c in password)
        ):
            return password


def _admin_password(args: argparse.Namespace) -> str | None:
    if not args.admin_password_env:
        return None
    value = os.environ.get(args.admin_password_env)
    if not value:
        raise ConfigError(f"The environment variable {args.admin_password_env} is not set or empty.")
    return value


# Run -------------------------------------------------------------------------------------------------


def onboard(ctx: Context, args: argparse.Namespace) -> ExitCode:
    clients = clients_from_args(args)
    password = _admin_password(args)
    rows: list[dict[str, Any]] = []
    failed = False
    for spec in clients:
        try:
            failed = _onboard_one(ctx, spec, args, password, rows) or failed
        except AuthenticationError:
            raise
        except APIError as error:
            if len(clients) == 1 and not rows:
                raise
            failed = True
            rows.append(
                {
                    "client": spec.name,
                    "step": "client",
                    "target": spec.name,
                    "result": "failed",
                    "detail": f"{error.code or error.status_code} {error.message}",
                }
            )
    ctx.rows(rows, COLUMNS)
    return ExitCode.PARTIAL if failed else ExitCode.OK


def _onboard_one(
    ctx: Context, spec: ClientSpec, args: argparse.Namespace, password: str | None, rows: list[dict[str, Any]]
) -> bool:
    """Onboard one client; returns True when a step failed."""

    def add(step: str, target: str, result: str, detail: str = "") -> None:
        rows.append({"client": spec.name, "step": step, "target": target, "result": result, "detail": detail})

    matches = ctx.find_companies_by_name(spec.name)
    if len(matches) > 1:
        ids = ", ".join(str(company["id"]) for company in matches)
        add("company", spec.name, "failed", f"several companies have this name (IDs {ids})")
        return True
    company_id: int | None
    created = False
    if matches:
        company = matches[0]
        company_id = int(company["id"])
        add("company", spec.name, "exists", f"ID {company_id}")
        wanted_limit = spec.seats if spec.seat_limit_type != "unlimited" else None
        if company["seat_limit_type"] != spec.seat_limit_type or (
            wanted_limit is not None and company["seat_limit"] != wanted_limit
        ):
            current = f"{company['seat_limit_type']} {company['seat_limit']}"
            target = f"{spec.seat_limit_type} {wanted_limit if wanted_limit is not None else ''}".strip()
            if args.dry_run:
                add("seats", target, "would update", f"currently {current}")
            else:
                try:
                    ctx.client.companies.seats.update(
                        company_id, seat_limit_type=seat_limit_type(spec.seat_limit_type), seat_limit=wanted_limit
                    )
                except AuthenticationError:
                    raise
                except APIError as error:
                    add("seats", target, "failed", f"{error.code or error.status_code} {error.message}")
                    return True
                add("seats", target, "updated", f"was {current}")
        else:
            add("seats", f"{spec.seat_limit_type} {spec.seats or ''}".strip(), "unchanged")
    elif args.dry_run:
        company_id = None
        add("company", spec.name, "would create", f"{spec.seat_limit_type} {spec.seats or ''}".strip())
    else:
        new_company = ctx.client.companies.create(
            name=spec.name,
            contact_email=spec.contact_email,
            seat_limit_type=seat_limit_type(spec.seat_limit_type),
            seat_limit=spec.seats if spec.seats is not None else NOT_GIVEN,
            phone=spec.phone if spec.phone is not None else NOT_GIVEN,
            website=spec.website if spec.website is not None else NOT_GIVEN,
            industry=spec.industry if spec.industry is not None else NOT_GIVEN,
        )
        company_id = int(new_company["id"])
        created = True
        add("company", spec.name, "created", f"ID {company_id}, {spec.seat_limit_type} {spec.seats or ''}".strip())

    failed = False
    for admin in spec.admins:
        failed = _onboard_admin(ctx, company_id, admin, args, password, add, check_existing=not created) or failed
    return failed


def _onboard_admin(
    ctx: Context,
    company_id: int | None,
    admin: AdminSpec,
    args: argparse.Namespace,
    password: str | None,
    add: Any,
    *,
    check_existing: bool,
) -> bool:
    if company_id is not None and check_existing:
        wanted = admin.email.casefold()
        existing = [
            user
            for user in ctx.client.companies.users.list(company_id, search=admin.email, per_page=100)
            if str(user.get("email", "")).casefold() == wanted
        ]
        if existing:
            user = existing[0]
            if user.get("role") == ADMIN_ROLE:
                add("admin", admin.email, "exists", f"user ID {user['id']}")
            else:
                add(
                    "admin", admin.email, "exists", f"user ID {user['id']} has the role {user.get('role')}; not changed"
                )
            return False
    if args.dry_run:
        add("admin", admin.email, "would create", ADMIN_ROLE)
        return False
    assert company_id is not None  # noqa: S101 - set unless dry run
    new_password = password or generate_password()
    try:
        user = ctx.client.companies.users.create(
            company_id,
            name=admin.name,
            email=admin.email,
            password=new_password,
            role=ADMIN_ROLE,
            job_title=admin.job_title if admin.job_title is not None else NOT_GIVEN,
            department=admin.department if admin.department is not None else NOT_GIVEN,
        )
    except InvitationSentError as error:
        expires = (error.invitation or {}).get("expires_at") or ""
        add("admin", admin.email, "invited", f"existing account; joins on accepting (expires {expires})".strip())
        return False
    except AuthenticationError:
        raise
    except APIError as error:
        if error.code == ErrorCode.ALREADY_MEMBER:  # added meanwhile, or not found by the search
            add("admin", admin.email, "exists", "already a member; not changed")
            return False
        add("admin", admin.email, "failed", f"{error.code or error.status_code} {error.message}")
        return True
    detail = f"user ID {user['id']}"
    if password is None:
        detail += "; random password: they set their own with 'Forgot password' or sign in with SSO"
        if args.show_password:
            ctx.note(f"Password for {admin.email}: {new_password}")
    add("admin", admin.email, "created", detail)
    return False
