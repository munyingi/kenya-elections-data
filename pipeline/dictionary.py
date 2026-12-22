"""What every gold table and column means. build.py writes this into docs/DATA_DICTIONARY.md and the manifest."""

TABLES = {
    "elections": ("One row per election held in the data.", {
        "election_id": "Key used in every other table: date and type, for example 2017-08-08-general.",
        "election_date": "Polling day.",
        "election_type": "general or fresh presidential.",
        "offices_held": "Offices with results in this repository, separated by semicolons.",
        "status": "final, disputed, or president nullified.",
        "note": "What a reader must know before using the figures.",
    }),
    "counties": ("The 47 counties, from the 2022 certified register (Gazette Notice 7290).", {
        "county_code": "IEBC county code, 1 to 47.",
        "county_name": "Usual spelling (Nairobi, Tharaka-Nithi, Elgeyo-Marakwet, Taita-Taveta).",
        "county_name_as_printed": "Spelling in Gazette Notice 7290.",
    }),
    "constituencies": ("The 290 constituencies of the 2012 boundaries, used in 2013, 2017 and 2022.", {
        "constituency_code": "IEBC constituency code, 1 to 290.",
        "constituency_name": "Name as printed in Gazette Notice 7290.",
        "county_code": "County the constituency is in.",
    }),
    "wards": ("The 1,450 county assembly wards of 2022.", {
        "ward_code": "IEBC ward code, 1 to 1450.",
        "ward_name": "Name as printed in Gazette Notice 7290.",
        "constituency_code": "Constituency the ward is in.",
        "county_code": "County the ward is in.",
    }),
    "constituencies_1997_2007": ("The 210 constituencies used from 1997 to 2007, each placed in one of today's 47 counties. Their codes and boundaries do not match today's constituencies.", {
        "constituency_code": "ECK code, 1 to 210.",
        "name_1997": "Name as printed in the ECK 1997 report.",
        "province": "Province, from the ECK's own grouping of codes.",
        "name_2007": "Name as printed on the ECK 2007 results sheets.",
        "county_code": "Today's county the constituency lies in (the counties are the 1992 districts).",
        "county_match": "same name as a 2012 constituency, or set by hand; either way the county lies in the same former province.",
    }),
    "register_2022": ("Registered voters for the 2022 election at every level printed in Gazette Notice 7290.", {
        "unit_level": "county, constituency, ward, prison_polling_station or diaspora_polling_station.",
        "unit_code": "Code of the unit (polling station codes are 15 digits).",
        "unit_name": "Name as printed; for diaspora stations, the country.",
        "county_code": "County, where the unit is in one.",
        "constituency_code": "Constituency, for wards.",
        "registered": "Registered voters.",
        "source_id": "Document in sources/sources.json.",
        "source_page": "PDF page.",
    }),
    "register_2026": ("Registered voters at 8 December 2026 by county and constituency, by age band and sex. IEBC status figures "
                      "(press release PR050/151226), not a certified register.", {
        "as_at": "Date of the figures.",
        "unit_level": "county or constituency.",
        "unit_code": "County or constituency code.",
        "unit_name": "Usual name (see counties and constituencies).",
        "county_code": "County.",
        "age18_35_male": "Registered men aged 18 to 35.", "age18_35_female": "Registered women aged 18 to 35.",
        "age18_35_others": "Aged 18 to 35, sex recorded as others.", "age18_35_total": "All registered voters aged 18 to 35.",
        "age36plus_male": "Registered men aged 36 and over.", "age36plus_female": "Registered women aged 36 and over.",
        "age36plus_others": "Aged 36 and over, sex recorded as others.", "age36plus_total": "All registered voters aged 36 and over.",
        "total": "All registered voters.",
        "source_id": "Document in sources/sources.json.", "source_page": "PDF page.",
    }),
    "registration_drive_2026": ("New voters, transfers and changes of particulars by county in the Enhanced Continuous Voter "
                                "Registration Phase 1, 30 March to 28 April 2026 (press release PR028/300426).", {
        "period_start": "First day of the drive.", "period_end": "Last day of the drive.",
        "county_code": "County.", "county_name": "Usual name.",
        "enrolments": "New voters registered.", "transfers": "Voters who moved their registration into the county.",
        "changes_of_particulars": "Registered voters whose details were changed.",
        "source_id": "Document in sources/sources.json.", "source_page": "PDF page.",
    }),
    "nominated_members": ("Members nominated from party lists. 2017: 12 to the National Assembly and 20 to the Senate (Gazette Notice "
                          "8379; the 2017 county assembly lists are not included). 2022: 12 to the National Assembly, 20 to the Senate and "
                          "726 to the county assemblies (Gazette Notices 10537 and 10712, with 10710 and 11259 applied), plus 3 county "
                          "seats the notices left unfilled. The notices also print a national ID number; it is not included.", {
        "election_id": "See elections.",
        "house": "national_assembly, senate or county_assembly.",
        "list": "The list in the notice: National Assembly; Senate: women, youth or persons with disabilities; for county "
                "assemblies, marginalised or gender_top_up.",
        "county_code": "County, for county assemblies.",
        "position": "Number in the notice's list. Where a notice prints a number twice, both rows keep it and the note says so.",
        "status": "nominated, or not allocated: a seat the notice left unfilled and no later notice filled (name is empty; "
                  "the note gives the printed reason).",
        "name": "Name as printed.", "sex": "Male or Female, as printed, with corrections from Notice 11259; two Lamu rows "
                                            "print an ID number in its place (see note).",
        "category": "Special interest as printed (for example Youth, PWD, Worker), where the list has one.",
        "category_group": "The printed category in one of seven groups: Youth, Persons with disabilities, Ethnic minority, "
                          "Marginalised, Workers, Women, Special interest.",
        "party_as_printed": "Party as printed.", "party": "Party, one spelling per party.",
        "seats_allocated_to_party": "Seats on this list allocated to the party, as printed.",
        "note": "Seats filled or members replaced by a later notice, and corrections.",
        "source_id": "Document in sources/sources.json.", "source_page": "PDF page.",
    }),
    "results": ("Votes for every candidate in every unit: one row per candidate per unit per office per election.", {
        "election_id": "See elections.",
        "office": "president, governor, senator, woman_rep, mp or mca.",
        "unit_level": "county, constituency, ward, province, constituency_1997_2007 or diaspora.",
        "unit_code": "County, constituency or ward code at that level; province code 1 to 8; 0 for the diaspora.",
        "unit_name": "Name of the unit.",
        "county_code": "County, where the unit is in one (2013 onwards).",
        "candidate": "Cleaned name. Presidential candidates use the full name from the candidate list.",
        "candidate_as_printed": "Name exactly as extracted, where cleaning changed or could change it.",
        "party": "Cleaned party label: the abbreviation where the source gives one, else the full name. Empty when it could not be resolved.",
        "party_as_printed": "Party exactly as extracted.",
        "party_rule": "Which cleaning rule set the party (see party_aliases).",
        "votes": "Votes as printed. Empty only where the figure could not be read (2017 MCAs, flagged).",
        "source_id": "Document in sources/sources.json.",
        "source_page": "Page or section in that document.",
        "quality_flags": "Every cleaning rule applied to this row.",
    }),
    "result_units": ("One row per unit per office per election: totals and whether the source adds up.", {
        "election_id": "See elections.", "office": "See results.", "unit_level": "See results.", "unit_code": "See results.",
        "unit_name": "See results.", "county_code": "See results.",
        "registered": "Registered voters as printed with the results (empty where the source prints none).",
        "votes_cast": "Votes cast as printed, or valid plus rejected where the source prints those two.",
        "rejected": "Rejected ballots as printed.",
        "valid_printed": "Valid votes as printed.",
        "valid_sum_of_candidates": "Sum of the candidates' votes in results.",
        "status": "adds up; does not add up as read; form does not add up; sheet does not add up; votes only; votes not read for some candidates; no poll held; "
                  "blank on the form; blank sheet; no page in the ECK file.",
        "source_id": "Document in sources/sources.json.", "source_page": "Page or section.",
        "note": "Anything specific to this unit.",
    }),
    "winners": ("Who was elected: governors, senators, woman reps, MPs and MCAs (ward representatives) in 2013, 2017 and 2022.", {
        "election_id": "See elections.", "office": "governor, senator, woman_rep, mp or mca.",
        "unit_level": "county, constituency or ward.", "unit_code": "Code.", "unit_name": "Name.", "county_code": "County.",
        "winner": "Name. 2022: as printed in the gazette, surname first; for governors the governor's and deputy's names together. "
                  "2013 MPs: full name from Gazette Notice 3159. MCAs: as printed in the gazette (2017 and 2022 surname first).",
        "party": "Cleaned party label.", "party_as_printed": "Party as printed.",
        "votes": "Winner's votes (empty for 2013 MCAs: the schedule prints none).", "declared": "When declared (2022; 2017 MCAs).", "elected_unopposed": "True where there was one candidate.",
        "method": "How the winner is known: a gazette notice or schedule, or most votes in the results table.",
        "source_id": "Document in sources/sources.json.", "line_as_printed": "2022 only: the gazette line, unchanged.",
        "quality_flags": "Cleaning rules applied.",
        "winner_in_results_table": "2013 MPs and 2013 and 2017 MCAs: the winner by the results table, where it can be derived.",
    }),
    "national_president": ("National presidential results, 1992 to 2022, each with the basis of the figure.", {
        "election_id": "See elections.", "candidate": "Name.", "party": "Party label.", "votes": "Votes.",
        "share_pct": "Share of valid votes, percent, two decimals.", "valid": "Valid votes.", "rejected": "Rejected ballots.",
        "votes_cast": "Votes cast.", "registered": "Registered voters.",
        "basis": "printed national total; sum of constituency rows; declared, as quoted by IREC; sum of the ECK constituency sheets; "
                 "winner as declared in the Kenya Gazette.",
        "source_id": "Document in sources/sources.json.", "source_page": "Page or section.", "note": "Context.",
    }),
    "seats_by_party": ("Seats won by each party.", {
        "election_id": "See elections.", "office": "Office.", "scope": "national, or a province for 1997.",
        "party": "Party label.", "method": "printed table, or counted from winners.", "seats": "Seats.",
        "source_id": "Document(s).", "source_page": "Page or table, for printed tables.",
    }),
    "party_aliases": ("The party-label cleaning rules: every printed label that was changed, and what it became.", {
        "party_as_printed": "Label as printed.", "party": "Label used (empty: left unresolved).", "rule": "Why.",
    }),
    "quality_flags": ("Every known defect in the sources and every cleaning step, one row each.", {
        "table": "Gold table the issue concerns.", "election_id": "Election.", "record": "Which record.",
        "issue": "What is wrong or was changed.", "handling": "What this repository does about it.", "source_id": "Document.",
    }),
}


def markdown(manifest: dict) -> str:
    out = ["# Data dictionary", "", "Every table is in `data/gold/` as CSV (UTF-8, comma separated, header row) and Parquet.",
           "Row counts and SHA-256 checksums are in `data/gold/manifest.json`.", ""]
    for name, (desc, cols) in TABLES.items():
        rows = manifest["tables"].get(name, {}).get("rows")
        out += [f"## {name}", "", f"{desc} {rows:,} rows." if rows is not None else desc, "", "| Column | Meaning |", "|---|---|"]
        for c in manifest["tables"].get(name, {}).get("columns", cols):
            out.append(f"| `{c}` | {cols.get(c, '')} |")
        out.append("")
    return "\n".join(out)
