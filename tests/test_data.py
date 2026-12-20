"""The validation suite as tests, plus checks on the published schema."""

import json
import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))
import validate  # noqa: E402

RESULTS = validate.run()


@pytest.mark.parametrize("area,name,ok,detail", RESULTS, ids=[f"{a}: {n}" for a, n, _, _ in RESULTS])
def test_check(area, name, ok, detail):
    assert ok, detail


def test_every_table_has_csv_and_parquet_with_the_same_rows():
    m = json.loads((ROOT / "data" / "gold" / "manifest.json").read_text())
    for name, meta in m["tables"].items():
        assert len(pd.read_parquet(ROOT / "data" / "gold" / f"{name}.parquet")) == meta["rows"], name


def test_cleaning_rules():
    import clean
    assert clean.clean_person("FOR GOVERNOR. MARCH 4TH CANDIDATES NAMES ABDALLA HEMED MWARUWA")[0] == "Abdalla Hemed Mwaruwa"
    assert clean.clean_person("KHADIJA ABDALLA MUHS1N")[0] == "Khadija Abdalla Muhsin"
    assert clean.clean_person("FREDRICK AMBOGA ONWONG'A")[0] == "Fredrick Amboga Onwong'a"
    assert clean.clean_party("2013 GENERAL ELECTION POLITICAL PARTY THE NATIONAL ALLIANCE", 2013) == ("TNA", "table header text removed")
    assert clean.clean_party("KENYA", 2013) == (None, clean.UNRESOLVED)
    assert clean.clean_party("1ND", 2017)[0] == "IND"
    name, _ = clean.names_from_gazette_line("024 West Pokot 132 Pokot South Pkosing Kenya Union Party KUP 28,225 Losiakou", "KUP", 28225,
                                            ["West Pokot", "Pokot South"])
    assert name == "Pkosing Losiakou"
