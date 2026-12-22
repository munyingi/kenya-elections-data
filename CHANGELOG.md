# Changelog

Every change to a published figure is listed here, newest first. This file will feed the planned RSS feed.

## Unreleased

- Cleaned 2013 MCA candidate names (section 11). On some pages the ward name and the running number are printed in
  the name column, so names read "Gangoni 01 Albert Kiraga Hare" or "Valley Abdi Ibrahim Hassan" (the end of
  "Matopeni/Spring Valley"). A word is now removed only when every candidate of the ward carries it and it matches a
  ward or constituency name in the county, or stands before a running number; bare numbers are removed. On four
  Nairobi pages (Embakasi wards) the names were printed inside the party column; they are now separated using the
  party names printed elsewhere in the section. 388 candidate names and 35 party entries changed, and 7 gazetted winner names; no vote
  figure changed. The gazetted winner now matches the results leader in 1,386 of 1,422 wards (previously 1,379 of
  1,419).
- Corrected 2017 governor, senator, woman rep and MP candidate names. The extractor gave every wrapped name line to
  the row below it, so a name could lose its last part and the next candidate could gain it ("Migudo Peter Nyong'o"
  for Peter Anyang' Nyong'o; "Omar Hassan Ali Joho" for Hassan Ali Joho). Each wrapped line now goes to its own row,
  and letter-spaced surname endings are joined ("Lonyang'ap" plus "U O" is Lonyang'apuo). Winner names changed: 42
  governors, 18 senators, 15 woman reps, 1 MP. No vote figure changed; every party seat count still matches Tables 4
  to 7.
- Completed 136 2013 county assembly winners' names where the schedule row wraps: words of the ward name had run into
  the name ("Kaloleni Priscah Auma Misachi") or first names had been lost ("Omondi Kadede"). The full name is taken
  from the same report's section 11 results, only when exactly one candidate there contains every printed name; each
  change is listed in `quality_flags`.

- Added County Assembly (MCA) elections: every 2017 candidate in 1,447 wards (IEBC 2017 Data Report, section 5.7) in
  `results` and `result_units`, and winners for 2013 (gazette schedule in IEBC 2013 Election Data) and 2017 in `winners`.
  Four checks compare them with the seat tables the two reports print.
- Added 2013 MCA results for every candidate (9,793 in 1,441 wards) from section 11 of the IEBC 2013 Election Data,
  checked against the ward totals it prints; the gazetted 2013 winners are compared with them.
- `nominated_members`: added the 32 members nominated to Parliament in 2017 (Gazette Notice 8379); added `status` and
  `category_group` columns; kept 3 county seats the 2022 notices left unfilled (Lamu, Kitui) as "not allocated".
- Fixed `nominated_members` 2022: two Lamu rows where the notice prints an ID number in the gender column (the number is no
  longer carried into the name; sex recorded as Female with a note); the parties of the two Senate members for persons with
  disabilities; a Turkana row renumbered by Gazette Notice 11259; stray characters in two categories. Rows a notice numbers
  twice are now noted.
- Added `nominated_members`: the 758 members nominated from party lists after the 2022 election (Gazette Notices
  10537, 10710, 10712 and 11259). The truncated ID numbers the notices print are not included.
- Added 2022 MCA winners for all 1,450 wards from Gazette Notices 9956, 10535 and 15569, with two checks.
- 2017 MCA winners now come from Gazette Notice 8240 (with its corrigenda and Notice 11488) and are checked against the
  report's ward results; this gives a winner for 10 wards the results could not decide.
- 2013 MCA winners: ward names that had run into 93 winners' names removed; 10 names that had not been read recovered;
  3 wards the schedule prints as postponed no longer carry a winner.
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
