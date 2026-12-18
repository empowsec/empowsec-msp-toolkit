from __future__ import annotations

import csv
import io
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from conftest import Result, SpecMock
from empowsec_msp.errors import ExitCode

Run = Callable[..., Result]


def company(
    company_id: int, name: str, limit: int | None, used: int, limit_type: str = "hard", status: str = "active"
) -> dict[str, Any]:
    return {
        "id": company_id,
        "name": name,
        "contact_email": "it@example.com",
        "status": status,
        "seat_limit": limit,
        "seat_limit_type": limit_type,
        "seats_used": used,
        "created_at": "2026-09-01T09:00:00+00:00",
        "updated_at": "2026-11-29T10:00:00+00:00",
        "is_own_organization": False,
    }


def page(*companies: dict[str, Any]) -> dict[str, Any]:
    return {
        "data": list(companies),
        "meta": {"current_page": 1, "last_page": 1, "per_page": 100, "total": len(companies)},
    }


PORTFOLIO = page(
    company(101, "Acme Example Ltd", 50, 45),
    company(102, "Globex Example GmbH", 20, 25, "soft"),
    company(103, "Initech Example Inc", None, 12, "unlimited"),
    company(104, "Umbrella Example", 10, 3),
)


# show / set / sync -----------------------------------------------------------------------------------


def test_show_pool_summary(run: Run, api: SpecMock) -> None:
    result = run("seats", "show", "-o", "json")

    assert json.loads(result.stdout)["available_to_allocate"] == 200
    assert api.ids() == ["partnerGetSeatSummary"]


def test_show_pool_summary_as_table_flattens_true_up(run: Run, api: SpecMock) -> None:
    result = run("seats", "show")

    assert "true_up.needs_true_up  false" in result.stdout


def test_show_one_company(run: Run, api: SpecMock) -> None:
    result = run("seats", "show", "101", "-o", "json")

    assert json.loads(result.stdout)["available"] == 55


def test_show_per_company_uses_the_usage_report(run: Run, api: SpecMock) -> None:
    result = run("seats", "show", "--per-company", "-o", "csv")

    rows = list(csv.DictReader(io.StringIO(result.stdout)))
    assert rows == [
        {
            "company_id": "101",
            "company_name": "Acme Corp",
            "status": "active",
            "seat_limit_type": "hard",
            "seat_limit": "100",
            "seats_used": "45",
            "utilization_percent": "45",
        }
    ]


def test_show_company_and_per_company_conflict(run: Run, api: SpecMock) -> None:
    assert run("seats", "show", "101", "--per-company").exit_code == ExitCode.USAGE


def test_set_keeps_the_current_type(run: Run, api: SpecMock) -> None:
    result = run("seats", "set", "101", "--limit", "150")

    assert result.exit_code == ExitCode.OK
    assert api.of("partnerUpdateCompanySeats")[0].json() == {"seat_limit": 150, "seat_limit_type": "hard"}


def test_set_below_use_warns(run: Run, api: SpecMock) -> None:
    result = run("seats", "set", "101", "--limit", "40", "--type", "soft")

    assert "45 seats are in use" in result.stderr
    assert api.of("partnerUpdateCompanySeats")[0].json() == {"seat_limit": 40, "seat_limit_type": "soft"}


def test_set_unlimited_sends_null_limit(run: Run, api: SpecMock) -> None:
    run("seats", "set", "101", "--type", "unlimited")

    assert api.of("partnerUpdateCompanySeats")[0].json() == {"seat_limit": None, "seat_limit_type": "unlimited"}


def test_set_dry_run_changes_nothing(run: Run, api: SpecMock) -> None:
    result = run("seats", "set", "101", "--limit", "150", "--dry-run", "-o", "json")

    assert api.ids() == ["partnerGetCompanySeats"]
    assert json.loads(result.stdout)["new_seat_limit"] == 150


def test_set_needs_a_limit(run: Run, api: SpecMock) -> None:
    assert run("seats", "set", "101").exit_code == ExitCode.USAGE


def test_set_refused_for_insufficient_seats(run: Run, api: SpecMock) -> None:
    api.error(
        "partnerUpdateCompanySeats", 422, "INSUFFICIENT_SEATS", "Not enough seats.", available=10, requested_increase=50
    )

    result = run("seats", "set", "101", "--limit", "150")

    assert result.exit_code == ExitCode.REFUSED
    assert "INSUFFICIENT_SEATS" in result.stderr


def test_sync_one(run: Run, api: SpecMock) -> None:
    result = run("seats", "sync", "101", "-o", "json")

    assert json.loads(result.stdout) == {"company_id": 101, "seats_used": 45}


def test_sync_all_skips_suspended_and_reports_failures(run: Run, api: SpecMock) -> None:
    api.respond(
        "partnerListCompanies",
        page(
            company(101, "Acme Example Ltd", 50, 45),
            company(102, "Globex Example GmbH", 20, 25, status="suspended"),
            company(104, "Umbrella Example", 10, 3),
        ),
    )
    api.respond("partnerSyncCompanySeats", {"data": {"company_id": 101, "seats_used": 46}, "message": "ok"})
    api.error("partnerSyncCompanySeats", 500, "SERVER_ERROR", "Try again.")

    result = run("seats", "sync", "--all", "-o", "csv")

    assert result.exit_code == ExitCode.PARTIAL
    rows = list(csv.DictReader(io.StringIO(result.stdout)))
    assert [row["result"] for row in rows] == ["synced", "skipped: suspended", "failed: SERVER_ERROR Try again."]
    assert rows[0]["seats_used"] == "46"


# reconcile ------------------------------------------------------------------------------------------


def write(path: Path, text: str) -> str:
    path.write_text(text, encoding="utf-8")
    return str(path)


def reconcile_rows(result: Result) -> dict[str, dict[str, str]]:
    rows = list(csv.DictReader(io.StringIO(result.stdout)))
    return {row["company_name"] or row["psa_company"]: row for row in rows}


def test_reconcile_prints_the_differences(run: Run, api: SpecMock, tmp_path: Path) -> None:
    api.respond("partnerListCompanies", PORTFOLIO)
    source = write(
        tmp_path / "psa.csv",
        (
            "Company,Agreement,Quantity\n"
            "acme example ltd,Security Awareness,50.00\n"
            "Globex Example GmbH,Security Awareness,15\n"
            "Globex Example GmbH,Security Awareness add-on,10\n"
            "Initech Example Inc,Security Awareness,30\n"
            "Hooli Example,Security Awareness,8\n"
        ),
    )

    result = run("seats", "reconcile", "--from", source, "-o", "csv")

    assert result.exit_code == ExitCode.OK
    rows = reconcile_rows(result)
    assert rows["Acme Example Ltd"]["status"] == "in_sync"
    assert rows["Globex Example GmbH"]["status"] == "differs"
    assert rows["Globex Example GmbH"]["psa_seats"] == "25"
    assert rows["Globex Example GmbH"]["delta"] == "5"
    assert rows["Globex Example GmbH"]["over_contract"] == "false"
    assert rows["Initech Example Inc"]["status"] == "unlimited"
    assert rows["Hooli Example"]["status"] == "unmatched"
    assert rows["Umbrella Example"]["status"] == "not_in_psa"
    assert "partnerUpdateCompanySeats" not in api.ids()


def test_reconcile_apply_sets_limits_and_keeps_types(run: Run, api: SpecMock, tmp_path: Path) -> None:
    api.respond("partnerListCompanies", PORTFOLIO)
    source = write(tmp_path / "psa.csv", "Company;Seats\nAcme Example Ltd;60\nGlobex Example GmbH;25\n")

    result = run("seats", "reconcile", "--from", source, "--apply", "--ignore-unlisted", "-o", "csv")

    assert result.exit_code == ExitCode.OK
    bodies = {call.request.url.path.split("/")[-2]: call.json() for call in api.of("partnerUpdateCompanySeats")}
    assert bodies == {
        "101": {"seat_limit": 60, "seat_limit_type": "hard"},
        "102": {"seat_limit": 25, "seat_limit_type": "soft"},
    }
    rows = reconcile_rows(result)
    assert rows["Acme Example Ltd"]["result"] == "applied"
    assert "Umbrella Example" not in rows


def test_reconcile_apply_with_type_sets_unlimited_companies(run: Run, api: SpecMock, tmp_path: Path) -> None:
    api.respond("partnerListCompanies", PORTFOLIO)
    source = write(tmp_path / "psa.csv", "client,licenses\nInitech Example Inc,30\n")

    run("seats", "reconcile", "--from", source, "--apply", "--type", "hard", "--ignore-unlisted")

    assert api.of("partnerUpdateCompanySeats")[0].json() == {"seat_limit": 30, "seat_limit_type": "hard"}


def test_reconcile_apply_failure_is_partial(run: Run, api: SpecMock, tmp_path: Path) -> None:
    api.respond("partnerListCompanies", PORTFOLIO)
    api.error("partnerUpdateCompanySeats", 403, "FORBIDDEN", "Company is suspended.")
    source = write(tmp_path / "psa.csv", "Company,Seats\nAcme Example Ltd,60\n")

    result = run("seats", "reconcile", "--from", source, "--apply", "--ignore-unlisted", "-o", "csv")

    assert result.exit_code == ExitCode.PARTIAL
    assert reconcile_rows(result)["Acme Example Ltd"]["result"] == "failed: FORBIDDEN Company is suspended."


def test_reconcile_matches_through_the_mapping_file(run: Run, api: SpecMock, tmp_path: Path) -> None:
    api.respond("partnerListCompanies", PORTFOLIO)
    mapping = write(
        tmp_path / "mapping.yaml", ("companies:\n  101: {psa_id: ACME001}\n  102: {psa_name: Globex (DE)}\n")
    )
    source = write(
        tmp_path / "psa.csv",
        ("Account ID,Account Name,Units\nACME001,Acme Ltd (PSA spelling),50\nG-1,Globex (DE),20\n\n"),
    )

    result = run(
        "seats", "reconcile", "--from", source, "--mapping", mapping, "--ignore-unlisted", "--fail-on-diff", "-o", "csv"
    )

    assert result.exit_code == ExitCode.OK
    rows = reconcile_rows(result)
    assert rows["Acme Example Ltd"]["status"] == "in_sync"
    assert rows["Acme Example Ltd"]["psa_id"] == "ACME001"
    assert rows["Globex Example GmbH"]["status"] == "in_sync"
    assert rows["Globex Example GmbH"]["over_contract"] == "true"


def test_reconcile_by_empowsec_id_and_fail_on_diff(run: Run, api: SpecMock, tmp_path: Path) -> None:
    api.respond("partnerListCompanies", PORTFOLIO)
    source = write(tmp_path / "psa.csv", "\ufeffempowsec_company_id,seats\n104,12\n")

    result = run("seats", "reconcile", "--from", source, "--ignore-unlisted", "--fail-on-diff", "-o", "csv")

    assert result.exit_code == ExitCode.DIFFERENCES
    assert reconcile_rows(result)["Umbrella Example"]["delta"] == "2"


@pytest.mark.parametrize(
    ("content", "options", "message"),
    [
        ("Company,Seats\nAcme,ten\n", [], "is not a whole, non-negative number"),
        ("Company,Seats\nAcme,2.5\n", [], "is not a whole, non-negative number"),
        ("Name,Total\nAcme,5\n", [], "Cannot find the seats column"),
        ("Notes,Seats\nAcme,5\n", [], "Cannot find a client column"),
        ("Company,Seats\nAcme,5\n", ["--seats-column", "Licences Total"], "The CSV has no column 'Licences Total'"),
        ("empowsec_company_id,Seats\nabc,5\n", [], "is not an EmpowSec company ID"),
        ("", [], "is empty"),
    ],
)
def test_reconcile_rejects_bad_input(
    run: Run, api: SpecMock, tmp_path: Path, content: str, options: list[str], message: str
) -> None:
    source = write(tmp_path / "psa.csv", content)

    result = run("seats", "reconcile", "--from", source, *options)

    assert result.exit_code == ExitCode.CONFIG
    assert message in result.stderr
    assert api.calls == []


def test_reconcile_missing_file(run: Run, api: SpecMock, tmp_path: Path) -> None:
    result = run("seats", "reconcile", "--from", str(tmp_path / "nope.csv"))

    assert result.exit_code == ExitCode.CONFIG
    assert "Cannot read" in result.stderr
