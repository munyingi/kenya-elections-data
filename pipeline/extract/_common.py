"""Shared helpers for the extractors."""

from __future__ import annotations

import csv
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "raw"
BRONZE = ROOT / "data" / "bronze"

# The usual spelling of four county names that the 2022 register prints differently
SHORT_NAME = {"Nairobi City": "Nairobi", "Tharaka - Nithi": "Tharaka-Nithi", "Elgeyo/Marakwet": "Elgeyo-Marakwet",
              "Taita Taveta": "Taita-Taveta"}


def county_places() -> list[dict]:
    """The 47 counties as {lvl, name, code}, from the 2022 register extract (run iebc_2022_register.py first)."""
    out = []
    with open(BRONZE / "iebc_2022_register_county.csv", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            code = int(r["county_code"])
            out.append({"lvl": "county", "name": SHORT_NAME.get(r["county_name"], r["county_name"]), "code": code})
            if r["county_name"] in SHORT_NAME:
                out.append({"lvl": "county", "name": r["county_name"], "code": code})
    return out
