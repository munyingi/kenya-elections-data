"""Build the gold tables from the bronze layer.

    python pipeline/build.py

Reads only data/bronze/, transcribed/ and reference/ (no PDFs needed), cleans and conforms them, and
writes every gold table as CSV and Parquet with a manifest. Running it twice gives byte-identical CSVs,
which is what CI checks.
"""

from __future__ import annotations

import csv
import hashlib
import json
import re
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import clean  # noqa: E402
import dictionary  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
BRONZE = ROOT / "data" / "bronze"
GOLD = ROOT / "data" / "gold"
TRANSCRIBED = ROOT / "transcribed"
REF = ROOT / "reference"

PROVINCE_RANGES = [("Nairobi", 1, 8), ("Coast", 9, 29), ("North Eastern", 30, 40), ("Eastern", 41, 76),
                   ("Central", 77, 105), ("Rift Valley", 106, 154), ("Western", 155, 178), ("Nyanza", 179, 210)]
OFFICE_FEED = {"governor": "governor", "senator": "senator", "woman_rep": "woman-representative", "mp": "member-of-parliament"}
PROVINCE_CODE = {"Nairobi": 1, "Central": 2, "Coast": 3, "Eastern": 4, "North Eastern": 5, "Nyanza": 6, "Rift Valley": 7, "Western": 8}
NO_PAGE_2007 = {51: "North Imenti", 91: "Kangema", 111: "Sigor", 172: "Kanduyi"}


def province_of(code: int) -> str:
    return next(p for p, a, b in PROVINCE_RANGES if a <= code <= b)


def rcsv(path: Path) -> list[dict]:
    with open(path, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def num(x) -> int | None:
    if x is None or (isinstance(x, float) and pd.isna(x)):
        return None
    x = str(x).strip().replace(",", "")
    return int(x) if x not in ("", "None", "nan") else None


class Flags:
    """Collects one row per data-quality issue found or handled while building."""

    def __init__(self):
        self.rows: list[dict] = []

    def add(self, table, election_id, unit, issue, handling, source_id):
        self.rows.append({"table": table, "election_id": election_id, "record": unit, "issue": issue,
                          "handling": handling, "source_id": source_id})


# ------------------------------------------------------------------------------------------------
# Dimensions and the 2022 register
# ------------------------------------------------------------------------------------------------

def build_units():
    reg = {k: rcsv(BRONZE / f"iebc_2022_register_{k}.csv") for k in ("county", "constituency", "ward", "prison", "diaspora")}
    counties = pd.DataFrame([{"county_code": int(r["county_code"]), "county_name": clean.SHORT_COUNTY.get(r["county_name"], r["county_name"]),
                              "county_name_as_printed": r["county_name"]} for r in reg["county"]])
    constituencies = pd.DataFrame([{"constituency_code": int(r["constituency_code"]), "constituency_name": r["constituency_name"],
                                    "county_code": int(r["county_code"])} for r in reg["constituency"]])
    wards = pd.DataFrame([{"ward_code": int(r["ward_code"]), "ward_name": r["ward_name"], "constituency_code": int(r["constituency_code"]),
                           "county_code": int(r["county_code"])} for r in reg["ward"]])
    register = []
    for lvl, key, name in (("county", "county_code", "county_name"), ("constituency", "constituency_code", "constituency_name"),
                           ("ward", "ward_code", "ward_name")):
        for r in reg[lvl]:
            register.append({"unit_level": lvl, "unit_code": r[key], "unit_name": r[name], "county_code": r["county_code"],
                             "constituency_code": r.get("constituency_code", ""), "registered": int(r["registered"]),
                             "source_id": r["source_id"], "source_page": int(r["page"])})
    for r in reg["prison"]:
        register.append({"unit_level": "prison_polling_station", "unit_code": r["polling_station_code"],
                         "unit_name": r["polling_station_name"], "county_code": "", "constituency_code": "",
                         "registered": int(r["registered"]), "source_id": r["source_id"], "source_page": int(r["page"])})
    for r in reg["diaspora"]:
        register.append({"unit_level": "diaspora_polling_station", "unit_code": r["polling_station_code"],
                         "unit_name": r["country"], "county_code": "", "constituency_code": "",
                         "registered": int(r["registered"]), "source_id": r["source_id"], "source_page": int(r["page"])})
    return counties, constituencies, wards, pd.DataFrame(register)


# ------------------------------------------------------------------------------------------------
# Results: one row per candidate per unit (results), one row per unit (result_units)
# ------------------------------------------------------------------------------------------------

def presidential_candidates() -> dict[tuple[str, str], dict]:
    return {(r["election_id"], r["column_key"]): r for r in rcsv(REF / "presidential_candidates.csv")}


def cand_row(eid, office, level, code, name, county_code, key_or_person, party_printed, votes, source_id, page, flags=(),
             person_printed=None, party=None, party_rule="as printed"):
    return {"election_id": eid, "office": office, "unit_level": level, "unit_code": code, "unit_name": name,
            "county_code": county_code, "candidate": key_or_person, "candidate_as_printed": person_printed,
            "party": party, "party_as_printed": party_printed, "party_rule": party_rule, "votes": votes,
            "source_id": source_id, "source_page": page, "quality_flags": "; ".join(flags)}


def unit_row(eid, office, level, code, name, county_code, registered, cast, rejected, valid_printed, valid_sum, status, source_id, page,
             note=""):
    return {"election_id": eid, "office": office, "unit_level": level, "unit_code": code, "unit_name": name, "county_code": county_code,
            "registered": registered, "votes_cast": cast, "rejected": rejected, "valid_printed": valid_printed,
            "valid_sum_of_candidates": valid_sum, "status": status, "source_id": source_id, "source_page": page, "note": note}


def results_2022(cands, units, pc, counties, F):
    eid, src = "2022-08-09-general", "iebc-2022-form34c"
    keys = ["odinga_raila", "ruto_william_samoei", "waihiga_david_mwaure", "wajackoyah_george_luchiri"]
    cname = dict(zip(counties.county_code, counties.county_name))
    for r in rcsv(BRONZE / "iebc_2022_form34c_president_county.csv"):
        if r["line"] == "national":
            continue
        level = "county" if r["line"] == "county" else "diaspora"
        code = int(r["county_code"]) if r["county_code"] else 0
        name = cname.get(code, "Diaspora")
        vs = [int(r[k]) for k in keys]
        for k, v in zip(keys, vs):
            c = pc[(eid, k)]
            cands.append(cand_row(eid, "president", level, code, name, code or None, c["candidate"], None, v, src, int(r["page"]),
                                  party=c["party"], party_rule="from the nomination gazette"))
        valid, rej = int(r["valid"]), int(r["rejected"])
        status = "adds up" if sum(vs) == valid else "form does not add up"
        if status != "adds up":
            F.add("results_units", eid, f"president, {name}", f"Form 34C prints {valid:,} valid votes; the candidates add up to {sum(vs):,}.",
                  "Kept as printed. Shares should use the candidates' sum.", src)
        units.append(unit_row(eid, "president", level, code, name, code or None, int(r["registered"]), valid + rej, rej, valid, sum(vs),
                              status, src, int(r["page"]),
                              note="Registered voters on Form 34C include prison voters held in the county." if level == "county" else ""))


def winners_2022(winners, counties, constituencies, F):
    eid = "2022-08-09-general"
    cty = dict(zip(counties.county_code, counties.county_name_as_printed))
    cshort = dict(zip(counties.county_code, counties.county_name))
    con = {r.constituency_code: (r.county_code, r.constituency_name) for r in constituencies.itertuples()}
    gaz = {"governor": "9949", "mp": "9950", "woman_rep": "9951", "senator": "9955"}
    for office in ("governor", "senator", "woman_rep", "mp"):
        for r in rcsv(BRONZE / f"gazette_2022_{office}.csv"):
            code = int(r["code"])
            party, rule = clean.clean_party(r["party"], 2022)
            units = [cty[code]] if office != "mp" else [cty[con[code][0]], con[code][1]]
            name, how = clean.names_from_gazette_line(r["printed"], party, num(r["votes"]) or 0, units)
            later = r["status"] == "elected_29_aug"
            src = "iebc-2022-postponed-results-gazette" if later else (
                "iebc-2022-senators-gazette" if office == "senator" else "iebc-2022-postponed-and-elected-gazette")
            notice = "10535" if later else gaz[office]
            flags = []
            if rule != "as printed":
                flags.append(f"party: {rule}")
            if office == "governor":
                flags.append("names: governor and deputy governor printed together, surname first")
            if name is None:
                F.add("winners", eid, f"{office} {code}", "Name could not be separated from the printed line.", "Name left empty; line kept.", src)
            winners.append({"election_id": eid, "office": office, "unit_level": "constituency" if office == "mp" else "county",
                            "unit_code": code, "unit_name": con[code][1] if office == "mp" else cshort[code],
                            "county_code": con[code][0] if office == "mp" else code, "winner": name, "party": party,
                            "party_as_printed": r["party"], "votes": num(r["votes"]),
                            "declared": "29 August 2022 (postponed poll)" if later else "declared 9 to 22 August 2022",
                            "elected_unopposed": r["status"] == "uncontested", "method": f"Gazette Notice {notice}",
                            "source_id": src, "line_as_printed": r["printed"], "quality_flags": "; ".join(flags)})


def results_2017_aug(cands, units, pc, constituencies, F):
    eid, src = "2017-08-08-general", "iebc-2017-form34c-august"
    keys = ["aukot", "dida", "jirongo", "kaluyu", "kenyatta", "mwaura", "nyagah", "odinga"]
    cname = dict(zip(constituencies.constituency_code, constituencies.constituency_name))
    for r in rcsv(BRONZE / "iebc_2017_form34c_president_constituency.csv"):
        code = int(r["const_code"])
        level = "diaspora" if code == 291 else "constituency"
        name = cname.get(code, "Diaspora")
        cc = int(r["county_code"]) if level == "constituency" else None
        vs = [num(r[k]) for k in keys]
        if all(v is None for v in vs):
            F.add("results_units", eid, f"president, {name}", "The constituency row on Form 34C is blank.",
                  "No candidate rows. The national total line includes 48 valid votes not in any printed row.", src)
            units.append(unit_row(eid, "president", level, code, name, cc, num(r["reg"]), None, None, None, None, "blank on the form", src, None))
            continue
        for k, v in zip(keys, vs):
            c = pc[(eid, k)]
            cands.append(cand_row(eid, "president", level, code, name, cc, c["candidate"], None, v, src, None, party=c["party"],
                                  party_rule="from IEBC Data Report Table 2"))
        valid, rej = num(r["valid"]), num(r["rejected"])
        if rej is None:
            F.add("results_units", eid, f"president, {name}", "Rejected ballots are blank on the form.", "Left empty.", src)
        units.append(unit_row(eid, "president", level, code, name, cc, num(r["reg"]), valid + rej if rej is not None else None, rej, valid,
                              sum(vs), "adds up" if sum(vs) == valid else "form does not add up", src, None))


def results_feed(cands, units, winners, feed, eid, office, level, counties, constituencies, pc, F, year):
    d = json.load(open(BRONZE / feed, encoding="utf-8"))
    sd = d["source_document"]
    src, page = sd["id"], sd.get("page_reference")
    cname = dict(zip(counties.county_code, counties.county_name))
    kname = dict(zip(constituencies.constituency_code, constituencies.constituency_name))
    kcounty = dict(zip(constituencies.constituency_code, constituencies.county_code))
    for c in d["contests"]:
        code = c["unit_code"]
        lvl = c.get("unit_level") if c.get("unit_level") == "diaspora" else level
        name = "Diaspora" if lvl == "diaspora" else (cname[code] if level == "county" else kname[code])
        cc = None if lvl == "diaspora" else (code if level == "county" else kcounty[code])
        rows = []
        for x in c["candidates"]:
            flags = []
            if office == "president":
                key = next(k for (e, k), v in pc.items() if e == eid and (v["candidate"] == x["person"] or k == x["person"]
                                                                         or v["candidate"].split()[-1].upper() in x["person"].upper()))
                person, printed, party, rule = pc[(eid, key)]["candidate"], None, pc[(eid, key)]["party"] or None, "from the candidate list"
            else:
                person, fl = clean.clean_person(x["person"])
                flags += fl
                party, rule = clean.clean_party(x["party"], year)
                printed = x["person"]
                if rule == clean.UNRESOLVED:
                    flags.append("party: only the end of a wrapped label was captured, not resolved")
                elif rule not in ("as printed", "not printed"):
                    flags.append(f"party: {rule}")
            rows.append(cand_row(eid, office, lvl, code, name, cc, person, x.get("party_full") or x["party"], x["votes"], src, page,
                                 flags, person_printed=printed, party=party, party_rule=rule))
        cands.extend(rows)
        s = sum(r["votes"] for r in rows)
        if office == "president":
            reg, rej = c.get("registered"), c.get("rejected")
            no_poll = c.get("no_poll")
            units.append(unit_row(eid, office, lvl, code, name, cc, reg, None if no_poll else (s + (rej or 0)), None if no_poll else rej,
                                  None, s, "no poll held" if no_poll else "adds up", src, page))
            if no_poll:
                F.add("results_units", eid, f"president, {name}", "No poll took place; the source prints the register and no votes.",
                      "Kept with zero votes and status 'no poll held'; never read as a result.", src)
        else:
            units.append(unit_row(eid, office, lvl, code, name, cc, None, None, None, None, s, "votes only", src, page,
                                  note="The source prints candidate votes only: no registered voters or rejected ballots for this office."))
            top = max(rows, key=lambda r: r["votes"])
            tied = [r for r in rows if r["votes"] == top["votes"]]
            winners.append({"election_id": eid, "office": office, "unit_level": level, "unit_code": code, "unit_name": name,
                            "county_code": cc, "winner": top["candidate"], "party": top["party"], "party_as_printed": top["party_as_printed"],
                            "votes": top["votes"], "declared": "", "elected_unopposed": len(rows) == 1,
                            "method": "most votes in the results table" + (" (tie)" if len(tied) > 1 else ""),
                            "source_id": src, "line_as_printed": "", "quality_flags": top["quality_flags"]})


def mp_names_2013(winners, F):
    """Replace 2013 MP winners' names with the full names in Gazette Notice 3159, after checking the party agrees."""
    gz = {int(r["constituency_code"]): r for r in rcsv(BRONZE / "iebc_2013_elected_mps.csv")}
    for w in winners:
        if w["election_id"] != "2013-03-04-general" or w["office"] != "mp":
            continue
        g = gz[w["unit_code"]]
        gparty = clean.GAZETTE_2013_ABBR.get(re.sub(r"\s+", " ", g["party_as_printed"]).upper())
        if gparty != w["party"]:
            F.add("winners", w["election_id"], f"mp, {w['unit_name']}",
                  f"Results table gives {w['party']}, Gazette Notice 3159 gives {g['party_as_printed']}.", "Gazette party used.",
                  "iebc-2013-election-data")
            w["party"] = gparty
        w["winner_in_results_table"] = w["winner"]
        w["winner"] = g["member_as_printed"]
        w["method"] = "most votes in the results table; name and party from Gazette Notice 3159"


def results_2007(cands, units, pc, F):
    eid, src = "2007-12-27-general", "eck-2007-presidential-results"
    keys = ["KIBAKI", "KUKUBO", "MATIBA", "MUSYOKA", "MWANGI", "NGACHA", "NGETHE", "ODINGA", "RAJPUT"]
    rows = {int(r["code"]): r for r in rcsv(TRANSCRIBED / "eck2007_president_by_constituency.csv")}
    for code in range(1, 211):
        r = rows.get(code)
        if r is None:
            F.add("results_units", eid, f"president, {NO_PAGE_2007[code]}", "No page for this constituency in the ECK file.", "No figures.", src)
            units.append(unit_row(eid, "president", "constituency_1997_2007", code, NO_PAGE_2007[code], None, None, None, None, None, None,
                                  "no page in the ECK file", src, None))
            continue
        if not r["KIBAKI"]:
            F.add("results_units", eid, f"president, {r['name']}", "The ECK page is blank.", "No figures.", src)
            units.append(unit_row(eid, "president", "constituency_1997_2007", code, r["name"], None, num(r["registered"]), None, None, None,
                                  None, "blank sheet", src, int(r["page"])))
            continue
        vs = [int(r[k]) for k in keys]
        for k, v in zip(keys, vs):
            c = pc[(eid, k)]
            cands.append(cand_row(eid, "president", "constituency_1997_2007", code, r["name"], None, c["candidate"], None, v, src,
                                  int(r["page"]), party=c["party"], party_rule="printed on the sheet"))
        valid, cast, rej = int(r["valid"]), num(r["cast"]), num(r["rejected"])
        issues = []
        if sum(vs) != valid:
            issues.append(f"candidates add up to {sum(vs):,}, printed valid votes {valid:,}")
        if rej is not None and valid + rej != cast:
            issues.append(f"valid plus rejected is {valid + rej:,}, printed votes cast {cast:,}")
        status = "sheet does not add up" if issues else "adds up"
        if issues:
            F.add("results_units", eid, f"president, {r['name']}", "; ".join(issues).capitalize() + ".", "Kept as printed.", src)
        if rej is None:
            F.add("results_units", eid, f"president, {r['name']}", "Rejected ballots not printed on the sheet.", "Left empty.", src)
        units.append(unit_row(eid, "president", "constituency_1997_2007", code, r["name"], None, num(r["registered"]), cast, rej, valid,
                              sum(vs), status, src, int(r["page"])))


def results_1997(cands, units, pc, F):
    eid, src = "1997-12-29-general", "eck-1997-report"
    keys = ["ODINGA", "NGETHE", "KAIBIRIA", "WAIYAKI", "MAATHAI", "NYOIKE", "MOI", "OLUDHE", "ANYONA", "WAMWERE", "MKANGI", "OYONDI",
            "KIBAKI", "WAMALWA", "NGILU"]
    ocr = {int(r["code"]): r for r in rcsv(BRONZE / "eck1997_president_by_constituency.csv")}
    poll: dict[int, dict] = {}
    for r in rcsv(BRONZE / "eck1997_polling_by_constituency.csv"):
        if r["name"] or int(r["code"]) not in poll:
            poll[int(r["code"])] = r
    ov = {int(r["code"]): r for r in rcsv(TRANSCRIBED / "eck1997_president_overrides.csv")}
    for code in range(1, 211):
        o = ov.get(code)
        if o:
            vs = [int(o[k]) for k in keys]
            reg, cast, rej = int(o["registered"]), int(o["cast"]), int(o["rejected"])
            how = "read by eye (OCR disagreed with the printed figures)"
        else:
            vs = [int(ocr[code][k]) for k in keys]
            reg, cast, rej = int(poll[code]["registered"]), int(poll[code]["cast"]), int(poll[code]["rejected"])
            how = "OCR"
        name = ((ocr.get(code) or {}).get("name") or poll[code]["name"]).strip(" ~+.").title()
        for k, v in zip(keys, vs):
            c = pc[(eid, k)]
            cands.append(cand_row(eid, "president", "constituency_1997_2007", code, name, None, c["candidate"], None, v, src,
                                  "Appendix 6", party=c["party"], party_rule="printed in Appendix 6"))
        units.append(unit_row(eid, "president", "constituency_1997_2007", code, name, None, reg, cast, rej, cast - rej, sum(vs),
                              "adds up" if sum(vs) == cast - rej else "does not add up", src, "Appendices 3 and 6",
                              note=f"Figures read by {how}."))


def results_2002(cands, units, pc):
    eid, src = "2002-12-27-general", "eck-2002-report"
    keys = ["kenyatta_kanu", "kibaki_narc", "nyachae_fordp", "orengo_sdp", "ngethe_ccu"]
    for r in rcsv(TRANSCRIBED / "eck2002_president_by_province.csv"):
        if r["province"].lower().startswith(("total", "national")):
            continue
        vs = [int(r[k]) for k in keys]
        for k, v in zip(keys, vs):
            c = pc[(eid, k)]
            cands.append(cand_row(eid, "president", "province", PROVINCE_CODE[r["province"]], r["province"], None, c["candidate"], None, v, src,
                                  "Appendix 5", party=c["party"], party_rule="printed in Appendix 5"))
        units.append(unit_row(eid, "president", "province", PROVINCE_CODE[r["province"]], r["province"], None, int(r["registered"]), int(r["cast"]),
                              int(r["rejected"]), int(r["valid"]), sum(vs), "adds up" if sum(vs) == int(r["valid"]) else "does not add up",
                              src, "Appendix 5"))


# ------------------------------------------------------------------------------------------------
# National presidential results and seats
# ------------------------------------------------------------------------------------------------

def national_president(cands, units, pc):
    rows = []
    pt = rcsv(REF / "printed_totals.csv")
    printed = {(r["election_id"], r["field"]): (float(r["value"]) if "." in r["value"] else int(r["value"]), r) for r in pt
               if r["scope"] == "national"}

    def add(eid, cand, party, votes, share, basis, src, page, valid=None, rejected=None, cast=None, registered=None, note=""):
        rows.append({"election_id": eid, "candidate": cand, "party": party, "votes": votes, "share_pct": share, "valid": valid,
                     "rejected": rejected, "votes_cast": cast, "registered": registered, "basis": basis, "source_id": src,
                     "source_page": page, "note": note})

    # 2022, 2017 Aug, 2017 Oct, 2013: the printed national figures
    f34 = next(r for r in rcsv(BRONZE / "iebc_2022_form34c_president_county.csv") if r["line"] == "national")
    for k in ["odinga_raila", "ruto_william_samoei", "waihiga_david_mwaure", "wajackoyah_george_luchiri"]:
        c = pc[("2022-08-09-general", k)]
        add("2022-08-09-general", c["candidate"], c["party"], int(f34[k]), round(int(f34[k]) / int(f34["valid"]) * 100, 2),
            "printed national total", "iebc-2022-form34c", "national total line", int(f34["valid"]), int(f34["rejected"]),
            int(f34["valid"]) + int(f34["rejected"]), int(f34["registered"]))
    e = "2017-08-08-general"
    v = printed[(e, "valid")][0]
    for k in ["aukot", "dida", "jirongo", "kaluyu", "kenyatta", "mwaura", "nyagah", "odinga"]:
        c = pc[(e, k)]
        add(e, c["candidate"], c["party"], printed[(e, k)][0], round(printed[(e, k)][0] / v * 100, 2), "printed national total",
            "iebc-2017-form34c-august", "national total line", v, printed[(e, "rejected")][0], v + printed[(e, "rejected")][0],
            printed[(e, "registered")][0], "Nullified by the Supreme Court on 1 September 2017.")
    e = "2017-10-26-fresh-presidential"
    tot = sum(val for (ee, f), (val, _) in printed.items() if ee == e)
    for (ee, k), c in pc.items():
        if ee == e:
            add(e, c["candidate"], c["party"], printed[(e, k)][0], round(printed[(e, k)][0] / tot * 100, 2), "printed national total",
                "iebc-2017-data-report", "Table 3 (PDF p. 6)", tot)
    e = "2013-03-04-general"
    v = printed[(e, "valid")][0]
    for (ee, k), c in pc.items():
        if ee == e:
            add(e, c["candidate"], c["party"] or None, printed[(e, k)][0], round(printed[(e, k)][0] / v * 100, 2),
                "printed national total, including the diaspora", "iebc-2013-election-data", "section 6 (printed p. 86)", v,
                printed[(e, "rejected")][0], printed[(e, "cast")][0], printed[(e, "registered")][0],
                "IEBC's declared percentages (Kenyatta 50.07%) are of all votes cast including rejected ballots; share_pct here is of valid votes.")
    # 2007: declared figures confirmed by IREC, and the sum of the ECK sheets
    e = "2007-12-27-general"
    shares = {"Mwai Kibaki": printed[(e, "winner_share_pct")][0], "Raila Amolo Odinga": printed[(e, "runner_up_share_pct")][0],
              "Stephen Kalonzo Musyoka": printed[(e, "third_share_pct")][0]}
    for name, sh in shares.items():
        c = next(v for (ee, k), v in pc.items() if ee == e and v["candidate"] == name)
        add(e, name, c["party"], printed[(e, "winner_votes")][0] if name == "Mwai Kibaki" else None, sh, "declared, as quoted by IREC",
            "irec-2008-report", "overview table (PDF p. 324)", printed[(e, "valid")][0], None, None, printed[(e, "registered")][0],
            "Disputed. IREC found true results could not be established.")
    sums = pd.DataFrame([c for c in cands if c["election_id"] == e]).groupby(["candidate", "party"], as_index=False)["votes"].sum()
    vs = int(sums.votes.sum())
    for r in sums.sort_values("votes", ascending=False).itertuples():
        add(e, r.candidate, r.party, int(r.votes), round(r.votes / vs * 100, 2), "sum of the ECK constituency sheets (205 of 210)",
            "eck-2007-presidential-results", "every constituency page", vs, None, None, None,
            "Five constituencies have no figures in the ECK file, so this falls short of the declared total.")
    # 1997: sum of the 210 constituency rows, checked against IREC's quote of the winner
    e = "1997-12-29-general"
    sums = pd.DataFrame([c for c in cands if c["election_id"] == e]).groupby(["candidate", "party"], as_index=False)["votes"].sum()
    u = pd.DataFrame([x for x in units if x["election_id"] == e])
    vs = int(sums.votes.sum())
    for r in sums.sort_values("votes", ascending=False).itertuples():
        add(e, r.candidate, r.party, int(r.votes), round(r.votes / vs * 100, 2), "sum of the 210 constituency rows", "eck-1997-report",
            "Appendices 3 and 6", vs, int(u.rejected.sum()), int(u.votes_cast.sum()), int(u.registered.sum()))
    # 2002: the printed national row of Appendix 5
    e = "2002-12-27-general"
    nat = next(r for r in rcsv(TRANSCRIBED / "eck2002_president_by_province.csv") if r["province"].lower().startswith(("total", "national")))
    for k in ["kenyatta_kanu", "kibaki_narc", "nyachae_fordp", "orengo_sdp", "ngethe_ccu"]:
        c = pc[(e, k)]
        add(e, c["candidate"], c["party"], int(nat[k]), round(int(nat[k]) / int(nat["valid"]) * 100, 2), "printed national total",
            "eck-2002-report", "Appendix 5", int(nat["valid"]), int(nat["rejected"]), int(nat["cast"]), int(nat["registered"]))
    # 1992: winner only
    c = pc[("1992-12-29-general", "MOI")]
    add("1992-12-29-general", c["candidate"], None, None, None, "winner as declared in the Kenya Gazette", c["source_id"], c["source_page"],
        note="No official vote figures for 1992 are held in this repository.")
    df = pd.DataFrame(rows)
    df["_d"] = df.election_id.str.slice(0, 10)
    df["_v"] = df.votes.fillna(-1)
    df = df.sort_values(["_d", "basis", "_v", "share_pct"], ascending=[False, True, False, False], kind="stable")
    return df.drop(columns=["_d", "_v"]).reset_index(drop=True)


def seats_by_party(winners):
    rows = []
    t97 = rcsv(TRANSCRIBED / "eck1997_mps_by_province_party.csv")
    for r in t97:
        if r["party"].lower() == "total":
            continue
        for prov in [p for p, _, _ in PROVINCE_RANGES]:
            if int(r[prov]):
                rows.append({"election_id": "1997-12-29-general", "office": "mp", "scope": prov, "party": r["party"], "seats": int(r[prov]),
                             "method": "printed table", "source_id": "eck-1997-report", "source_page": "Table 13.2"})
    for r in rcsv(TRANSCRIBED / "eck2002_parliament_by_party.csv"):
        if r["party"].lower() == "total" or not int(r["elected"]):
            continue
        rows.append({"election_id": "2002-12-27-general", "office": "mp", "scope": "national", "party": r["party"], "seats": int(r["elected"]),
                     "method": "printed table", "source_id": "eck-2002-report", "source_page": "Appendix 7"})
    w = pd.DataFrame(winners)
    for (eid, office, party, src), n in w.groupby(["election_id", "office", w.party.fillna("unresolved"), "source_id"]).size().items():
        rows.append({"election_id": eid, "office": office, "scope": "national", "party": party, "seats": int(n),
                     "method": "counted from winners", "source_id": src, "source_page": ""})
    df = pd.DataFrame(rows)
    return df.groupby(["election_id", "office", "scope", "party", "method"], as_index=False).agg(
        seats=("seats", "sum"), source_id=("source_id", lambda s: ";".join(sorted(set(s)))), source_page=("source_page", "first"))


# ------------------------------------------------------------------------------------------------
# Write
# ------------------------------------------------------------------------------------------------

def write(tables: dict[str, pd.DataFrame]) -> dict:
    GOLD.mkdir(parents=True, exist_ok=True)
    manifest = {"tables": {}}
    for name, df in tables.items():
        df = df.copy()
        for col in df.columns:
            if df[col].dtype == float and df[col].dropna().map(float.is_integer).all() and col != "share_pct":
                df[col] = df[col].astype("Int64")
            elif df[col].dtype == object:
                vals = df[col].dropna()
                if len(vals) and all(isinstance(v, (int, float)) and not isinstance(v, bool) and float(v).is_integer() for v in vals):
                    df[col] = df[col].astype("Int64")
                elif len({type(v) for v in vals}) > 1:
                    df[col] = df[col].map(lambda v: None if v is None or (isinstance(v, float) and pd.isna(v)) else str(v))
        csv_path, pq_path = GOLD / f"{name}.csv", GOLD / f"{name}.parquet"
        df.to_csv(csv_path, index=False, lineterminator="\n")
        df.to_parquet(pq_path, index=False)
        manifest["tables"][name] = {"description": dictionary.TABLES[name][0], "rows": len(df), "columns": list(df.columns),
                                    "csv_sha256": hashlib.sha256(csv_path.read_bytes()).hexdigest()}
    (GOLD / "manifest.json").write_text(json.dumps(manifest, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    (ROOT / "docs").mkdir(exist_ok=True)
    (ROOT / "docs" / "DATA_DICTIONARY.md").write_text(dictionary.markdown(manifest), encoding="utf-8")
    return manifest


def build() -> dict:
    F = Flags()
    counties, constituencies, wards, register = build_units()
    pc = presidential_candidates()
    cands, units, winners = [], [], []
    results_2022(cands, units, pc, counties, F)
    winners_2022(winners, counties, constituencies, F)
    results_2017_aug(cands, units, pc, constituencies, F)
    results_feed(cands, units, winners, "feed-2017-r2-president.json", "2017-10-26-fresh-presidential", "president", "county",
                 counties, constituencies, pc, F, 2017)
    for office, slug in OFFICE_FEED.items():
        level = "constituency" if office == "mp" else "county"
        results_feed(cands, units, winners, f"feed-2017-{slug}.json", "2017-08-08-general", office, level, counties, constituencies, pc, F, 2017)
        results_feed(cands, units, winners, f"feed-2013-{slug}.json", "2013-03-04-general", office, level, counties, constituencies, pc, F, 2013)
    results_feed(cands, units, winners, "feed-2013-president.json", "2013-03-04-general", "president", "constituency",
                 counties, constituencies, pc, F, 2013)
    mp_names_2013(winners, F)
    results_2007(cands, units, pc, F)
    results_2002(cands, units, pc)
    results_1997(cands, units, pc, F)

    F.add("results", "2013-03-04-general", "mp, all constituencies",
          "The results table prints long names over two lines; the extraction keeps the line next to the vote figure, so part of a "
          "candidate's name can be missing (for example 'KIBE MUIGUA' for Amos Kibe Muigua).",
          "Votes and parties are unaffected and reconcile with the printed seat totals. Winners' full names are taken from Gazette "
          "Notice 3159 in the winners table.", "iebc-2013-election-data")
    results = pd.DataFrame(cands)
    for r in results[results.quality_flags != ""].itertuples():
        F.add("results", r.election_id, f"{r.office}, {r.unit_name}, {r.candidate_as_printed or r.candidate}", r.quality_flags,
              "Cleaned value in candidate and party; the printed value kept beside it.", r.source_id)
    c97 = pd.DataFrame([{"constituency_code": u["unit_code"], "name_1997": u["unit_name"], "province": province_of(u["unit_code"])}
                        for u in units if u["election_id"] == "1997-12-29-general"])
    n07 = {u["unit_code"]: u["unit_name"] for u in units if u["election_id"] == "2007-12-27-general"}
    c97["name_2007"] = c97.constituency_code.map(n07)
    aliases = pd.DataFrame([{"party_as_printed": k, "party": v[0], "rule": v[1]} for k, v in clean.PARTY_ALIASES.items()] +
                           [{"party_as_printed": k, "party": None, "rule": "unresolved (2013)"} for k in sorted(clean.PARTY_UNRESOLVED_2013)])
    sort = lambda df, cols: df.sort_values(cols, kind="stable").reset_index(drop=True)
    tables = {
        "elections": pd.DataFrame(rcsv(REF / "elections.csv")),
        "counties": counties,
        "constituencies": constituencies,
        "wards": wards,
        "constituencies_1997_2007": c97,
        "register_2022": register,
        "results": sort(results, ["election_id", "office", "unit_level", "unit_code"]),
        "result_units": sort(pd.DataFrame(units), ["election_id", "office", "unit_level", "unit_code"]),
        "winners": sort(pd.DataFrame(winners), ["election_id", "office", "unit_code"]),
        "national_president": national_president(cands, units, pc),
        "seats_by_party": sort(seats_by_party(winners), ["election_id", "office", "scope", "seats"]),
        "party_aliases": aliases,
        "quality_flags": pd.DataFrame(F.rows),
    }
    return write(tables)


if __name__ == "__main__":
    m = build()
    for k, v in m["tables"].items():
        print(f"{k:28s} {v['rows']:>7,} rows")
