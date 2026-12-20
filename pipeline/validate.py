"""Validate the bronze and gold layers against each other and against the totals printed in the sources.

    python pipeline/validate.py          # writes data/CHECKS.md, exits 1 if any check fails

Every check compares figures to something the source itself prints (a total line, a summary table, a
percentage) or to an arithmetic identity that must hold (wards add up to constituencies). Known defects
in the sources are asserted exactly, so a change in them is caught as well.
"""

from __future__ import annotations

import csv
import hashlib
import json
import re
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
BRONZE = ROOT / "data" / "bronze"
GOLD = ROOT / "data" / "gold"
REF = ROOT / "reference"
TRANSCRIBED = ROOT / "transcribed"


def g(name: str) -> pd.DataFrame:
    return pd.read_csv(GOLD / f"{name}.csv", dtype={"unit_code": str, "county_code": "Int64"}, keep_default_na=True)


def b(name: str) -> pd.DataFrame:
    return pd.read_csv(BRONZE / name)


def printed(eid: str, scope: str = "national") -> dict:
    out = {}
    with open(REF / "printed_totals.csv", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r["election_id"] == eid and r["scope"] == scope:
                out[r["field"]] = float(r["value"]) if "." in r["value"] else int(r["value"])
    return out


CHECKS: list[tuple[str, str, bool, str]] = []


def check(area: str, name: str):
    def deco(fn):
        def run():
            try:
                ok, detail = fn()
            except Exception as e:  # a crash is a failure, with the reason
                ok, detail = False, f"{type(e).__name__}: {e}"
            detail = re.sub(r"np\.\w+\(([^)]*)\)", r"\1", str(detail))   # same text whatever the numpy version
            CHECKS.append((area, name, bool(ok), detail))
        run.__name__ = fn.__name__
        REGISTRY.append(run)
        return run
    return deco


REGISTRY: list = []

# ----------------------------------------------------------------------------- 2022 register


@check("Register 2022", "1,450 wards, 290 constituencies and 47 counties, each code once")
def _():
    w, c, k = b("iebc_2022_register_ward.csv"), b("iebc_2022_register_constituency.csv"), b("iebc_2022_register_county.csv")
    ok = (len(w), w.ward_code.nunique(), len(c), c.constituency_code.nunique(), len(k), k.county_code.nunique()) == (1450, 1450, 290, 290, 47, 47)
    return ok, f"{len(w)} wards, {len(c)} constituencies, {len(k)} counties"


@check("Register 2022", "Wards add up to every constituency, and constituencies to every county")
def _():
    w, c, k = b("iebc_2022_register_ward.csv"), b("iebc_2022_register_constituency.csv"), b("iebc_2022_register_county.csv")
    wc = w.groupby("constituency_code").registered.sum()
    cc = c.groupby("county_code").registered.sum()
    bad_c = (c.set_index("constituency_code").registered - wc).abs().gt(0).sum()
    bad_k = (k.set_index("county_code").registered - cc).abs().gt(0).sum()
    return bad_c == 0 and bad_k == 0, f"{bad_c} constituencies and {bad_k} counties differ"


@check("Register 2022", "Each schedule adds up to the total printed under it")
def _():
    t = b("iebc_2022_register_printed_totals.csv").set_index("schedule").total
    sums = {1: b("iebc_2022_register_ward.csv").registered.sum(), 2: b("iebc_2022_register_constituency.csv").registered.sum(),
            3: b("iebc_2022_register_county.csv").registered.sum(), 4: b("iebc_2022_register_prison.csv").registered.sum(),
            5: b("iebc_2022_register_diaspora.csv").registered.sum()}
    diffs = {s: int(sums[s] - t[s]) for s in sums}
    return all(v == 0 for v in diffs.values()), f"printed totals {dict(t)}; differences {diffs}"


@check("Register 2022", "Register (in Kenya) plus prisons plus diaspora equals the registered voters on Form 34C")
def _():
    t = b("iebc_2022_register_printed_totals.csv").set_index("schedule").total
    f = b("iebc_2022_form34c_president_county.csv")
    nat = int(f[f.line == "national"].registered.iloc[0])
    s = int(t[3] + t[4] + t[5])
    return s == nat, f"{t[3]:,} + {t[4]:,} + {t[5]:,} = {s:,}; Form 34C {nat:,}"


# ----------------------------------------------------------------------------- 2022 president


@check("President 2022", "Counties and diaspora add up to the national total line of Form 34C in every column")
def _():
    f = b("iebc_2022_form34c_president_county.csv")
    cols = ["registered", "odinga_raila", "ruto_william_samoei", "waihiga_david_mwaure", "wajackoyah_george_luchiri", "valid", "rejected"]
    nat = f[f.line == "national"][cols].iloc[0]
    diff = (f[f.line != "national"][cols].sum() - nat)
    return bool((diff == 0).all()) and len(f[f.line == "county"]) == 47, f"differences: {diff.to_dict()}"


@check("President 2022", "Candidates add up to valid votes except Kilifi (10) and West Pokot (100), as printed")
def _():
    u = g("result_units")
    u = u[(u.election_id == "2022-08-09-general") & (u.office == "president")]
    bad = u[u.valid_printed != u.valid_sum_of_candidates]
    got = dict(zip(bad.unit_name, (bad.valid_printed - bad.valid_sum_of_candidates).astype(int)))
    return got == {"Kilifi": 10, "West Pokot": 100}, f"{got}"


@check("President 2022", "Gold national figures equal Form 34C (Ruto 7,176,141; Odinga 6,942,930)")
def _():
    n = g("national_president")
    n = n[n.election_id == "2022-08-09-general"].set_index("candidate").votes
    return (n["William Samoei Ruto"], n["Raila Odinga"]) == (7176141, 6942930), n.to_dict()


@check("President 2022", "Gazette Notice 7995 lists the four candidates with the parties used in the tables")
def _():
    c = b("iebc_2022_presidential_candidates.csv")
    ref = pd.read_csv(REF / "presidential_candidates.csv")
    ref = ref[ref.election_id == "2022-08-09-general"]
    got = {f"{r.other_names} {r.surname}".split()[-1]: r.abbreviation for r in c.itertuples()}
    want = {r.column_key.split("_")[0].capitalize(): r.party for r in ref.itertuples()}
    return len(c) == 4 and got == want, f"gazette {got}; tables {want}"


@check("Winners 2022", "Gazette notices give one winner for each of 47 governors, 47 senators, 47 woman reps and 290 MPs, all named")
def _():
    w = g("winners")
    w = w[w.election_id == "2022-08-09-general"]
    counts = w.groupby("office").size().to_dict()
    unnamed = int(w.winner.isna().sum()) + int(w.party.isna().sum())
    return counts == {"governor": 47, "mp": 290, "senator": 47, "woman_rep": 47} and unnamed == 0, f"{counts}; {unnamed} missing names or parties"


# ----------------------------------------------------------------------------- 2017


@check("President 2017 (8 Aug)", "Constituency rows against the national line: only Nyando's blank row and the form's own 1-vote slip differ")
def _():
    f = b("iebc_2017_form34c_president_constituency.csv")
    p = printed("2017-08-08-general")
    m = {"reg": "registered", "valid": "valid", "rejected": "rejected"}
    diff = {k: int(p[m.get(k, k)] - f[k].fillna(0).sum()) for k in ["reg", "aukot", "dida", "jirongo", "kaluyu", "kenyatta", "mwaura",
                                                                      "nyagah", "odinga", "valid", "rejected"]}
    expect = {"reg": -34, "aukot": 0, "dida": 0, "jirongo": 0, "kaluyu": 0, "kenyatta": 26, "mwaura": 0, "nyagah": 0, "odinga": 21,
              "valid": 48, "rejected": 0}
    return diff == expect, f"national minus rows: {diff}"


@check("President 2017 (8 Aug)", "Candidates add up to valid votes in every complete row")
def _():
    u = g("result_units")
    u = u[(u.election_id == "2017-08-08-general") & (u.office == "president") & u.valid_printed.notna()]
    bad = int((u.valid_printed != u.valid_sum_of_candidates).sum())
    return bad == 0, f"{len(u)} rows, {bad} differ"


@check("President 2017 (26 Oct)", "County figures add up to IEBC Table 3 for every candidate")
def _():
    r = g("results")
    s = r[r.election_id == "2017-10-26-fresh-presidential"].groupby("candidate").votes.sum()
    p = printed("2017-10-26-fresh-presidential")
    diff = {k: int(s[k] - v) for k, v in p.items()}
    return all(v == 0 for v in diff.values()), f"differences {diff}"


@check("Other offices 2013 and 2017", "Every unit has candidates and exactly one winner (47 counties; 290 MPs in 2013, 289 in 2017)")
def _():
    w = g("winners")
    w = w[w.election_id.isin(["2013-03-04-general", "2017-08-08-general"])]
    counts = w.groupby(["election_id", "office"]).size().to_dict()
    expect = {(e, o): 47 for e in ("2013-03-04-general", "2017-08-08-general") for o in ("governor", "senator", "woman_rep")}
    expect |= {("2013-03-04-general", "mp"): 290, ("2017-08-08-general", "mp"): 289}
    dup = int(w.duplicated(["election_id", "office", "unit_code"]).sum())
    return counts == expect and dup == 0, f"{counts}; {dup} duplicates"


@check("MPs 2013", "Seats per party from the results table match Gazette Notice 3159 for all 290 seats")
def _():
    q = g("quality_flags")
    mism = q[(q.table == "winners") & (q.election_id == "2013-03-04-general")]
    w = g("winners")
    w = w[(w.election_id == "2013-03-04-general") & (w.office == "mp")]
    return len(mism) == 0 and w.winner.notna().all(), f"{len(mism)} party disagreements; {int(w.winner.isna().sum())} unnamed"


# ----------------------------------------------------------------------------- 2013


@check("President 2013", "290 constituencies plus the printed diaspora total equal the printed grand total for every candidate")
def _():
    r = g("results")
    s = r[(r.election_id == "2013-03-04-general") & (r.office == "president")].groupby("candidate").votes.sum()
    pc = pd.read_csv(REF / "presidential_candidates.csv")
    key = dict(zip(pc[pc.election_id == "2013-03-04-general"].candidate, pc[pc.election_id == "2013-03-04-general"].column_key))
    grand, dias = printed("2013-03-04-general"), printed("2013-03-04-general", "diaspora")
    diff = {c: int(s[c] + dias[key[c]] - grand[key[c]]) for c in s.index}
    n = r[(r.election_id == "2013-03-04-general") & (r.office == "president")].unit_code.nunique()
    return n == 290 and all(v == 0 for v in diff.values()), f"{n} constituencies; differences {diff}"


# ----------------------------------------------------------------------------- 2007


@check("President 2007", "ECK sheets: 165 add up, 40 do not as printed, 1 blank, 4 missing")
def _():
    u = g("result_units")
    u = u[u.election_id == "2007-12-27-general"]
    st = u.status.value_counts().to_dict()
    expect = {"adds up": 165, "sheet does not add up": 40, "blank sheet": 1, "no page in the ECK file": 4}
    return st == expect and len(u) == 210, f"{st}"


@check("President 2007", "Declared national figures equal the IREC report's table (Kibaki 4,584,721; 46.42 / 44.07 / 8.91)")
def _():
    n = g("national_president")
    n = n[(n.election_id == "2007-12-27-general") & (n.basis.str.startswith("declared"))].set_index("candidate")
    return (int(n.loc["Mwai Kibaki"].votes), list(n.share_pct)) == (4584721, [46.42, 44.07, 8.91]), n[["votes", "share_pct"]].to_dict()


# ----------------------------------------------------------------------------- 1997 and 2002


@check("President 1997", "All 210 constituencies: the 15 candidates equal votes cast minus rejected")
def _():
    u = g("result_units")
    u = u[u.election_id == "1997-12-29-general"]
    bad = int((u.valid_sum_of_candidates != u.votes_cast - u.rejected).sum())
    return len(u) == 210 and bad == 0, f"{len(u)} rows, {bad} differ"


@check("President 1997", "Summed rows reproduce the winner's total and both shares quoted by IREC (Moi 2,500,320, 40.45%; Kibaki 30.83%)")
def _():
    n = g("national_president")
    n = n[n.election_id == "1997-12-29-general"].set_index("candidate")
    p = printed("1997-12-29-general")
    got = (int(n.loc["Daniel arap Moi"].votes), float(n.loc["Daniel arap Moi"].share_pct), float(n.loc["Mwai Kibaki"].share_pct))
    return got == (p["winner_votes"], p["winner_share_pct"], p["runner_up_share_pct"]), f"{got}"


@check("President 2002", "Provinces add up to the printed national row of Appendix 5 in every column")
def _():
    t = pd.read_csv(TRANSCRIBED / "eck2002_president_by_province.csv")
    nat = t[t.province.str.upper().str.startswith("NATIONAL")].iloc[0]
    rows = t[~t.province.str.upper().str.startswith("NATIONAL")]
    cols = [c for c in t.columns if c not in ("province", "turnout_pct")]
    diff = {c: int(rows[c].sum() - nat[c]) for c in cols}
    return all(v == 0 for v in diff.values()), f"differences {diff}"


@check("Seats", "1997 MPs by province add up to 210; 2002 elected MPs add up to 210")
def _():
    s = g("seats_by_party")
    a = int(s[(s.election_id == "1997-12-29-general")].seats.sum())
    c = int(s[(s.election_id == "2002-12-27-general")].seats.sum())
    return (a, c) == (210, 210), f"1997 {a}, 2002 {c}"


# ----------------------------------------------------------------------------- gold integrity


@check("Gold tables", "No duplicate candidate rows; votes are whole and not negative")
def _():
    r = g("results")
    named = r[r.candidate.notna()]
    dup = int(named.duplicated(["election_id", "office", "unit_level", "unit_code", "candidate", "party_as_printed"]).sum())
    neg = int((r.votes < 0).sum())
    return dup == 0 and neg == 0 and r.votes.notna().all(), f"{dup} duplicates, {neg} negative"


@check("Gold tables", "Every county and constituency code in the results exists in the unit tables")
def _():
    r = g("results")
    counties = set(g("counties").county_code)
    cons = set(g("constituencies").constituency_code)
    bad_c = set(r.county_code.dropna()) - counties
    k = r[r.unit_level == "constituency"].unit_code.astype(int)
    bad_k = set(k) - cons
    return not bad_c and not bad_k, f"unknown counties {sorted(bad_c)}; unknown constituencies {sorted(bad_k)}"


@check("Gold tables", "Each unit's candidate rows add up to its valid_sum_of_candidates")
def _():
    r, u = g("results"), g("result_units")
    s = r.groupby(["election_id", "office", "unit_level", "unit_code"]).votes.sum().rename("s")
    m = u.merge(s, on=["election_id", "office", "unit_level", "unit_code"], how="left")
    m = m[m.valid_sum_of_candidates.notna()]
    bad = int((m.s != m.valid_sum_of_candidates).sum())
    return bad == 0, f"{len(m)} units, {bad} differ"


@check("Gold tables", "Manifest checksums match the files")
def _():
    m = json.loads((GOLD / "manifest.json").read_text())
    bad = [t for t, v in m["tables"].items() if hashlib.sha256((GOLD / f"{t}.csv").read_bytes()).hexdigest() != v["csv_sha256"]]
    return not bad, f"{len(m['tables'])} tables; mismatched {bad}"


def run() -> list[tuple[str, str, bool, str]]:
    CHECKS.clear()
    for fn in REGISTRY:
        fn()
    return list(CHECKS)


def report(results) -> str:
    lines = ["# Checks", "", "Generated by `python pipeline/validate.py`. Each check compares the data to a figure the source itself prints, or to",
             "an identity that must hold. Known defects in the sources are asserted exactly.", "",
             f"**{sum(r[2] for r in results)} of {len(results)} checks pass.**", "", "| Area | Check | Result | Detail |", "|---|---|---|---|"]
    for area, name, ok, detail in results:
        d = str(detail).replace("|", "/").replace("\n", " ")
        lines.append(f"| {area} | {name} | {'pass' if ok else 'FAIL'} | {d[:400]} |")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    res = run()
    (ROOT / "data" / "CHECKS.md").write_text(report(res), encoding="utf-8")
    for area, name, ok, detail in res:
        print(("ok   " if ok else "FAIL ") + f"{area}: {name}" + ("" if ok else f"\n     {detail}"))
    sys.exit(0 if all(r[2] for r in res) else 1)
