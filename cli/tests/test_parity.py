"""The commands use only operations of the OpenAPI description, exactly the ones they claim, and the
README's scope table matches the description."""

from __future__ import annotations

import re
from collections.abc import Callable
from pathlib import Path

import pytest

from conftest import OPERATIONS, SPEC, Result, SpecMock, command_key
from empowsec_msp.operations import COMMAND_OPERATIONS, operations_used

Run = Callable[..., Result]
README = Path(__file__).resolve().parents[1] / "README.md"


def scenarios(tmp_path: Path) -> list[list[str]]:
    clients = tmp_path / "clients.yaml"
    clients.write_text(
        "clients:\n"
        "  - {name: Acme Corp, contact_email: it-admin@acme.example.com, seats: 50,"
        " admins: [{name: Jane Example, email: jane.example@acme.example.com}]}\n"
        "  - {name: Globex Example, contact_email: it@globex.example.com, seats: 10}\n",
        encoding="utf-8",
    )
    psa = tmp_path / "psa.csv"
    psa.write_text("Company,Seats\nAcme Corp,10\n", encoding="utf-8")
    return [
        ["companies", "list"],
        ["companies", "show", "Acme Corp"],
        [
            "companies",
            "create",
            "--name",
            "Acme Corp",
            "--contact-email",
            "it@acme.example.com",
            "--seat-limit-type",
            "unlimited",
        ],
        ["companies", "update", "Acme Corp", "--name", "Acme Corporation"],
        ["companies", "suspend", "Acme Corp", "--reason", "On hold."],
        ["companies", "unsuspend", "Acme Corp"],
        ["onboard", "--file", str(clients)],
        ["seats", "show"],
        ["seats", "show", "Acme Corp"],
        ["seats", "show", "--per-company"],
        ["seats", "set", "Acme Corp", "--limit", "5"],
        ["seats", "sync", "--all"],
        ["seats", "reconcile", "--from", str(psa), "--apply"],
        ["usage", "export", "--active-users"],
        ["reports", "training"],
        ["reports", "phishing"],
        ["reports", "sms"],
        ["reports", "voice"],
        ["dead-accounts", "list", "--company", "Acme Corp"],
        ["dead-accounts", "show", "42"],
        ["dead-accounts", "reactivate", "42"],
        ["dead-accounts", "dismiss", "42"],
        ["dead-accounts", "remove", "42", "--confirm"],
        ["profile", "list"],
        ["profile", "show"],
        ["profile", "add", "example"],
        ["profile", "remove", "example"],
        ["profile", "set-secret"],
        ["profile", "path"],
    ]


def test_claimed_operations_exist_in_the_spec() -> None:
    for command, operations in COMMAND_OPERATIONS.items():
        for operation_id in operations:
            assert operation_id in OPERATIONS, f"{command}: {operation_id} is not in the spec"
            assert OPERATIONS[operation_id].path.startswith("/api/v1/reseller/"), operation_id


def test_commands_call_exactly_what_they_claim(run: Run, api: SpecMock, tmp_path: Path) -> None:
    observed: dict[str, set[str]] = {}
    for argv in scenarios(tmp_path):
        result = run(*argv)
        key = command_key(argv)
        observed.setdefault(key, set()).update(result.calls)
        if not key.startswith("profile"):
            assert result.exit_code == 0, (argv, result.stderr)
    assert set(observed) == set(COMMAND_OPERATIONS), "a command has no parity scenario"
    for command, operations in COMMAND_OPERATIONS.items():
        assert observed[command] == set(operations), command


def _scopes(operation_id: str) -> set[str]:
    path = OPERATIONS[operation_id]
    operation = SPEC["paths"][path.path][path.method.lower()]
    return {scope for requirement in operation["security"] for scopes in requirement.values() for scope in scopes}


def test_readme_scope_table_matches_the_spec() -> None:
    text = README.read_text(encoding="utf-8")
    table = dict(re.findall(r"^\| `empowsec-msp ([a-z -]+?)` \| ([^|]+) \|", text, flags=re.MULTILINE))
    for command, operations in COMMAND_OPERATIONS.items():
        if not operations:
            continue
        expected = sorted(set().union(*(_scopes(operation) for operation in operations)))
        documented = sorted(re.findall(r"`([^`]+)`", table.get(command, "")))
        assert documented == expected, f"README scopes of {command}: {documented}, spec: {expected}"


def test_partner_operations_not_used_are_known() -> None:
    """Partner operations the CLI deliberately leaves out (deleting is left to the partner portal)."""
    partner = {op for op, item in OPERATIONS.items() if item.path.startswith("/api/v1/reseller/")}
    left_out = partner - operations_used()
    assert left_out == {
        "partnerIssueToken",  # called by the client library for OAuth profiles
        "partnerUpdateCompany",  # PUT; the CLI uses PATCH
        "partnerDeleteCompany",
        "partnerGetUser",
        "partnerUpdateUser",
        "partnerPatchUser",
        "partnerRemoveUser",
    }


@pytest.mark.parametrize("key", ["openapi", "info", "paths"])
def test_spec_copy_is_complete(key: str) -> None:
    assert key in SPEC
    assert str(SPEC["openapi"]).startswith("3.1")
