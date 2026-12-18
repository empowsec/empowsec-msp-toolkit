from __future__ import annotations

import csv
import io
import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from conftest import OPERATIONS, Result, SpecMock
from empowsec_msp.commands.onboard import generate_password
from empowsec_msp.errors import ExitCode

Run = Callable[..., Result]

EMPTY_PAGE = {"data": [], "meta": {"current_page": 1, "last_page": 1, "per_page": 100, "total": 0}}
NEW_COMPANY: dict[str, Any] = {
    "data": {
        "id": 205,
        "name": "Acme Example Ltd",
        "contact_email": "it@acme.example.com",
        "status": "active",
        "seat_limit": 50,
        "seat_limit_type": "hard",
        "seats_used": 0,
        "created_at": "2026-12-18T09:00:00+00:00",
        "updated_at": "2026-12-18T09:00:00+00:00",
        "is_own_organization": False,
    },
    "message": "Company created successfully.",
}
ADMIN = {
    "id": 7001,
    "name": "Jane Example",
    "email": "jane.example@acme.example.com",
    "is_active": True,
    "role": "Company Admin",
    "job_title": None,
    "department": None,
    "created_at": "2026-12-18T09:00:00+00:00",
}
FLAGS = [
    "onboard",
    "--name",
    "Acme Example Ltd",
    "--contact-email",
    "it@acme.example.com",
    "--seats",
    "50",
    "--admin-name",
    "Jane Example",
    "--admin-email",
    "jane.example@acme.example.com",
]


def table(result: Result) -> list[dict[str, str]]:
    return list(csv.DictReader(io.StringIO(result.stdout)))


def existing_company(limit: int = 50, limit_type: str = "hard") -> dict[str, Any]:
    company = dict(NEW_COMPANY["data"])
    company.update(seat_limit=limit, seat_limit_type=limit_type, seats_used=12)
    return {"data": [company], "meta": {"current_page": 1, "last_page": 1, "per_page": 100, "total": 1}}


def test_onboard_new_client(run: Run, api: SpecMock) -> None:
    api.respond("partnerListCompanies", EMPTY_PAGE)
    api.respond("partnerCreateCompany", NEW_COMPANY)
    api.respond("partnerCreateUser", {"data": ADMIN, "message": "User created successfully."})

    result = run(*FLAGS, "-o", "csv")

    assert result.exit_code == ExitCode.OK
    assert api.ids() == ["partnerListCompanies", "partnerCreateCompany", "partnerCreateUser"]
    assert api.of("partnerCreateCompany")[0].json() == {
        "name": "Acme Example Ltd",
        "contact_email": "it@acme.example.com",
        "seat_limit_type": "hard",
        "seat_limit": 50,
    }
    user = api.of("partnerCreateUser")[0]
    assert user.request.url.path.endswith("/companies/205/users")
    body = user.json()
    assert body["role"] == "Company Admin"
    assert re.fullmatch(r"[A-Za-z0-9]{24}", body["password"])
    rows = table(result)
    assert [(row["step"], row["result"]) for row in rows] == [("company", "created"), ("admin", "created")]
    assert "Forgot password" in rows[1]["detail"]
    assert body["password"] not in result.stdout + result.stderr


def test_onboard_twice_changes_nothing(run: Run, api: SpecMock) -> None:
    api.respond("partnerListCompanies", existing_company())
    api.respond("partnerListUsers", {"data": [ADMIN], "meta": EMPTY_PAGE["meta"]})

    result = run(*FLAGS, "-o", "csv")

    assert result.exit_code == ExitCode.OK
    assert api.ids() == ["partnerListCompanies", "partnerListUsers"]
    assert api.of("partnerListUsers")[0].params["search"] == "jane.example@acme.example.com"
    assert [(row["step"], row["result"]) for row in table(result)] == [
        ("company", "exists"),
        ("seats", "unchanged"),
        ("admin", "exists"),
    ]


def test_onboard_updates_seats_that_differ(run: Run, api: SpecMock) -> None:
    api.respond("partnerListCompanies", existing_company(limit=40))
    api.respond("partnerListUsers", {"data": [{**ADMIN, "role": "End User"}], "meta": EMPTY_PAGE["meta"]})

    result = run(*FLAGS, "-o", "csv")

    assert api.of("partnerUpdateCompanySeats")[0].json() == {"seat_limit": 50, "seat_limit_type": "hard"}
    rows = table(result)
    assert (rows[1]["result"], rows[1]["detail"]) == ("updated", "was hard 40")
    assert "has the role End User; not changed" in rows[2]["detail"]


def test_onboard_dry_run_only_reads(run: Run, api: SpecMock) -> None:
    api.respond("partnerListCompanies", EMPTY_PAGE)

    result = run(*FLAGS, "--dry-run", "-o", "csv")

    assert api.ids() == ["partnerListCompanies"]
    assert [row["result"] for row in table(result)] == ["would create", "would create"]


def test_onboard_dry_run_on_existing_company(run: Run, api: SpecMock) -> None:
    api.respond("partnerListCompanies", existing_company(limit=10, limit_type="soft"))
    api.respond("partnerListUsers", EMPTY_PAGE)

    result = run(*FLAGS, "--dry-run", "-o", "csv")

    assert api.ids() == ["partnerListCompanies", "partnerListUsers"]
    assert [row["result"] for row in table(result)] == ["exists", "would update", "would create"]


def test_onboard_password_from_environment_and_invitation(
    run: Run, api: SpecMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ACME_ADMIN_PASSWORD", "Example-Passw0rd")
    api.respond("partnerListCompanies", EMPTY_PAGE)
    api.respond("partnerCreateCompany", NEW_COMPANY)
    api.respond(
        "partnerCreateUser",
        {
            "message": "already has an account",
            "errors": {"email": ["already has an account"]},
            "error": {"code": "INVITATION_SENT", "message": "already has an account"},
            "status": "invitation_sent",
            "invitation": {
                "email": "jane.example@acme.example.com",
                "expires_at": "2026-12-25T10:00:00+00:00",
                "mailed": True,
            },
        },
        422,
    )

    result = run(*FLAGS, "--admin-password-env", "ACME_ADMIN_PASSWORD", "-o", "csv")

    assert result.exit_code == ExitCode.OK
    assert api.of("partnerCreateUser")[0].json()["password"] == "Example-Passw0rd"
    assert table(result)[1]["result"] == "invited"
    assert "2026-12-25" in table(result)[1]["detail"]


def test_onboard_show_password(run: Run, api: SpecMock) -> None:
    api.respond("partnerListCompanies", EMPTY_PAGE)
    api.respond("partnerCreateCompany", NEW_COMPANY)
    api.respond("partnerCreateUser", {"data": ADMIN, "message": "ok"})

    result = run(*FLAGS, "--show-password")

    password = api.of("partnerCreateUser")[0].json()["password"]
    assert f"Password for jane.example@acme.example.com: {password}" in result.stderr
    assert password not in result.stdout


def test_onboard_file_with_several_clients(run: Run, api: SpecMock, tmp_path: Path) -> None:
    clients = tmp_path / "clients.yaml"
    clients.write_text(
        "clients:\n"
        "  - name: Acme Example Ltd\n"
        "    contact_email: it@acme.example.com\n"
        "    seats: 50\n"
        "    industry: Manufacturing\n"
        "    admins:\n"
        "      - {name: Jane Example, email: jane.example@acme.example.com, department: IT}\n"
        "  - name: Globex Example GmbH\n"
        "    contact_email: it@globex.example.com\n"
        "    seat_limit_type: unlimited\n"
        "    seats: 99\n",
        encoding="utf-8",
    )
    api.respond("partnerListCompanies", EMPTY_PAGE)
    api.respond("partnerCreateCompany", NEW_COMPANY)
    api.error("partnerCreateCompany", 422, "COMPANY_LIMIT_REACHED", "No more client companies.")
    api.respond("partnerCreateUser", {"data": ADMIN, "message": "ok"})

    result = run("onboard", "--file", str(clients), "-o", "csv")

    assert result.exit_code == ExitCode.PARTIAL
    bodies = [call.json() for call in api.of("partnerCreateCompany")]
    assert bodies[0]["industry"] == "Manufacturing"
    assert bodies[1] == {
        "name": "Globex Example GmbH",
        "contact_email": "it@globex.example.com",
        "seat_limit_type": "unlimited",
    }
    assert api.of("partnerCreateUser")[0].json()["department"] == "IT"
    rows = table(result)
    assert rows[-1]["client"] == "Globex Example GmbH"
    assert rows[-1]["result"] == "failed"
    assert "COMPANY_LIMIT_REACHED" in rows[-1]["detail"]


def test_onboard_single_client_refusal_uses_the_api_exit_code(run: Run, api: SpecMock) -> None:
    api.respond("partnerListCompanies", EMPTY_PAGE)
    api.error("partnerCreateCompany", 422, "INSUFFICIENT_SEATS", "Insufficient seats available in your pool.")

    result = run(*FLAGS)

    assert result.exit_code == ExitCode.REFUSED
    assert "INSUFFICIENT_SEATS" in result.stderr


def test_onboard_admin_refusal_is_partial(run: Run, api: SpecMock) -> None:
    api.respond("partnerListCompanies", EMPTY_PAGE)
    api.respond("partnerCreateCompany", NEW_COMPANY)
    api.error("partnerCreateUser", 422, "SSO_DOMAIN_CLAIMED", "The e-mail domain is in use.")

    result = run(*FLAGS, "-o", "csv")

    assert result.exit_code == ExitCode.PARTIAL
    assert table(result)[1]["detail"] == "SSO_DOMAIN_CLAIMED The e-mail domain is in use."


def test_onboard_admin_already_member_is_not_a_failure(run: Run, api: SpecMock) -> None:
    api.respond("partnerListCompanies", EMPTY_PAGE)
    api.respond("partnerCreateCompany", NEW_COMPANY)
    api.error("partnerCreateUser", 422, "ALREADY_MEMBER", "The email has already been taken.")

    result = run(*FLAGS, "-o", "csv")

    assert result.exit_code == ExitCode.OK
    assert [(row["step"], row["result"]) for row in table(result)] == [("company", "created"), ("admin", "exists")]


@pytest.mark.parametrize(
    ("content", "message"),
    [
        ("name: Acme\ncontact_email: it@acme.example.com\nseats: 5\npassword: x\n", "passwords do not belong"),
        (
            "name: Acme\ncontact_email: it@acme.example.com\nseats: 5\nadmins: [{name: J, email: j@example.com,"
            " password: x}]\n",
            "passwords do not belong",
        ),
        ("name: Acme\nseats: 5\n", "contact_email is required"),
        ("name: Acme\ncontact_email: it@acme.example.com\n", "seats (1 or more) is required"),
        ("name: Acme\ncontact_email: it@acme.example.com\nseats: five\n", "seats must be a whole number"),
        ("name: Acme\ncontact_email: it@acme.example.com\nseats: 5\nseat_limit_type: fixed\n", "must be hard"),
        ("name: Acme\ncontact_email: it@acme.example.com\nseats: 5\ncolour: red\n", "unknown keys colour"),
        ("clients: []\n", "non-empty list"),
        ("- 1\n", "expected one client"),
        ("name: [\n", "not valid YAML"),
        ("name: Acme\ncontact_email: it@acme.example.com\nseats: 5\nadmins: [{name: Jane}]\n", "email is required"),
    ],
)
def test_onboard_rejects_bad_files(run: Run, api: SpecMock, tmp_path: Path, content: str, message: str) -> None:
    clients = tmp_path / "client.yaml"
    clients.write_text(content, encoding="utf-8")

    result = run("onboard", "--file", str(clients))

    assert result.exit_code == ExitCode.CONFIG
    assert message in result.stderr
    assert api.calls == []


@pytest.mark.parametrize(
    "argv",
    [
        ["onboard"],
        ["onboard", "--file", "x.yaml", "--name", "Acme"],
        ["onboard", "--name", "Acme", "--contact-email", "it@acme.example.com"],
        ["onboard", "--name", "Acme", "--contact-email", "it@acme.example.com", "--seats", "5", "--admin-name", "J"],
    ],
)
def test_onboard_usage_errors(run: Run, api: SpecMock, argv: list[str]) -> None:
    assert run(*argv).exit_code == ExitCode.USAGE
    assert api.calls == []


def test_onboard_missing_password_variable(run: Run, api: SpecMock) -> None:
    result = run(*FLAGS, "--admin-password-env", "NOT_SET_EXAMPLE")

    assert result.exit_code == ExitCode.CONFIG
    assert api.calls == []


def test_generated_passwords_meet_the_rules() -> None:
    for _ in range(50):
        password = generate_password()
        assert len(password) == 24
        assert any(c.isupper() for c in password)
        assert any(c.islower() for c in password)
        assert any(c.isdigit() for c in password)


# dead accounts --------------------------------------------------------------------------------------


def test_dead_accounts_list(run: Run, api: SpecMock) -> None:
    result = run("dead-accounts", "list", "--company", "Acme Corp", "--status", "inactive", "-o", "csv")

    assert result.exit_code == ExitCode.OK
    assert api.of("partnerListDeadAccounts")[0].params == {"company_id": "101", "status": "inactive", "per_page": "100"}
    row = table(result)[0]
    assert row["email"] == "john.roe@acme.example.com"
    assert row["mail_hard_bounces"] == "3"
    assert row["actions"] == "reactivate dismiss remove_now"


def test_dead_accounts_show(run: Run, api: SpecMock) -> None:
    result = run("dead-accounts", "show", "42", "-o", "json")

    assert json.loads(result.stdout)["recent_evidence"][0]["evidence_type"] == "hard_bounce"


@pytest.mark.parametrize(
    ("action", "operation"),
    [("reactivate", "partnerReactivateDeadAccount"), ("dismiss", "partnerDismissDeadAccount")],
)
def test_dead_accounts_actions(run: Run, api: SpecMock, action: str, operation: str) -> None:
    result = run("dead-accounts", action, "42", "43", "42", "-o", "csv")

    assert result.exit_code == ExitCode.OK
    assert [call.request.url.path.split("/")[-2] for call in api.of(operation)] == ["42", "43"]
    assert [row["result"] for row in table(result)] == ["done", "done"]


def test_dead_accounts_remove_needs_confirm(run: Run, api: SpecMock) -> None:
    result = run("dead-accounts", "remove", "42")

    assert result.exit_code == ExitCode.USAGE
    assert "--confirm" in result.stderr
    assert api.calls == []


def test_dead_accounts_remove_with_confirm(run: Run, api: SpecMock) -> None:
    api.error(
        "partnerRemoveDeadAccountNow",
        422,
        "DEAD_ACCOUNT_REMOVAL_BLOCKED",
        "Cannot be removed.",
        status="removal_blocked",
        removal_blocked_reason="The user is the last Company Admin.",
    )
    api.respond("partnerRemoveDeadAccountNow", OPERATIONS["partnerRemoveDeadAccountNow"].example)

    result = run("dead-accounts", "remove", "42", "44", "--confirm", "-o", "csv")

    assert result.exit_code == ExitCode.PARTIAL
    assert [call.request.method for call in api.of("partnerRemoveDeadAccountNow")] == ["DELETE", "DELETE"]
    rows = table(result)
    assert rows[0]["result"] == "failed: DEAD_ACCOUNT_REMOVAL_BLOCKED The user is the last Company Admin."
    assert (rows[1]["result"], rows[1]["status"]) == ("done", "removed")


def test_dead_account_single_unknown_id_is_not_found(run: Run, api: SpecMock) -> None:
    api.error("partnerReactivateDeadAccount", 404, "NOT_FOUND", "Dead account lifecycle not found.")

    result = run("dead-accounts", "reactivate", "999")

    assert result.exit_code == ExitCode.NOT_FOUND
