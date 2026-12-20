# Changelog

Every change to a published figure is listed here, newest first. This file will feed the planned RSS feed.

## Unreleased

- Added County Assembly (MCA) elections: every 2017 candidate in 1,447 wards (IEBC 2017 Data Report, section 5.7) in
  `results` and `result_units`, and winners for 2013 (gazette schedule in IEBC 2013 Election Data) and 2017 in `winners`.
  Four checks compare them with the seat tables the two reports print.
- Added `register_2026`: registered voters at 8 December 2026 by county and constituency, age band and sex (IEBC
  PR050/151226), with four checks.
- Added `registration_drive_2026`: new voters, transfers and changes of particulars by county, 30 March to 28 April 2026
  (IEBC PR028/300426), with one check.
- `constituencies_1997_2007` now gives the county each old constituency lies in (`county_code`, `county_match`), with one
  check.
- Added `docs/KNOWN_GAPS.md` and `.zenodo.json`.

## 1.0.1 (2026-12-20)

- Added the 2022 presidential candidates, running mates and parties, extracted from Gazette Notice 7995, with a check against the tables.

## 1.0.0 (2026-12-20)

- First release: results 1992 to 2022 and the 2022 register of voters from official documents, 13 tables, 24 checks.
