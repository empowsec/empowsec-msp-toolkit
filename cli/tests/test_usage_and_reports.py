from __future__ import annotations

import csv
import io
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
import pytest

from conftest import Result, SpecMock
from empowsec_msp.errors import ExitCode

Run = Callable[..., Result]

USAGE = {
    "data": {
        "summary": {
            "total_pool": 100,
            "total_allocated": 80,
            "total_used": 62,
            "available_to_allocate": 20,
            "utilization_percent": 62,
        },
        "true_up": {"needs_true_up": False, "overage": 0},
        "companies": [
            {
                "id": 101,
                "name": "Acme Example Ltd",
                "status": "active",
                "seats": {"limit": 50, "limit_type": "hard", "used": 45, "utilization_percent": 90},
            },
            {
                "id": 102,
                "name": "Globex Example GmbH",
                "status": "active",
                "seats": {"limit": 20, "limit_type": "soft", "used": 25, "utilization_percent": 125},
            },
            {
                "id": 103,
                "name": "-Initech Example",
                "status": "suspended",
                "seats": {"limit": 10, "limit_type": "hard", "used": 0, "utilization_percent": 0},
            },
        ],
    }
}


def lines(result: Result) -> list[dict[str, str]]:
    return list(csv.DictReader(io.StringIO(result.stdout)))


def test_usage_export_csv_with_defaults(run: Run, api: SpecMock) -> None:
    api.respond("partnerUsageReport", USAGE)

    result = run("usage", "export", "--month", "2026-11")

    assert result.exit_code == ExitCode.OK
    rows = lines(result)
    assert [row["company_id"] for row in rows] == ["101", "102", "103"]
    assert rows[0]["billing_month"] == "2026-11"
    assert rows[0]["quantity"] == "45"
    assert rows[0]["quantity_rule"] == "seats_used"
    assert rows[0]["psa_name"] == "Acme Example Ltd"
    assert rows[2]["company_name"] == "'-Initech Example"
    assert rows[0]["snapshot_at"].endswith("Z")
    assert "active_users" not in rows[0]
    assert api.ids() == ["partnerUsageReport"]


def test_usage_export_with_mapping_and_active_users(run: Run, api: SpecMock, tmp_path: Path) -> None:
    api.respond("partnerUsageReport", USAGE)
    totals = {"101": 44, "102": 23, "103": 0}

    def users(request: httpx.Request) -> httpx.Response:
        company_id = request.url.path.split("/")[-2]
        assert request.url.params["active"] == "true"
        assert request.url.params["per_page"] == "1"
        meta = {"current_page": 1, "last_page": totals[company_id], "per_page": 1, "total": totals[company_id]}
        return httpx.Response(200, json={"data": [], "meta": meta})

    api.add("partnerListUsers", users)
    mapping = tmp_path / "mapping.yaml"
    mapping.write_text(
        "default_product_code: EMPOWSEC-SAT\n"
        "quantity: max\n"
        "skip_statuses: [Suspended]\n"
        "companies:\n"
        "  101: {psa_id: ACME001, psa_name: Acme Example Limited, product_code: EMPOWSEC-SAT-PLUS,"
        " agreement: Managed Security, quantity: active_users}\n",
        encoding="utf-8",
    )

    result = run("usage", "export", "--month", "2026-11", "--mapping", str(mapping))

    rows = lines(result)
    assert [row["company_id"] for row in rows] == ["101", "102"]
    acme, globex = rows
    assert (acme["psa_id"], acme["psa_name"], acme["product_code"], acme["agreement"]) == (
        "ACME001",
        "Acme Example Limited",
        "EMPOWSEC-SAT-PLUS",
        "Managed Security",
    )
    assert (acme["quantity"], acme["quantity_rule"], acme["active_users"]) == ("44", "active_users", "44")
    assert (globex["quantity"], globex["quantity_rule"], globex["product_code"]) == ("25", "max", "EMPOWSEC-SAT")


def test_usage_export_json_document(run: Run, api: SpecMock, tmp_path: Path) -> None:
    api.respond("partnerUsageReport", USAGE)
    out = tmp_path / "usage.json"

    result = run(
        "usage",
        "export",
        "--month",
        "2026-11",
        "--format",
        "json",
        "--quantity",
        "seat_limit",
        "--skip-suspended",
        "--out",
        str(out),
    )

    assert "Wrote 2 lines for 2026-11" in result.stderr
    assert result.stdout == ""
    document = json.loads(out.read_text(encoding="utf-8"))
    assert document["billing_month"] == "2026-11"
    assert document["summary"]["total_pool"] == 100
    assert [line["quantity"] for line in document["lines"]] == [50, 20]


def test_usage_export_skip_zero(run: Run, api: SpecMock) -> None:
    api.respond("partnerUsageReport", USAGE)

    result = run("usage", "export", "--skip-zero", "-o", "json")

    assert [line["company_id"] for line in json.loads(result.stdout)["lines"]] == [101, 102]


@pytest.mark.parametrize("month", ["2026-13", "26-11", "2026-1", "2999-01"])
def test_usage_export_rejects_bad_months(run: Run, api: SpecMock, month: str) -> None:
    result = run("usage", "export", "--month", month)

    assert result.exit_code == ExitCode.USAGE
    assert api.calls == []


@pytest.mark.parametrize(
    ("content", "message"),
    [
        ("quantity: everything\n", "quantity must be one of"),
        ("companies:\n  acme: {psa_id: A}\n", "must be an EmpowSec company ID"),
        ("companies:\n  101: {price: 3}\n", "unknown keys price"),
        ("colour: blue\n", "unknown keys colour"),
        ("- 1\n- 2\n", "must be a YAML mapping"),
        ("companies: [1, 2]\n", "companies must map"),
        ("companies:\n  101: {skip: maybe}\n", "skip must be true or false"),
        ("a: [\n", "not valid YAML"),
    ],
)
def test_bad_mapping_files(run: Run, api: SpecMock, tmp_path: Path, content: str, message: str) -> None:
    mapping = tmp_path / "mapping.yaml"
    mapping.write_text(content, encoding="utf-8")

    result = run("usage", "export", "--mapping", str(mapping))

    assert result.exit_code == ExitCode.CONFIG
    assert message in result.stderr


# reports --------------------------------------------------------------------------------------------


def test_report_per_company_with_names(run: Run, api: SpecMock) -> None:
    result = run("reports", "phishing", "--start", "2026-09-01", "--end", "2026-11-30", "--format", "csv")

    assert result.exit_code == ExitCode.OK
    call = api.of("partnerPhishingReport")[0]
    assert call.params == {"start_date": "2026-09-01", "end_date": "2026-11-30"}
    rows = lines(result)
    assert rows[0]["company_id"] == "101"
    assert rows[0]["company_name"] == "Acme Corp"
    assert rows[0]["click_rate"] == "7.6"
    assert rows[0]["start"] == "2026-09-01"


@pytest.mark.parametrize(
    ("report", "operation"),
    [("training", "partnerTrainingReport"), ("sms", "partnerSmsReport"), ("voice", "partnerVoiceReport")],
)
def test_every_report_kind(run: Run, api: SpecMock, report: str, operation: str) -> None:
    result = run("reports", report, "-o", "json")

    assert api.ids()[0] == operation
    assert json.loads(result.stdout)[0]["company_name"] == "Acme Corp"


def test_report_filtered_by_company(run: Run, api: SpecMock) -> None:
    data: dict[str, Any] = {
        "date_range": {"start": "2026-09-01", "end": "2026-11-30"},
        "summary": {},
        "by_company": [
            {"company_id": 101, "total_assignments": 10, "completed": 5, "completion_rate": 50.0},
            {"company_id": 102, "total_assignments": 4, "completed": 4, "completion_rate": 100.0},
        ],
    }
    api.respond("partnerTrainingReport", {"data": data})

    result = run("reports", "training", "--company", "102", "-o", "json")

    assert [row["company_id"] for row in json.loads(result.stdout)] == [102]


def test_report_summary(run: Run, api: SpecMock) -> None:
    result = run("reports", "voice", "--summary", "-o", "json")

    summary = json.loads(result.stdout)
    assert summary["report"] == "voice"
    assert summary["calls_dialed"] == 40
    assert api.ids() == ["partnerVoiceReport"]


def test_report_without_companies_scope_still_works_by_id(run: Run, api: SpecMock) -> None:
    api.error("partnerListCompanies", 403, "FORBIDDEN", "Missing required scope: companies:read")

    result = run("reports", "phishing", "--company", "101", "-o", "csv")

    assert result.exit_code == ExitCode.OK
    assert "company names are left empty" in result.stderr
    assert lines(result)[0]["company_name"] == ""


def test_report_by_name_without_companies_scope_fails(run: Run, api: SpecMock) -> None:
    api.error("partnerListCompanies", 403, "FORBIDDEN", "Missing required scope: companies:read")

    result = run("reports", "phishing", "--company", "Acme Corp")

    assert result.exit_code == ExitCode.AUTH
    assert "companies:read" in result.stderr


@pytest.mark.parametrize(
    "argv",
    [
        ["reports", "sms", "--start", "2026-12-01", "--end", "2026-11-01"],
        ["reports", "sms", "--summary", "--company", "101"],
    ],
)
def test_report_usage_errors(run: Run, api: SpecMock, argv: list[str]) -> None:
    assert run(*argv).exit_code == ExitCode.USAGE


def test_report_rejects_bad_dates(run: Run, api: SpecMock, capsys: pytest.CaptureFixture[str]) -> None:
    assert run("reports", "sms", "--start", "01.09.2026").exit_code == ExitCode.USAGE
    assert "is not a date" in capsys.readouterr().err
