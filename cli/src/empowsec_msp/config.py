"""Profiles: where the tool finds the API, and which environment variables or keyring entries hold the
credentials. The configuration file never holds a secret.

File (TOML), default ``%APPDATA%\\empowsec-msp\\config.toml`` on Windows and
``$XDG_CONFIG_HOME/empowsec-msp/config.toml`` (``~/.config/...``) elsewhere; ``EMPOWSEC_MSP_CONFIG``
points elsewhere::

    default_profile = "default"

    [profiles.default]
    base_url = "https://app.empowsec.com"
    auth = "api_key"                     # or "oauth"
    api_key_env = "EMPOWSEC_API_KEY"     # environment variable with the rsk_... key
    keyring = false                      # true: read the secret from the OS keyring instead

    [profiles.reseller-eu]
    auth = "oauth"
    client_id = "9b3c1f52-..."
    client_secret_env = "EMPOWSEC_EU_CLIENT_SECRET"
    scopes = ["companies:read", "seats:read", "reports:read"]
"""

from __future__ import annotations

import contextlib
import json
import os
import sys
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .errors import ConfigError

if sys.version_info >= (3, 11):
    import tomllib
else:  # pragma: no cover - exercised on Python 3.10 only
    import tomli as tomllib

CONFIG_ENV = "EMPOWSEC_MSP_CONFIG"
PROFILE_ENV = "EMPOWSEC_MSP_PROFILE"
KEYRING_SERVICE = "empowsec-msp"
DEFAULT_PROFILE = "default"

AUTH_API_KEY = "api_key"
AUTH_OAUTH = "oauth"

_SECRET_KEYS = frozenset({"api_key", "client_secret", "password", "token", "access_token", "secret"})
_PROFILE_KEYS = frozenset(
    {
        "base_url",
        "auth",
        "api_key_env",
        "client_id",
        "client_id_env",
        "client_secret_env",
        "scopes",
        "keyring",
        "output",
        "mapping",
    }
)
_OUTPUT_FORMATS = ("table", "json", "csv")


@dataclass
class Profile:
    """One named profile. Only names of environment variables, never their values, are stored."""

    name: str = DEFAULT_PROFILE
    base_url: str | None = None
    auth: str = AUTH_API_KEY
    api_key_env: str = "EMPOWSEC_API_KEY"
    client_id: str | None = None
    client_id_env: str = "EMPOWSEC_CLIENT_ID"
    client_secret_env: str = "EMPOWSEC_CLIENT_SECRET"  # noqa: S105 - the name of a variable
    scopes: list[str] | None = None
    keyring: bool = False
    output: str | None = None
    mapping: str | None = None

    def to_toml_table(self) -> dict[str, Any]:
        """The fields that differ from the defaults, for writing."""
        default = Profile(name=self.name)
        values: dict[str, Any] = {}
        for key in sorted(_PROFILE_KEYS):
            value = getattr(self, key)
            if value != getattr(default, key):
                values[key] = value
        return values


@dataclass
class Config:
    path: Path
    default_profile: str = DEFAULT_PROFILE
    profiles: dict[str, Profile] = field(default_factory=dict)

    def profile(self, name: str | None) -> Profile:
        """The named profile; ``None`` means ``EMPOWSEC_MSP_PROFILE`` or the default profile.

        The default profile exists without a configuration file (API key in ``EMPOWSEC_API_KEY``).
        """
        wanted = name or os.environ.get(PROFILE_ENV) or self.default_profile
        if wanted in self.profiles:
            return self.profiles[wanted]
        if wanted == DEFAULT_PROFILE:
            return Profile()
        known = ", ".join(sorted(self.profiles)) or "none"
        raise ConfigError(f"Unknown profile {wanted!r} (profiles in {self.path}: {known}).")


def default_config_path(environ: Mapping[str, str] | None = None) -> Path:
    env = os.environ if environ is None else environ
    if env.get(CONFIG_ENV):
        return Path(env[CONFIG_ENV]).expanduser()
    if sys.platform == "win32" and env.get("APPDATA"):
        return Path(env["APPDATA"]) / "empowsec-msp" / "config.toml"
    base = Path(env["XDG_CONFIG_HOME"]) if env.get("XDG_CONFIG_HOME") else Path.home() / ".config"
    return base / "empowsec-msp" / "config.toml"


def _profile_from_table(name: str, table: Mapping[str, Any], path: Path) -> Profile:
    secret_keys = sorted(set(table) & _SECRET_KEYS)
    if secret_keys:
        raise ConfigError(
            f"Profile {name!r} in {path} contains {', '.join(secret_keys)}. Secrets do not belong in the "
            "configuration file: put them in an environment variable or the OS keyring "
            "(empowsec-msp profile set-secret)."
        )
    unknown = sorted(set(table) - _PROFILE_KEYS)
    if unknown:
        raise ConfigError(f"Profile {name!r} in {path} has unknown settings: {', '.join(unknown)}.")
    profile = Profile(name=name)
    for key, value in table.items():
        if key == "keyring":
            valid = isinstance(value, bool)
        elif key == "scopes":
            valid = isinstance(value, list) and all(isinstance(scope, str) for scope in value)
        else:
            valid = isinstance(value, str)
        if not valid:
            raise ConfigError(f"Profile {name!r} in {path}: {key} has the wrong type.")
        setattr(profile, key, value)
    if profile.auth not in (AUTH_API_KEY, AUTH_OAUTH):
        raise ConfigError(f"Profile {name!r} in {path}: auth must be {AUTH_API_KEY!r} or {AUTH_OAUTH!r}.")
    if profile.output is not None and profile.output not in _OUTPUT_FORMATS:
        raise ConfigError(f"Profile {name!r} in {path}: output must be one of {', '.join(_OUTPUT_FORMATS)}.")
    return profile


def load_config(path: Path | None = None) -> Config:
    """Read the configuration file; a missing file is an empty configuration."""
    path = path or default_config_path()
    if not path.exists():
        return Config(path=path)
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as error:
        raise ConfigError(f"Cannot read {path}: {error}") from error
    profiles_table = data.get("profiles", {})
    if not isinstance(profiles_table, dict):
        raise ConfigError(f"{path}: [profiles] must be a table.")
    profiles: dict[str, Profile] = {}
    for name, table in profiles_table.items():
        if not isinstance(table, dict):
            raise ConfigError(f"{path}: [profiles.{name}] must be a table.")
        profiles[name] = _profile_from_table(name, table, path)
    default_profile = data.get("default_profile", DEFAULT_PROFILE)
    if not isinstance(default_profile, str):
        raise ConfigError(f"{path}: default_profile must be a string.")
    return Config(path=path, default_profile=default_profile, profiles=profiles)


def _toml_value(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, list):
        return "[" + ", ".join(_toml_value(item) for item in value) + "]"
    # A JSON string with ASCII escapes is a valid TOML basic string.
    return json.dumps(str(value), ensure_ascii=True)


def _toml_key(key: str) -> str:
    if key and all(ch.isalnum() or ch in "-_" for ch in key) and key.isascii():
        return key
    return json.dumps(key, ensure_ascii=True)


def save_config(config: Config) -> None:
    """Write the configuration file (created with owner-only permissions where the OS supports it)."""
    lines = [
        "# empowsec-msp configuration. Never put API keys or client secrets here:",
        "# keep them in environment variables or the OS keyring.",
        f"default_profile = {_toml_value(config.default_profile)}",
    ]
    for name in sorted(config.profiles):
        lines.append("")
        lines.append(f"[profiles.{_toml_key(name)}]")
        for key, value in config.profiles[name].to_toml_table().items():
            lines.append(f"{key} = {_toml_value(value)}")
    config.path.parent.mkdir(parents=True, exist_ok=True)
    config.path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    with contextlib.suppress(OSError):  # best effort
        config.path.chmod(0o600)


# Keyring --------------------------------------------------------------------------------------------


def _keyring() -> Any:
    try:
        import keyring
    except ImportError as error:
        raise ConfigError(
            "The profile uses the OS keyring, but the keyring package is not installed. "
            "Install it with: pipx inject empowsec-msp keyring  (or pip install 'empowsec-msp[keyring]')."
        ) from error
    return keyring


def keyring_entry(profile: Profile) -> str:
    """The keyring user name of a profile's secret (the API key or the OAuth client secret)."""
    return f"{profile.name}:{'client_secret' if profile.auth == AUTH_OAUTH else 'api_key'}"


def read_keyring_secret(profile: Profile) -> str | None:
    value = _keyring().get_password(KEYRING_SERVICE, keyring_entry(profile))
    return str(value) if value else None


def store_keyring_secret(profile: Profile, secret: str) -> None:
    _keyring().set_password(KEYRING_SERVICE, keyring_entry(profile), secret)


def delete_keyring_secret(profile: Profile) -> bool:
    keyring = _keyring()
    try:
        keyring.delete_password(KEYRING_SERVICE, keyring_entry(profile))
    except keyring.errors.PasswordDeleteError:
        return False
    return True


# Credentials ----------------------------------------------------------------------------------------


@dataclass
class ResolvedCredentials:
    """What the client is created with. ``repr`` never shows the secret."""

    api_key: str | None = field(default=None, repr=False)
    client_id: str | None = None
    client_secret: str | None = field(default=None, repr=False)
    scopes: list[str] | None = None


def resolve_credentials(profile: Profile, environ: Mapping[str, str] | None = None) -> ResolvedCredentials:
    """Read the secret the profile points to, from the environment first, then the keyring."""
    env = os.environ if environ is None else environ
    if profile.auth == AUTH_OAUTH:
        client_id = profile.client_id or env.get(profile.client_id_env)
        secret = env.get(profile.client_secret_env) or (read_keyring_secret(profile) if profile.keyring else None)
        if not client_id or not secret:
            where = f"the environment variable {profile.client_secret_env}"
            if profile.keyring:
                where += f" or the keyring entry {keyring_entry(profile)!r}"
            raise ConfigError(
                f"Profile {profile.name!r} uses OAuth: set client_id in the profile (or {profile.client_id_env}) "
                f"and the client secret in {where}."
            )
        return ResolvedCredentials(client_id=client_id, client_secret=secret, scopes=profile.scopes)

    api_key = env.get(profile.api_key_env) or (read_keyring_secret(profile) if profile.keyring else None)
    if not api_key:
        where = f"the environment variable {profile.api_key_env}"
        if profile.keyring:
            where += f" or the keyring entry {keyring_entry(profile)!r} (empowsec-msp profile set-secret)"
        raise ConfigError(f"No Partner API key for profile {profile.name!r}: set {where}.")
    api_key = api_key.strip()
    if api_key.startswith(("csk_", "cst_")):
        raise ConfigError(
            "This is a Company API key (csk_...). empowsec-msp works with the Partner API: create a Partner API "
            "key (rsk_...) in the partner portal under API Access."
        )
    return ResolvedCredentials(api_key=api_key)
