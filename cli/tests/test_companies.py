from __future__ import annotations

import csv
import io
import json
from collections.abc import Callable
from typing import Any

from conftest import Result, SpecMock
from empowsec_msp.errors import ExitCode

Run = Callable[..., Result]

COMPANY_PAGE_1: dict[str, Any] = {
    "data": [
        {
            "id": 101,
            "name": "Acme Example Ltd",
            "contact_email": "it@acme.example.com",
            "status": "active",
            "seat_limit": 50,
            "seat_limit_type": "hard",
            "seats_used": 45,
            "created_at": "2026-09-01T09:00:00+00:00",
            "updated_at": "2026-11-29T10:00:00+00:00",
            "is_own_organization": False,
        }
    ],
    "meta": {"current_page": 1, "last_page": 2, "per_page": 100, "total": 2},
}
COMPANY_PAGE_2 = {
    "data": [
        {
            **COMPANY_PAGE_1["data"][0],
            "id": 102,
            "name": "=Globex Example",
            "seat_limit": None,
            "seat_limit_type": "unlimited",
            "seats_used": 12,
        }
    ],
    "meta": {"current_page": 2, "last_page": 2, "per_page": 100, "total": 2},
}


def test_list_walks_every_page_and_prints_a_table(run: Run, api: SpecMock) -> None:
    api.respond("partnerListCompanies", COMPANY_PAGE_1)
    api.respond("partnerListCompanies", COMPANY_PAGE_2)

    result = run("companies", "list", "--status", "active")

    assert result.exit_code == ExitCode.OK
    lines = result.stdout.splitlines()
    assert lines[0].split()[:4] == ["id", "name", "status", "seat_limit_type"]
    assert "Acme Example Ltd" in lines[2]
    assert "=Globex Example" in lines[3]
    first, second = api.of("partnerListCompanies")
    assert first.params == {"status": "active", "per_page": "100"}
    assert second.params["page"] == "2"


def test_list_as_csv_escapes_formulas(run: Run, api: SpecMock) -> None:
    api.respond("partnerListCompanies", COMPANY_PAGE_1)
    api.respond("partnerListCompanies", COMPANY_PAGE_2)

    result = run("companies", "list", "--format", "csv")

    rows = list(csv.DictReader(io.StringIO(result.stdout)))
    assert [row["name"] for row in rows] == ["Acme Example Ltd", "'=Globex Example"]
    assert rows[0]["seat_limit"] == "50"
    assert rows[1]["seat_limit"] == ""
    assert rows[0]["is_own_organization"] == "false"


def test_list_as_json_keeps_api_values(run: Run, api: SpecMock) -> None:
    result = run("-o", "json", "companies", "list")

    data = json.loads(result.stdout)
    assert data[0]["id"] == 101
    assert data[0]["is_own_organization"] is False


def test_show_by_name_resolves_the_id(run: Run, api: SpecMock) -> None:
    result = run("companies", "show", "acme  corp", "-o", "json")

    assert result.exit_code == ExitCode.OK
    assert api.of("partnerListCompanies")[0].params["search"] == "acme  corp"
    assert api.of("partnerGetCompany")[0].request.url.path.endswith("/companies/101")
    assert json.loads(result.stdout)["user_count"] == 47


def test_show_unknown_name_is_not_found(run: Run, api: SpecMock) -> None:
    result = run("companies", "show", "Initech Example")

    assert result.exit_code == ExitCode.NOT_FOUND
    assert "No company named 'Initech Example'" in result.stderr
    assert api.ids() == ["partnerListCompanies"]


def test_show_ambiguous_name_asks_for_the_id(run: Run, api: SpecMock) -> None:
    twin = {**COMPANY_PAGE_1["data"][0], "id": 109}
    api.respond(
        "partnerListCompanies",
        {
            "data": [COMPANY_PAGE_1["data"][0], twin],
            "meta": {"current_page": 1, "last_page": 1, "per_page": 100, "total": 2},
        },
    )

    result = run("companies", "show", "Acme Example Ltd")

    assert result.exit_code == ExitCode.USAGE
    assert "IDs 101, 109" in result.stderr


def test_show_by_id_prefix(run: Run, api: SpecMock) -> None:
    result = run("companies", "show", "id:101")

    assert result.exit_code == ExitCode.OK
    assert api.ids() == ["partnerGetCompany"]
    assert "user_count" in result.stdout


def test_create_sends_only_given_fields(run: Run, api: SpecMock) -> None:
    result = run(
        "companies",
        "create",
        "--name",
        "Acme Example Ltd",
        "--contact-email",
        "it@acme.example.com",
        "--seat-limit-type",
        "hard",
        "--seat-limit",
        "50",
        "--industry",
        "Manufacturing",
    )

    assert result.exit_code == ExitCode.OK
    assert api.of("partnerCreateCompany")[0].json() == {
        "name": "Acme Example Ltd",
        "contact_email": "it@acme.example.com",
        "seat_limit_type": "hard",
        "seat_limit": 50,
        "industry": "Manufacturing",
    }


def test_create_needs_a_seat_limit_unless_unlimited(run: Run, api: SpecMock) -> None:
    result = run(
        "companies", "create", "--name", "Acme", "--contact-email", "it@acme.example.com", "--seat-limit-type", "hard"
    )

    assert result.exit_code == ExitCode.USAGE
    assert api.calls == []


def test_create_refused_for_insufficient_seats(run: Run, api: SpecMock) -> None:
    api.error("partnerCreateCompany", 422, "INSUFFICIENT_SEATS", "Insufficient seats available in your pool.")

    result = run(
        "companies",
        "create",
        "--name",
        "Acme",
        "--contact-email",
        "it@acme.example.com",
        "--seat-limit-type",
        "hard",
        "--seat-limit",
        "500",
    )

    assert result.exit_code == ExitCode.REFUSED
    assert "Insufficient seats available in your pool. (HTTP 422, INSUFFICIENT_SEATS)" in result.stderr


def test_update_patches_and_clears_with_empty_value(run: Run, api: SpecMock) -> None:
    result = run("companies", "update", "101", "--phone", "", "--name", "Acme Example Ltd")

    assert result.exit_code == ExitCode.OK
    call = api.of("partnerPatchCompany")[0]
    assert call.request.method == "PATCH"
    assert call.json() == {"name": "Acme Example Ltd", "phone": None}


def test_update_without_changes_is_a_usage_error(run: Run, api: SpecMock) -> None:
    result = run("companies", "update", "101")

    assert result.exit_code == ExitCode.USAGE
    assert api.calls == []


def test_suspend_and_unsuspend(run: Run, api: SpecMock) -> None:
    suspended = run("companies", "suspend", "101", "--reason", "Contract on hold.")
    unsuspended = run("companies", "unsuspend", "Acme Corp")

    assert suspended.exit_code == unsuspended.exit_code == ExitCode.OK
    assert api.of("partnerSuspendCompany")[0].json() == {"reason": "Contract on hold."}
    assert api.ids()[-2:] == ["partnerListCompanies", "partnerUnsuspendCompany"]


def test_suspend_reason_is_limited(run: Run, api: SpecMock) -> None:
    result = run("companies", "suspend", "101", "--reason", "x" * 501)

    assert result.exit_code == ExitCode.USAGE
    assert api.calls == []


def test_platform_suspension_cannot_be_lifted(run: Run, api: SpecMock) -> None:
    api.error("partnerUnsuspendCompany", 403, "SUSPENSION_NOT_RESELLER", "Only the platform can lift it.")

    result = run("companies", "unsuspend", "101")

    assert result.exit_code == ExitCode.AUTH
    assert "SUSPENSION_NOT_RESELLER" in result.stderr
