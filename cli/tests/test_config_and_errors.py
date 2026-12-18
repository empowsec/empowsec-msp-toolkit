from __future__ import annotations

import io
import json
import sys
import types
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
import pytest
import respx

from conftest import BASE_URL, PARTNER_KEY, Result, SpecMock
from empowsec_msp import __version__
from empowsec_msp.cli import main
from empowsec_msp.config import (
    CONFIG_ENV,
    Config,
    Profile,
    default_config_path,
    load_config,
    resolve_credentials,
    save_config,
)
from empowsec_msp.errors import ConfigError, ExitCode
from empowsec_msp.output import csv_safe, render_object, render_rows

Run = Callable[..., Result]


def cli(*argv: str) -> Result:
    out, err = io.StringIO(), io.StringIO()
    code = main(list(argv), stdout=out, stderr=err)
    return Result(code, out.getvalue(), err.getvalue(), [])


@pytest.fixture
def config_file() -> Path:
    import os

    return Path(os.environ[CONFIG_ENV])


class FakeKeyring(types.ModuleType):
    def __init__(self) -> None:
        super().__init__("keyring")
        self.store: dict[tuple[str, str], str] = {}
        self.errors = types.SimpleNamespace(PasswordDeleteError=KeyError)

    def get_password(self, service: str, user: str) -> str | None:
        return self.store.get((service, user))

    def set_password(self, service: str, user: str, secret: str) -> None:
        self.store[(service, user)] = secret

    def delete_password(self, service: str, user: str) -> None:
        del self.store[(service, user)]


@pytest.fixture
def fake_keyring(monkeypatch: pytest.MonkeyPatch) -> FakeKeyring:
    keyring = FakeKeyring()
    monkeypatch.setitem(sys.modules, "keyring", keyring)
    return keyring


# Profiles -------------------------------------------------------------------------------------------


def test_profile_add_list_show_remove(config_file: Path) -> None:
    added = cli(
        "profile",
        "add",
        "eu",
        "--base-url",
        "https://eu.example.com/",
        "--auth",
        "oauth",
        "--client-id",
        "client-123",
        "--client-secret-env",
        "EU_SECRET",
        "--scope",
        "companies:read",
        "--scope",
        "seats:read",
        "--default-output",
        "json",
        "--set-default",
    )
    assert added.exit_code == ExitCode.OK
    text = config_file.read_text(encoding="utf-8")
    assert 'default_profile = "eu"' in text
    assert 'scopes = ["companies:read", "seats:read"]' in text
    assert "secret" not in text.replace("client_secret_env", "").replace("API keys or client secrets", "")

    listing = cli("profile", "list", "-o", "csv")
    assert "eu,true,oauth,https://eu.example.com,environment variable EU_SECRET" in listing.stdout
    assert "default,false,api_key" in listing.stdout

    shown = json.loads(cli("profile", "show").stdout)
    assert shown["name"] == "eu"
    assert shown["output"] == "json"
    assert shown["scopes"] == "companies:read seats:read"

    assert cli("profile", "path").stdout.strip() == str(config_file)
    assert cli("profile", "remove", "eu").exit_code == ExitCode.OK
    assert load_config(config_file).default_profile == "default"
    assert cli("profile", "remove", "eu").exit_code == ExitCode.CONFIG


def test_profile_add_rejects_oauth_options_for_api_keys() -> None:
    assert cli("profile", "add", "x", "--client-id", "abc").exit_code == ExitCode.USAGE


def test_unknown_profile(config_file: Path) -> None:
    result = cli("--profile", "nope", "companies", "list")

    assert result.exit_code == ExitCode.CONFIG
    assert "Unknown profile 'nope'" in result.stderr


@pytest.mark.parametrize(
    ("content", "message"),
    [
        ('[profiles.x]\napi_key = "rsk_live"\n', "Secrets do not belong"),
        ('[profiles.x]\nclient_secret = "abc"\n', "Secrets do not belong"),
        ('[profiles.x]\ncolour = "red"\n', "unknown settings: colour"),
        ('[profiles.x]\nauth = "basic"\n', "auth must be"),
        ('[profiles.x]\noutput = "xml"\n', "output must be one of"),
        ('[profiles.x]\nkeyring = "yes"\n', "keyring has the wrong type"),
        ('[profiles.x]\nscopes = "a b"\n', "scopes has the wrong type"),
        ("profiles = 3\n", "[profiles] must be a table"),
        ("[profiles]\nx = 3\n", "[profiles.x] must be a table"),
        ("default_profile = 3\n", "default_profile must be a string"),
        ("not toml [\n", "Cannot read"),
    ],
)
def test_bad_configuration_files(config_file: Path, content: str, message: str) -> None:
    config_file.parent.mkdir(parents=True, exist_ok=True)
    config_file.write_text(content, encoding="utf-8")

    result = cli("companies", "list")

    assert result.exit_code == ExitCode.CONFIG
    assert message in result.stderr


def test_default_config_path(monkeypatch: pytest.MonkeyPatch) -> None:
    assert default_config_path({CONFIG_ENV: "~/x.toml"}) == Path("~/x.toml").expanduser()
    monkeypatch.setattr(sys, "platform", "win32")
    assert default_config_path({"APPDATA": "C:/AppData"}) == Path("C:/AppData") / "empowsec-msp" / "config.toml"
    monkeypatch.setattr(sys, "platform", "linux")
    assert default_config_path({"XDG_CONFIG_HOME": "/cfg"}) == Path("/cfg") / "empowsec-msp" / "config.toml"
    assert default_config_path({}) == Path.home() / ".config" / "empowsec-msp" / "config.toml"


def test_save_config_quotes_unusual_names(tmp_path: Path) -> None:
    config = Config(path=tmp_path / "c.toml", profiles={"client eu": Profile(name="client eu", base_url='a"b')})
    save_config(config)

    loaded = load_config(config.path)
    assert loaded.profiles["client eu"].base_url == 'a"b'


# Credentials ----------------------------------------------------------------------------------------


def test_api_key_from_the_profile_variable(api: SpecMock, config_file: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert cli("profile", "add", "acme", "--api-key-env", "ACME_RSK", "--base-url", BASE_URL).exit_code == 0
    monkeypatch.setenv("ACME_RSK", PARTNER_KEY)

    result = cli("-p", "acme", "companies", "list")

    assert result.exit_code == ExitCode.OK
    assert api.calls[0].request.headers["authorization"] == f"Bearer {PARTNER_KEY}"
    assert api.calls[0].request.headers["user-agent"].startswith("empowsec-msp/")


def test_company_keys_are_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EMPOWSEC_API_KEY", "csk_EXAMPLE")

    result = cli("companies", "list")

    assert result.exit_code == ExitCode.CONFIG
    assert "Company API key" in result.stderr


def test_missing_credentials() -> None:
    result = cli("seats", "show")

    assert result.exit_code == ExitCode.CONFIG
    assert "EMPOWSEC_API_KEY" in result.stderr


def test_oauth_profile_fetches_a_token(api: SpecMock, monkeypatch: pytest.MonkeyPatch) -> None:
    cli(
        "profile",
        "add",
        "oauth",
        "--auth",
        "oauth",
        "--client-id",
        "client-123",
        "--scope",
        "companies:read",
        "--base-url",
        BASE_URL,
    )
    monkeypatch.setenv("EMPOWSEC_CLIENT_SECRET", "EXAMPLE-client-secret")

    result = cli("-p", "oauth", "companies", "list")

    assert result.exit_code == ExitCode.OK
    assert api.ids() == ["partnerIssueToken", "partnerListCompanies"]
    assert api.calls[0].json() == {
        "grant_type": "client_credentials",
        "client_id": "client-123",
        "client_secret": "EXAMPLE-client-secret",
        "scope": "companies:read",
    }
    assert api.calls[1].request.headers["authorization"].startswith("Bearer rst_")


def test_oauth_profile_without_secret() -> None:
    cli("profile", "add", "oauth", "--auth", "oauth", "--client-id", "client-123")

    result = cli("-p", "oauth", "companies", "list")

    assert result.exit_code == ExitCode.CONFIG
    assert "EMPOWSEC_CLIENT_SECRET" in result.stderr


def test_keyring_secret(api: SpecMock, fake_keyring: FakeKeyring, monkeypatch: pytest.MonkeyPatch) -> None:
    cli("profile", "add", "vault", "--keyring", "--base-url", BASE_URL)
    monkeypatch.setattr(sys, "stdin", io.StringIO(PARTNER_KEY + "\n"))

    stored = cli("profile", "set-secret", "vault")
    assert stored.exit_code == ExitCode.OK
    assert fake_keyring.store == {("empowsec-msp", "vault:api_key"): PARTNER_KEY}

    result = cli("-p", "vault", "companies", "list")
    assert result.exit_code == ExitCode.OK
    assert api.calls[0].request.headers["authorization"] == f"Bearer {PARTNER_KEY}"

    assert "keyring entry 'vault:api_key'" in cli("profile", "show", "vault").stdout
    removed = cli("profile", "remove", "vault")
    assert "Deleted the keyring entry" in removed.stderr
    assert fake_keyring.store == {}


def test_keyring_oauth_secret(fake_keyring: FakeKeyring) -> None:
    fake_keyring.store[("empowsec-msp", "o:client_secret")] = "EXAMPLE-secret"
    profile = Profile(name="o", auth="oauth", client_id="abc", keyring=True)

    credentials = resolve_credentials(profile, {})

    assert credentials.client_secret == "EXAMPLE-secret"
    assert "EXAMPLE-secret" not in repr(credentials)


def test_set_secret_needs_a_keyring_profile(monkeypatch: pytest.MonkeyPatch, fake_keyring: FakeKeyring) -> None:
    assert cli("profile", "set-secret").exit_code == ExitCode.CONFIG
    cli("profile", "add", "vault", "--keyring")
    monkeypatch.setattr(sys, "stdin", io.StringIO("\n"))
    assert cli("profile", "set-secret", "vault").exit_code == ExitCode.USAGE


def test_keyring_not_installed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "keyring", None)
    profile = Profile(name="vault", keyring=True)

    with pytest.raises(ConfigError, match="pipx inject empowsec-msp keyring"):
        resolve_credentials(profile, {})


# Errors and exit codes ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("status", "code", "exit_code", "hint"),
    [
        (401, "UNAUTHORIZED", ExitCode.AUTH, "rsk_ keys"),
        (403, "FORBIDDEN", ExitCode.AUTH, "needs one of these scopes: companies:read"),
        (403, "API_NOT_INCLUDED", ExitCode.AUTH, "not part of your partner plan"),
        (429, "TOO_MANY_REQUESTS", ExitCode.RATE_LIMITED, "60 requests a minute"),
        (500, "SERVER_ERROR", ExitCode.UNAVAILABLE, ""),
        (409, "CONFLICT", ExitCode.REFUSED, ""),
    ],
)
def test_api_errors_map_to_exit_codes(
    run: Run, api: SpecMock, status: int, code: str, exit_code: ExitCode, hint: str
) -> None:
    def answer(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            status,
            json={"error": {"code": code, "message": "Nope"}},
            headers={"Retry-After": "1", "X-Request-Id": "req-123"},
        )

    api.add("partnerListCompanies", answer)

    result = run("companies", "list")

    assert result.exit_code == exit_code
    assert f"error: Nope (HTTP {status}, {code}, request id req-123)" in result.stderr
    assert hint in result.stderr


def test_validation_errors_list_the_fields(run: Run, api: SpecMock) -> None:
    api.respond(
        "partnerCreateCompany",
        {
            "message": "The contact email field must be a valid email address.",
            "error": {
                "code": "VALIDATION_ERROR",
                "message": "The given data was invalid.",
                "details": {"contact_email": ["The contact email field must be a valid email address."]},
            },
        },
        422,
    )

    result = run("companies", "create", "--name", "A", "--contact-email", "x", "--seat-limit-type", "unlimited")

    assert result.exit_code == ExitCode.REFUSED
    assert "  contact_email: The contact email field must be a valid email address." in result.stderr


def test_connection_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EMPOWSEC_API_KEY", PARTNER_KEY)
    with respx.mock(base_url=BASE_URL) as router:
        router.route().mock(side_effect=httpx.ConnectError("refused"))
        result = cli("--base-url", BASE_URL, "companies", "list")

    assert result.exit_code == ExitCode.UNAVAILABLE
    assert "no answer from the API" in result.stderr


def test_insecure_base_url_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EMPOWSEC_API_KEY", PARTNER_KEY)

    result = cli("--base-url", "http://api.example.com", "companies", "list")

    assert result.exit_code == ExitCode.CONFIG
    assert "https://" in result.stderr


def test_verbose_logs_requests_without_credentials(run: Run, api: SpecMock) -> None:
    result = run("-v", "companies", "list")

    assert "GET" in result.stderr
    assert "/api/v1/reseller/companies" in result.stderr
    assert PARTNER_KEY not in result.stderr


def test_keyboard_interrupt(run: Run, api: SpecMock) -> None:
    def interrupt(request: httpx.Request) -> httpx.Response:
        raise KeyboardInterrupt

    api.add("partnerListCompanies", interrupt)

    assert run("companies", "list").exit_code == 130


def test_version_and_help(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli("--version").exit_code == 0
    assert __version__ in capsys.readouterr().out
    assert cli("--help").exit_code == 0
    assert "exit codes" in capsys.readouterr().out
    assert cli("companies").exit_code == ExitCode.USAGE
    assert cli("nonsense").exit_code == ExitCode.USAGE


def test_module_entry_point(monkeypatch: pytest.MonkeyPatch) -> None:
    import runpy

    monkeypatch.setattr(sys, "argv", ["empowsec-msp", "--version"])
    with pytest.raises(SystemExit) as exit_:
        runpy.run_module("empowsec_msp", run_name="__main__")
    assert exit_.value.code == 0


# Output ---------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("value", "cell"),
    [
        ("=1+1", "'=1+1"),
        ("+x", "'+x"),
        ("-x", "'-x"),
        ("@x", "'@x"),
        ("\tx", "'\tx"),
        (-5, "-5"),
        (None, ""),
        (True, "true"),
        (2.0, "2.0"),
        ([1, 2], "[1,2]"),
        ("Acme", "Acme"),
    ],
)
def test_csv_cells(value: Any, cell: str) -> None:
    assert csv_safe(value) == cell


def test_table_output() -> None:
    out = io.StringIO()
    render_rows([{"id": 1, "seats": {"used": 4}}, {"id": 22, "seats": {"used": None}}], "table", out)
    assert out.getvalue() == "id  seats.used\n--  ----------\n1   4\n22\n"

    empty = io.StringIO()
    render_rows([], "table", empty)
    assert empty.getvalue() == "(no results)\n"

    one = io.StringIO()
    render_object({"a": 1, "b": {"c": "x"}}, "csv", one)
    assert one.getvalue() == "a,b.c\n1,x\n"
