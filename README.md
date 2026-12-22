# Kenya elections data

Kenyan election results, 1992 to 2022, and registers of voters (2022 certified; 2026 IEBC status figures), extracted from the
official documents, cleaned, and checked against the totals those documents print. Every figure traces back to a page of an IEBC, ECK, Kenya Gazette or IREC document,
with its SHA-256 recorded.

This repository holds data and the pipeline that builds it, nothing else.

## What is in it

| Election | Office | Level | Source |
|---|---|---|---|
| 2022 | President | County, diaspora, national | IEBC Form 34C, 15 August 2022; candidates from Gazette Notice 7995 |
| 2022 | Governor, senator, woman rep, MP | Winners with party and votes | Gazette Notices 9949, 9950, 9951, 9955, 10535 |
| 2022 | Register of voters | Ward, constituency, county, prison and diaspora polling stations | Gazette Notice 7290, 21 June 2022 |
| 2017 | Nominated (party-list) members | National Assembly, Senate | Gazette Notice 8379 |
| 2022 | Nominated (party-list) members | National Assembly, Senate, 47 county assemblies | Gazette Notices 10537, 10710, 10712, 11259 |
| 2026 | Registered voters at 8 December (status figures) | County, constituency, by age band and sex | IEBC press release PR050/151226 |
| 2026 | Registration drive, 30 March to 28 April | County: new voters, transfers, changes | IEBC press release PR028/300426 |
| 2017 (26 Oct) | President | County, diaspora, national | IEBC Data Report of 2017 Elections |
| 2017 (8 Aug, nullified) | President | Constituency, national | IEBC Form 34C, 11 August 2017 |
| 2017 | Governor, senator, woman rep, MP | County, constituency, all candidates | IEBC Data Report of 2017 Elections |
| 2022 | MCA (ward representative) | Winners with party and votes, all 1,450 wards | Gazette Notices 9956, 10535 and 15569 |
| 2017 | MCA (ward representative) | Ward, all candidates; winners | IEBC Data Report of 2017 Elections, section 5.7; Gazette Notice 8240 and corrigenda, Notice 11488 |
| 2013 | President | Constituency, national | IEBC 2013 Election Data |
| 2013 | Governor, senator, woman rep, MP | County, constituency, all candidates | IEBC 2013 Election Data, Gazette Notice 3159 |
| 2013 | MCA (ward representative) | Ward, all candidates; winners with party | IEBC 2013 Election Data, section 11 and the gazette schedule |
| 2007 | President | 205 of 210 constituencies, national | ECK results sheets; IREC (Kriegler) report |
| 2002 | President, MPs by party | Province, national | ECK 2002 General Elections Report |
| 1997 | President, MPs by province | 210 constituencies, national | ECK 1997 General Election Report |
| 1992 | President | Winner only | Kenya Gazette, 4 January 1993 |

All tables are in [`data/gold/`](data/gold) as CSV and Parquet. [`docs/DATA_DICTIONARY.md`](docs/DATA_DICTIONARY.md) explains
every column, and [`data/gold/manifest.json`](data/gold/manifest.json) gives row counts and checksums.

| Table | Rows | What |
|---|---:|---|
| `results` | 37,433 | Votes for every candidate in every unit |
| `result_units` | 4,854 | Unit totals, and whether the source adds up |
| `winners` | 5,626 | Who was elected: governors, senators, woman reps, MPs and MCAs, 2013 to 2022 |
| `national_president` | 61 | National presidential results, 1992 to 2022, each with the basis of the figure |
| `register_2022` | 1,920 | Registered voters, 2022 |
| `register_2026` | 337 | Registered voters at 8 December 2026, by county and constituency, age band and sex |
| `nominated_members` | 793 | Members nominated from party lists: Parliament 2017; Parliament and county assemblies 2022, with 3 seats left unfilled (no ID numbers) |
| `registration_drive_2026` | 47 | New voters, transfers and changes by county, 30 March to 28 April 2026 |
| `seats_by_party` | 320 | Seats won by party |
| `counties`, `constituencies`, `wards`, `constituencies_1997_2007`, `elections` | | Reference tables |
| `party_aliases` | 48 | Every party-label cleaning rule |
| `quality_flags` | 1,340 | Every known defect in the sources and every cleaning step |

## How it is built

```
sources/sources.json       the official documents: where to get them, size, pages, SHA-256
        |
raw/                       the PDFs (not committed; scripts/fetch_sources.py downloads and verifies them)
        |  pipeline/extract/*.py     one extractor per document: text layers with pdfplumber and pdftotext,
        |                            OCR with tesseract for the scanned 1997 report
data/bronze/               figures exactly as printed, one file per extract
transcribed/               tables read by eye from scans too poor for OCR, each row checked by arithmetic
reference/                 printed totals, candidate lists and elections, each with its source page
        |  pipeline/build.py         clean, conform codes and names, reshape to long tables
data/gold/                 the published tables (CSV and Parquet) and manifest
        |  pipeline/validate.py      reconcile against printed totals and identities
data/CHECKS.md             the result of every check
```

```bash
pip install -r requirements.txt
make gold     # rebuild data/gold from data/bronze; no PDFs needed
make check    # run the reconciliation checks and tests
make sources  # download and verify the PDFs (only needed to re-extract)
make extract  # rebuild data/bronze from the PDFs (needs pdftotext and tesseract)
```

GitHub Actions rebuilds `data/gold` from `data/bronze` on every push and fails if a single byte differs from what is
committed, then runs every check.

## How it is checked

[`data/CHECKS.md`](data/CHECKS.md) lists every check and its result. Among them:

- 2022 register: 1,450 wards add up to every constituency, 290 constituencies to every county, each schedule to the total
  printed under it, and register plus prisons plus diaspora to the 22,120,458 on Form 34C.
- 2022 president: counties and diaspora add up to Form 34C's national line in every column.
- 2013 president: 290 constituencies plus the printed diaspora total equal the printed grand total for every candidate.
- 2013 MPs: the party of every winner in the results table agrees with Gazette Notice 3159, all 290 seats.
- 2017 (26 Oct): counties add up to IEBC Table 3 for every candidate.
- 1997: in all 210 constituencies the candidates equal votes cast minus rejected, and the summed rows reproduce the
  winner's total quoted by the IREC report (Moi 2,500,320, 40.45%).
- 2007: the declared figures match the IREC report's table (Kibaki 4,584,721, 46.42%).
- MCAs: the 2017 gazetted winners against the report's ward results (the same winner's votes in 1,427 of 1,448 wards)
  and against its Table 8; 2013 winners against section 12.6; every 2022 ward has one gazetted winner. Every difference
  is listed in the check.
- 2026 register: every row adds up across age and sex, the 290 constituencies add up to every county, and the 2022
  register plus the new voters equals IEBC's total (25,442,749).

Where a source does not add up, the figure is kept as printed and the defect is asserted exactly, so any change is caught.
Examples: Form 34C 2022 prints 10 more valid votes than its candidates in Kilifi and 100 more in West Pokot; the 8 August
2017 Form 34C has a blank row for Nyando; 40 of the ECK's 2007 constituency sheets do not add up as printed.

## Cleaning

Every cleaned value is published beside the value as printed, and every row a rule touched is flagged in
`quality_flags`.

- Table headers that the extraction glued onto a name or party (`FOR GOVERNOR. MARCH 4TH CANDIDATES NAMES ABDALLA HEMED MWARUWA`).
- Digits read for letters (`MUHS1N` to `Muhsin`).
- 48 party-label rules: spelling mistakes, variants of the same label, labels cut short where a cell wrapped. Labels that
  could belong to more than one party are left unresolved rather than guessed.
- 2022 winners' names rebuilt from gazette lines whose cells wrap.
- County names conformed to one spelling, with the printed spelling kept.

## What to keep in mind

- The 2007 presidential election is disputed. The IREC (Kriegler) report found that true results could not be
  established. The ECK's sheets are published as printed; North Imenti, Kangema, Sigor and Kanduyi have no page and the
  Kamukunji page is blank.
- The 8 August 2017 presidential result was nullified by the Supreme Court. The 26 October re-run was boycotted by the
  main opposition candidate and no poll took place in four counties.
- Constituencies from 1997 to 2007 (210) do not match today's (290), so they cannot be joined one to one. Each old
  constituency lies inside one of today's 47 counties, given in `constituencies_1997_2007.county_code`.
- The 2026 figures are IEBC status updates, not a certified register. The county rows add up to 16,774 fewer voters
  than IEBC's printed total; the release does not place them in a county.
- 2013 and 2017 results for governor, senator, woman rep and MP print candidate votes only, so turnout for those races is
  unknown and is not filled in from the presidential register.
- No official 1992 vote figures have been found; only the winner is included.

What is not covered yet is listed in [docs/KNOWN_GAPS.md](docs/KNOWN_GAPS.md).

## Planned

A public API and RSS feed so anyone can look up or validate a figure against this data.

## Licence and citation

Code: MIT ([LICENSE](LICENSE)). Data in `data/`, `transcribed/` and `reference/`: CC BY 4.0
([LICENSE-DATA.md](LICENSE-DATA.md)). The underlying figures are public records of the IEBC, the former ECK, the Kenya
Gazette and the IREC.

Cite as: Munyingi, S. (2026). *Kenya elections data* [Data set]. https://github.com/munyingi/kenya-elections-data
([CITATION.cff](CITATION.cff)).
