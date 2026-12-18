"""Shared fixtures. Every test runs offline: a mock built from the OpenAPI description's examples answers
every request, and anything it does not recognise fails the test."""

from __future__ import annotations

import io
import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx
import pytest
import respx
import yaml

from empowsec_msp.cli import main
from empowsec_msp.operations import COMMAND_OPERATIONS

SPEC_FILE = Path(__file__).resolve().parents[2] / "spec" / "empowsec-api.yaml"
BASE_URL = "https://api.empowsec.test"
PARTNER_KEY = "rsk_test_EXAMPLEpartnerKEY0000000000000000"
_METHODS = ("get", "post", "put", "patch", "delete")


def load_spec() -> dict[str, Any]:
    data = yaml.safe_load(SPEC_FILE.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    return data


SPEC = load_spec()


@dataclass
class Operation:
    operation_id: str
    method: str
    path: str
    pattern: re.Pattern[str]
    status: int
    example: Any


def _resolve(item: dict[str, Any]) -> dict[str, Any]:
    while "$ref" in item:
        node: Any = SPEC
        for part in item["$ref"].removeprefix("#/").split("/"):
            node = node[part]
        item = node
    return item


def _success_example(operation: dict[str, Any]) -> tuple[int, Any]:
    for status, response in operation.get("responses", {}).items():
        if not str(status).startswith("2"):
            continue
        response = _resolve(response)
        content = (response.get("content") or {}).get("application/json") or {}
        if "examples" in content:
            return int(status), next(iter(content["examples"].values()))["value"]
        return int(status), content.get("example")
    raise AssertionError(f"{operation['operationId']} has no success response")


def spec_operations() -> dict[str, Operation]:
    operations: dict[str, Operation] = {}
    for path, item in SPEC["paths"].items():
        pattern = re.compile("^" + re.sub(r"\\\{[^}]+\\\}", "[^/]+", re.escape(path)) + "$")
        for method in _METHODS:
            if method in item:
                operation = item[method]
                status, example = _success_example(operation)
                operations[operation["operationId"]] = Operation(
                    operation["operationId"], method.upper(), path, pattern, status, example
                )
    return operations


OPERATIONS = spec_operations()


@dataclass
class Call:
    operation_id: str
    request: httpx.Request

    def json(self) -> Any:
        import json

        return json.loads(self.request.content or b"null")

    @property
    def params(self) -> dict[str, str]:
        return dict(self.request.url.params)


Responder = Callable[[httpx.Request], httpx.Response]


@dataclass
class SpecMock:
    """Answers every request with the matching operation's example, unless a test set something else."""

    calls: list[Call] = field(default_factory=list)
    unmatched: list[str] = field(default_factory=list)
    overrides: dict[str, list[Responder]] = field(default_factory=dict)

    def respond(self, operation_id: str, json: Any = None, status: int | None = None) -> None:
        """Queue an answer for ``operation_id``. Answers are used in order; the last one stays."""
        assert operation_id in OPERATIONS, operation_id
        code = status or OPERATIONS[operation_id].status

        def responder(request: httpx.Request) -> httpx.Response:
            return httpx.Response(code, json=json)

        self.add(operation_id, responder)

    def add(self, operation_id: str, responder: Responder) -> None:
        self.overrides.setdefault(operation_id, []).append(responder)

    def error(self, operation_id: str, http_status: int, code: str, message: str = "Refused.", **details: Any) -> None:
        body: dict[str, Any] = {"message": message, "error": {"code": code, "message": message}}
        if details:
            body["error"]["details"] = details
        self.respond(operation_id, body, http_status)

    def ids(self) -> list[str]:
        return [call.operation_id for call in self.calls]

    def of(self, operation_id: str) -> list[Call]:
        return [call for call in self.calls if call.operation_id == operation_id]

    def handle(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        for operation in OPERATIONS.values():
            if operation.method == request.method and operation.pattern.match(path):
                self.calls.append(Call(operation.operation_id, request))
                queue = self.overrides.get(operation.operation_id)
                if queue:
                    responder = queue.pop(0) if len(queue) > 1 else queue[0]
                    return responder(request)
                return httpx.Response(operation.status, json=operation.example)
        self.unmatched.append(f"{request.method} {path}")
        return httpx.Response(501, json={"error": {"code": "NOT_IN_SPEC", "message": "not in the spec"}})


@pytest.fixture(autouse=True)
def _environment(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    for name in (
        "EMPOWSEC_API_KEY",
        "EMPOWSEC_CLIENT_ID",
        "EMPOWSEC_CLIENT_SECRET",
        "EMPOWSEC_BASE_URL",
        "EMPOWSEC_MSP_PROFILE",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("EMPOWSEC_MSP_CONFIG", str(tmp_path / "config" / "config.toml"))
    monkeypatch.setattr("time.sleep", lambda _delay: None)


@pytest.fixture
def api() -> Iterator[SpecMock]:
    mock = SpecMock()
    with respx.mock(base_url=BASE_URL, assert_all_called=False, assert_all_mocked=True) as router:
        router.route().mock(side_effect=mock.handle)
        yield mock
    assert not mock.unmatched, f"requests outside the spec: {mock.unmatched}"


@dataclass
class Result:
    exit_code: int
    stdout: str
    stderr: str
    calls: list[str]


TOP_LEVEL = ("companies", "onboard", "seats", "usage", "reports", "dead-accounts", "profile")


def command_key(argv: list[str]) -> str:
    """``companies list`` from ``-o json companies list --search x``."""
    start = next(index for index, arg in enumerate(argv) if arg in TOP_LEVEL)
    if argv[start] == "onboard":
        return "onboard"
    action = next(arg for arg in argv[start + 1 :] if not arg.startswith("-"))
    return f"{argv[start]} {action}"


@pytest.fixture
def run(api: SpecMock, monkeypatch: pytest.MonkeyPatch) -> Callable[..., Result]:
    """Run the CLI with a Partner API key against the mock; checks that only claimed operations are called."""
    monkeypatch.setenv("EMPOWSEC_API_KEY", PARTNER_KEY)

    def runner(*argv: str, check_claims: bool = True) -> Result:
        out, err = io.StringIO(), io.StringIO()
        before = len(api.calls)
        code = main(["--base-url", BASE_URL, *argv], stdout=out, stderr=err)
        called = [call.operation_id for call in api.calls[before:]]
        if check_claims:
            key = command_key(list(argv))
            claimed = set(COMMAND_OPERATIONS[key])
            assert set(called) <= claimed, f"{key} called {set(called) - claimed} without claiming it"
        return Result(code, out.getvalue(), err.getvalue(), called)

    return runner
