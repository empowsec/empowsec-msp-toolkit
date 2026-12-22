"""The mapping file: how empowsec companies are called in your PSA and which product code they bill under.

Used by ``usage export`` (product codes, PSA identifiers, billable quantity) and ``seats reconcile``
(matching PSA rows to empowsec companies). YAML::

    default_product_code: EMPOWSEC-SAT        # product / service code in your PSA
    quantity: seats_used                      # seats_used | seat_limit | max | active_users
    skip_statuses: [suspended]                # companies left out of the export
    companies:
      101:                                    # empowsec company ID
        psa_id: "ACME001"                     # company / account identifier in the PSA
        psa_name: "Acme Example Limited"      # name as the PSA writes it
        product_code: EMPOWSEC-SAT-PLUS       # overrides default_product_code
        agreement: "Managed Security"         # agreement / contract name, copied to the export
        quantity: seat_limit                  # overrides quantity for this company
        skip: false                           # true leaves the company out
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from .context import normalize_name
from .errors import ConfigError

QUANTITY_RULES = ("seats_used", "seat_limit", "max", "active_users")


@dataclass
class CompanyMapping:
    company_id: int
    psa_id: str | None = None
    psa_name: str | None = None
    product_code: str | None = None
    agreement: str | None = None
    quantity: str | None = None
    skip: bool = False


@dataclass
class PsaMapping:
    default_product_code: str | None = None
    quantity: str = "seats_used"
    skip_statuses: list[str] = field(default_factory=list)
    companies: dict[int, CompanyMapping] = field(default_factory=dict)

    def for_company(self, company_id: int) -> CompanyMapping:
        return self.companies.get(company_id) or CompanyMapping(company_id=company_id)

    def company_by_psa_id(self, psa_id: str) -> CompanyMapping | None:
        wanted = psa_id.strip().casefold()
        for item in self.companies.values():
            if item.psa_id is not None and item.psa_id.strip().casefold() == wanted:
                return item
        return None

    def company_by_psa_name(self, psa_name: str) -> CompanyMapping | None:
        wanted = normalize_name(psa_name)
        for item in self.companies.values():
            if item.psa_name is not None and normalize_name(item.psa_name) == wanted:
                return item
        return None

    def uses_active_users(self) -> bool:
        return self.quantity == "active_users" or any(c.quantity == "active_users" for c in self.companies.values())


def _optional_str(value: Any, where: str) -> str | None:
    if value is None:
        return None
    if isinstance(value, (str, int)) and not isinstance(value, bool):
        return str(value)
    raise ConfigError(f"{where} must be text.")


def _quantity(value: Any, where: str) -> str:
    if value not in QUANTITY_RULES:
        raise ConfigError(f"{where} must be one of {', '.join(QUANTITY_RULES)}.")
    return str(value)


def parse_mapping(data: Any, source: str = "mapping") -> PsaMapping:
    if data is None:
        return PsaMapping()
    if not isinstance(data, Mapping):
        raise ConfigError(f"{source}: the mapping file must be a YAML mapping.")
    allowed = {"default_product_code", "quantity", "skip_statuses", "companies"}
    unknown = sorted(set(data) - allowed)
    if unknown:
        raise ConfigError(f"{source}: unknown keys {', '.join(map(str, unknown))}.")
    result = PsaMapping(
        default_product_code=_optional_str(data.get("default_product_code"), f"{source}: default_product_code"),
        quantity=_quantity(data.get("quantity", "seats_used"), f"{source}: quantity"),
    )
    statuses = data.get("skip_statuses") or []
    if not isinstance(statuses, list) or not all(isinstance(s, str) for s in statuses):
        raise ConfigError(f"{source}: skip_statuses must be a list of statuses.")
    result.skip_statuses = [s.casefold() for s in statuses]
    companies = data.get("companies") or {}
    if not isinstance(companies, Mapping):
        raise ConfigError(f"{source}: companies must map empowsec company IDs to settings.")
    company_keys = {"psa_id", "psa_name", "product_code", "agreement", "quantity", "skip"}
    for raw_id, settings in companies.items():
        where = f"{source}: companies.{raw_id}"
        try:
            company_id = int(raw_id)
        except (TypeError, ValueError):
            raise ConfigError(f"{where}: the key must be an empowsec company ID (a number).") from None
        settings = settings or {}
        if not isinstance(settings, Mapping):
            raise ConfigError(f"{where} must be a mapping.")
        unknown = sorted(set(settings) - company_keys)
        if unknown:
            raise ConfigError(f"{where}: unknown keys {', '.join(map(str, unknown))}.")
        skip = settings.get("skip", False)
        if not isinstance(skip, bool):
            raise ConfigError(f"{where}.skip must be true or false.")
        quantity = settings.get("quantity")
        result.companies[company_id] = CompanyMapping(
            company_id=company_id,
            psa_id=_optional_str(settings.get("psa_id"), f"{where}.psa_id"),
            psa_name=_optional_str(settings.get("psa_name"), f"{where}.psa_name"),
            product_code=_optional_str(settings.get("product_code"), f"{where}.product_code"),
            agreement=_optional_str(settings.get("agreement"), f"{where}.agreement"),
            quantity=_quantity(quantity, f"{where}.quantity") if quantity is not None else None,
            skip=skip,
        )
    return result


def load_mapping(path: str | None) -> PsaMapping:
    if not path:
        return PsaMapping()
    file = Path(path).expanduser()
    try:
        data = yaml.safe_load(file.read_text(encoding="utf-8-sig"))
    except OSError as error:
        raise ConfigError(f"Cannot read the mapping file {file}: {error.strerror or error}") from error
    except yaml.YAMLError as error:
        raise ConfigError(f"The mapping file {file} is not valid YAML: {error}") from error
    return parse_mapping(data, str(file))
