"""The CSV examples of the PSA guides in docs/psa are read as the guides say."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from empowsec_msp.commands.seats import read_psa_csv

GUIDES = Path(__file__).resolve().parents[2] / "docs" / "psa"
CSV_BLOCK = re.compile(r"```csv\n(.*?)```", re.DOTALL)
PSA_ID_OPTION = re.compile(r'--psa-id-column "([^"]+)"')


@pytest.mark.parametrize("guide", ["connectwise-psa.md", "autotask.md", "halopsa.md"])
def test_guide_csv_example_is_read(guide: str, tmp_path: Path) -> None:
    text = (GUIDES / guide).read_text(encoding="utf-8")
    blocks = CSV_BLOCK.findall(text)
    assert len(blocks) == 1
    file = tmp_path / "psa-seats.csv"
    file.write_text(blocks[0], encoding="utf-8")
    option = PSA_ID_OPTION.search(text)

    lines = read_psa_csv(str(file), psa_id_column=option.group(1) if option else None)

    assert len(lines) == 1
    assert lines[0].seats == 50
    assert lines[0].company == "Acme Example Limited"
    assert lines[0].psa_id


def test_guides_mention_that_no_psa_api_is_called() -> None:
    for guide in ["README.md", "connectwise-psa.md", "autotask.md", "halopsa.md"]:
        text = (GUIDES / guide).read_text(encoding="utf-8")
        assert "does not call" in text, guide
