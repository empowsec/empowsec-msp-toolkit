"""``profile``: manage profiles in the configuration file (never secrets) and keyring entries."""

from __future__ import annotations

import argparse
import getpass
import sys
from typing import Any

from ..config import (
    AUTH_API_KEY,
    AUTH_OAUTH,
    DEFAULT_PROFILE,
    Profile,
    delete_keyring_secret,
    keyring_entry,
    load_config,
    save_config,
    store_keyring_secret,
)
from ..context import Context
from ..errors import CliError, ConfigError, ExitCode
from ..output import FORMATS


def add_parsers(subparsers: Any, common: argparse.ArgumentParser) -> None:
    profile = subparsers.add_parser("profile", help="Profiles: which API, which credential (no secrets stored).")
    actions = profile.add_subparsers(dest="action", required=True, metavar="ACTION")

    listing = actions.add_parser("list", parents=[common], help="List profiles.")
    listing.set_defaults(handler=list_profiles)

    show = actions.add_parser("show", parents=[common], help="Show a profile and where its secret comes from.")
    show.add_argument("name", nargs="?", help="Profile (default: the active one).")
    show.set_defaults(handler=show_profile)

    add = actions.add_parser(
        "add", parents=[common], help="Add or replace a profile (--base-url is stored in the profile)."
    )
    add.add_argument("name")
    add.add_argument("--auth", choices=(AUTH_API_KEY, AUTH_OAUTH), default=AUTH_API_KEY)
    add.add_argument("--api-key-env", help="Environment variable with the API key (default EMPOWSEC_API_KEY).")
    add.add_argument("--client-id", help="OAuth client ID.")
    add.add_argument("--client-secret-env", help="Environment variable with the OAuth client secret.")
    add.add_argument("--scope", action="append", dest="scopes", help="OAuth scope to request; repeat for several.")
    add.add_argument("--keyring", action="store_true", help="Read the secret from the OS keyring.")
    add.add_argument("--default-output", choices=FORMATS, help="Default output format of the profile.")
    add.add_argument("--mapping", dest="profile_mapping", help="Default mapping file of the profile.")
    add.add_argument("--set-default", action="store_true", help="Make it the default profile.")
    add.set_defaults(handler=add_profile)

    remove = actions.add_parser("remove", parents=[common], help="Remove a profile (and its keyring entry).")
    remove.add_argument("name")
    remove.set_defaults(handler=remove_profile)

    secret = actions.add_parser(
        "set-secret",
        parents=[common],
        help="Store the profile's API key or client secret in the OS keyring (read from standard input).",
    )
    secret.add_argument("name", nargs="?", help="Profile (default: the active one).")
    secret.set_defaults(handler=set_secret)

    path = actions.add_parser("path", parents=[common], help="Print the configuration file path.")
    path.set_defaults(handler=print_path)


def _describe(profile: Profile, is_default: bool) -> dict[str, Any]:
    if profile.auth == AUTH_OAUTH:
        secret_from = f"environment variable {profile.client_secret_env}"
    else:
        secret_from = f"environment variable {profile.api_key_env}"
    if profile.keyring:
        secret_from += f", else keyring entry {keyring_entry(profile)!r}"
    return {
        "name": profile.name,
        "default": is_default,
        "base_url": profile.base_url or "https://app.empowsec.com",
        "auth": profile.auth,
        "client_id": profile.client_id if profile.auth == AUTH_OAUTH else None,
        "scopes": " ".join(profile.scopes) if profile.scopes else None,
        "secret_from": secret_from,
        "output": profile.output,
        "mapping": profile.mapping,
    }


def list_profiles(ctx: Context, args: argparse.Namespace) -> ExitCode:
    config = ctx.config
    profiles = dict(config.profiles)
    profiles.setdefault(DEFAULT_PROFILE, Profile())
    ctx.rows(
        [_describe(profile, name == config.default_profile) for name, profile in sorted(profiles.items())],
        ["name", "default", "auth", "base_url", "secret_from"],
    )
    return ExitCode.OK


def show_profile(ctx: Context, args: argparse.Namespace) -> ExitCode:
    profile = ctx.config.profile(args.name) if args.name else ctx.profile
    ctx.object(_describe(profile, profile.name == ctx.config.default_profile))
    return ExitCode.OK


def add_profile(ctx: Context, args: argparse.Namespace) -> ExitCode:
    config = load_config(ctx.config.path)
    profile = Profile(name=args.name, auth=args.auth, keyring=args.keyring)
    if ctx.base_url:
        profile.base_url = ctx.base_url.rstrip("/")
    if args.api_key_env:
        profile.api_key_env = args.api_key_env
    if args.client_secret_env:
        profile.client_secret_env = args.client_secret_env
    profile.client_id = args.client_id
    profile.scopes = args.scopes
    profile.output = args.default_output
    profile.mapping = args.profile_mapping
    if profile.auth == AUTH_API_KEY and (args.client_id or args.scopes or args.client_secret_env):
        raise CliError("--client-id, --client-secret-env and --scope need --auth oauth.", ExitCode.USAGE)
    config.profiles[args.name] = profile
    if args.set_default:
        config.default_profile = args.name
    save_config(config)
    ctx.note(f"Saved profile {args.name!r} to {config.path}.")
    return ExitCode.OK


def remove_profile(ctx: Context, args: argparse.Namespace) -> ExitCode:
    config = load_config(ctx.config.path)
    profile = config.profiles.pop(args.name, None)
    if profile is None:
        raise ConfigError(f"No profile {args.name!r} in {config.path}.")
    if config.default_profile == args.name:
        config.default_profile = DEFAULT_PROFILE
    save_config(config)
    if profile.keyring and delete_keyring_secret(profile):
        ctx.note(f"Deleted the keyring entry {keyring_entry(profile)!r}.")
    ctx.note(f"Removed profile {args.name!r}.")
    return ExitCode.OK


def set_secret(ctx: Context, args: argparse.Namespace) -> ExitCode:
    profile = ctx.config.profile(args.name) if args.name else ctx.profile
    if not profile.keyring:
        raise ConfigError(
            f"Profile {profile.name!r} does not use the keyring; add it again with --keyring "
            "(empowsec-msp profile add NAME --keyring ...)."
        )
    label = "client secret" if profile.auth == AUTH_OAUTH else "API key"
    prompt = f"{label} for profile {profile.name}: "
    secret = (getpass.getpass(prompt) if sys.stdin.isatty() else sys.stdin.readline()).strip()
    if not secret:
        raise CliError(f"No {label} given.", ExitCode.USAGE)
    store_keyring_secret(profile, secret)
    ctx.note(f"Stored the {label} of profile {profile.name!r} in the OS keyring.")
    return ExitCode.OK


def print_path(ctx: Context, args: argparse.Namespace) -> ExitCode:
    ctx.stdout.write(f"{ctx.config.path}\n")
    return ExitCode.OK
