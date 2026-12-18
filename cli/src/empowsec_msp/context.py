"""What every command gets: the profile, the API client (created on first use), output helpers and
company lookup by ID or name."""

from __future__ import annotations

import sys
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from typing import Literal, TextIO

from empowsec import PartnerClient
from empowsec.models import PartnerCompany

from . import __version__
from .config import Config, Profile, resolve_credentials
from .errors import CliError, ConfigError, ExitCode
from .output import Row, render_object, render_rows

USER_AGENT = f"empowsec-msp/{__version__}"


def normalize_name(name: str) -> str:
    """Company names compare without case and repeated whitespace."""
    return " ".join(name.split()).casefold()


@dataclass
class Context:
    config: Config
    profile_name: str | None = None
    explicit_output: str | None = None
    """The format given on the command line (``-o``/``--format``), if any."""
    base_url: str | None = None
    stdout: TextIO = field(default_factory=lambda: sys.stdout)
    stderr: TextIO = field(default_factory=lambda: sys.stderr)
    _profile: Profile | None = None
    _client: PartnerClient | None = None
    _companies: list[PartnerCompany] | None = None

    @property
    def profile(self) -> Profile:
        """The active profile: ``--profile``, ``EMPOWSEC_MSP_PROFILE`` or the default profile."""
        if self._profile is None:
            self._profile = self.config.profile(self.profile_name)
        return self._profile

    @property
    def output_format(self) -> str:
        if self.explicit_output:
            return self.explicit_output
        try:
            return self.profile.output or "table"
        except ConfigError:
            return "table"

    # Client ---------------------------------------------------------------------------------------

    @property
    def client(self) -> PartnerClient:
        if self._client is None:
            credentials = resolve_credentials(self.profile)
            self._client = PartnerClient(
                credentials.api_key,
                client_id=credentials.client_id,
                client_secret=credentials.client_secret,
                scopes=credentials.scopes,
                base_url=self.base_url or self.profile.base_url,
                default_headers={"User-Agent": USER_AGENT},
            )
        return self._client

    def close(self) -> None:
        if self._client is not None:
            self._client.close()
            self._client = None

    # Output ---------------------------------------------------------------------------------------

    def rows(self, rows: Iterable[Row], columns: Sequence[str] | None = None, fmt: str | None = None) -> None:
        render_rows(rows, fmt or self.output_format, self.stdout, columns)

    def object(self, item: Row, fmt: str | None = None) -> None:
        render_object(item, fmt or self.output_format, self.stdout)

    def note(self, message: str) -> None:
        """A message for people (stderr), never mixed into the data on stdout."""
        self.stderr.write(message + "\n")

    # Companies ------------------------------------------------------------------------------------

    def all_companies(self) -> list[PartnerCompany]:
        """Every company of the partner account (fetched once per command)."""
        if self._companies is None:
            self._companies = self.client.companies.list(per_page=100).to_list()
        return self._companies

    def find_companies_by_name(self, name: str) -> list[PartnerCompany]:
        """Companies whose name equals ``name`` (ignoring case and repeated spaces)."""
        wanted = normalize_name(name)
        if self._companies is not None:
            candidates: Iterable[PartnerCompany] = self._companies
        else:
            candidates = self.client.companies.list(search=name.strip(), per_page=100)
        return [company for company in candidates if normalize_name(str(company.get("name", ""))) == wanted]

    def company_id(self, reference: str) -> int:
        """A company ID from ``101``, ``id:101`` or a company name (``name:2024`` for a numeric name)."""
        reference = reference.strip()
        if reference.startswith("id:"):
            reference = reference[3:]
            if not reference.isdigit():
                raise CliError(f"Not a company ID: {reference!r}", ExitCode.USAGE)
            return int(reference)
        if reference.isdigit():
            return int(reference)
        name = reference[5:] if reference.startswith("name:") else reference
        matches = self.find_companies_by_name(name)
        if not matches:
            raise CliError(f"No company named {name!r}.", ExitCode.NOT_FOUND)
        if len(matches) > 1:
            ids = ", ".join(str(company["id"]) for company in matches)
            raise CliError(f"Several companies are named {name!r} (IDs {ids}); use the ID.", ExitCode.USAGE)
        return int(matches[0]["id"])


SeatLimitType = Literal["hard", "soft", "unlimited"]
SEAT_LIMIT_TYPES: tuple[SeatLimitType, ...] = ("hard", "soft", "unlimited")


def seat_limit_type(value: object) -> SeatLimitType:
    """``hard``, ``soft`` or ``unlimited``, checked."""
    for limit_type in SEAT_LIMIT_TYPES:
        if value == limit_type:
            return limit_type
    raise CliError(f"Unknown seat limit type {value!r}: use hard, soft or unlimited.", ExitCode.USAGE)
