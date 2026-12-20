"""
Parse IEBC Gazette Notices 9949 (governors), 9950 (MPs), 9951 (county woman members) and 9955 (senators),
22 August 2022, and 10535 (polls postponed to 29 August 2022), from the archived PDFs. Writes data/bronze/gazette_2022_{governor,mp,woman_rep,senator}.csv with, per unit:
code, elected member's name as printed, party abbreviation, votes garnered, and status
(elected, uncontested or postponed).
"""

from __future__ import annotations

import csv
import re
import sys
from pathlib import Path

import pdfplumber

ROOT = Path(__file__).resolve().parents[2]
DOCS = ROOT / "raw"
PDF = DOCS / "iebc-2022-postponed-and-elected-gazette.pdf"                     # 9949 governors, 9950 MPs, 9951 woman reps
PDF_SENATE = DOCS / "iebc-2022-senators-gazette.pdf"                # 9955 senators
PDF_POSTPONED = DOCS / "iebc-2022-postponed-results-gazette.pdf"  # 10535
OUT = ROOT / "data/bronze"

VOTES = re.compile(r"(\d{1,3}(?:[,.]\s?\d{3})+|\b\d{3,7}\b)(?=\.?\s*$|\s)")
ABBR = {"FORD": "FORD-K", "WDM–K": "WDM", "WDM-K": "WDM", "DAP-K": "DAP-K", "DAP–K": "DAP-K"}
SKIP = re.compile(r"THE KENYA GAZETTE|^County|^Code|^Const\.|^SCHEDULE|Votes$|Garnered|^\d{10}|^Name ")


def section(text: str, start: str, end: str | None) -> list[str]:
    a = text.index(start)
    a = text.index("SCHEDULE", a)
    b = text.index(end, a) if end else len(text)
    body = text[a:b]
    body = body[: body.find("Dated the")] if "Dated the" in body else body
    return [l.strip() for l in body.splitlines()[1:] if l.strip() and not SKIP.search(l.strip())]


def records(lines: list[str], lead: re.Pattern) -> list[str]:
    # A county name printed alone on its line ("017 Makueni") belongs to the constituency line that follows it.
    merged: list[str] = []
    i = 0
    while i < len(lines):
        l = lines[i]
        if re.fullmatch(r"\d{3} [A-Za-z’'\-]+(?: [A-Za-z’'\-]+)?", l) and i + 1 < len(lines) and re.match(r"^\d{2,3} ", lines[i + 1]):
            merged.append(l + " " + lines[i + 1])
            i += 2
            continue
        merged.append(l)
        i += 1
    recs: list[str] = []
    for l in merged:
        if lead.match(l):
            recs.append(l)
        elif recs:
            recs[-1] += " " + l
    return recs


def parse(rec: str, code: int, kind: str) -> dict:
    first = rec
    status = "elected"
    if re.search(r"Election\s+[Pp]ostponed", rec):
        return {"code": code, "name": "", "party": "", "votes": "", "status": "postponed", "printed": rec}
    if "Uncontested" in rec:
        status, votes = "uncontested", None
        head = rec[: rec.index("Uncontested")].strip()
    else:
        m = list(VOTES.finditer(rec))
        assert m, rec
        v = m[-1]
        votes = int(re.sub(r"[,.\s]", "", v.group()))
        head = rec[: v.start()].strip()
    tok = head.split()
    abbr = tok[-1]
    party = ABBR.get(abbr, abbr)
    return {"code": code, "name": "", "party": party, "votes": votes, "status": status, "printed": first}


def main() -> int:
    with pdfplumber.open(PDF) as pdf:
        text = "\n".join(p.extract_text() or "" for p in pdf.pages)
    out = {}
    gov = records(section(text, "GAZETTE NOTICE NO. 9949", "GAZETTE NOTICE NO. 9950"), re.compile(r"^\d{3} "))
    out["governor"] = [parse(r, int(r[:3]), "governor") for r in gov]
    mp = records(section(text, "GAZETTE NOTICE NO. 9950", "GAZETTE NOTICE NO. 9951"), re.compile(r"^\d{3} [A-Za-z’' \-]+? \d{2,3} "))
    out["mp"] = [parse(r, int(re.match(r"^\d{3} [A-Za-z’' \-]+? (\d{2,3}) ", r).group(1)), "mp") for r in mp]
    wr = records(section(text, "GAZETTE NOTICE NO. 9951", None), re.compile(r"^\d{3} "))
    out["woman_rep"] = [parse(r, int(r[:3]), "woman_rep") for r in wr]
    with pdfplumber.open(PDF_SENATE) as pdf:
        stext = "\n".join(p.extract_text() or "" for p in pdf.pages)
    sen = records(section(stext, "GAZETTE NOTICE NO. 9955", "GAZETTE NOTICE NO. 9956"), re.compile(r"^\d{3} "))
    out["senator"] = [parse(r, int(r[:3]), "senator") for r in sen]

    # 29 August 2022 postponed polls (Gazette Notice 10535) replace the "postponed" rows
    with pdfplumber.open(PDF_POSTPONED) as pdf:
        ptext = "\n".join(p.extract_text() or "" for p in pdf.pages)
    a = ptext.index("GAZETTE NOTICE NO. 10535")
    g1, g2, g3 = (ptext.index(h, a) for h in ("FIRST SCHEDULE", "SECOND SCHEDULE", "THIRD SCHEDULE"))
    pg = [l.strip() for l in ptext[g1:g2].splitlines()[1:] if re.match(r"^\d{3} ", l.strip())]
    pm = records([l.strip() for l in ptext[g2:g3].splitlines()[1:] if l.strip() and not SKIP.search(l.strip())],
                 re.compile(r"^\d{3} [A-Za-z’' \-]+? \d{2,3} "))
    later = {("governor", int(r[:3])): parse(r, int(r[:3]), "governor") for r in pg}
    later |= {("mp", int(re.match(r"^\d{3} [A-Za-z’' \-]+? (\d{2,3}) ", r).group(1))): parse(r, int(re.match(r"^\d{3} [A-Za-z’' \-]+? (\d{2,3}) ", r).group(1)), "mp") for r in pm}
    for (office, code), r in later.items():
        rows = out[office]
        i = next(n for n, x in enumerate(rows) if x["code"] == code)
        assert rows[i]["status"] == "postponed", (office, code)
        rows[i] = {**r, "status": "elected_29_aug"}
    OUT.mkdir(exist_ok=True)
    for k, rows in out.items():
        with open(OUT / f"gazette_2022_{k}.csv", "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=["code", "party", "votes", "status", "printed"])
            w.writeheader()
            for r in rows:
                w.writerow({k2: r[k2] for k2 in ("code", "party", "votes", "status", "printed")})
        codes = [r["code"] for r in rows]
        print(k, len(rows), "rows;", len(set(codes)), "unique codes;", sum(r["status"] == "postponed" for r in rows), "still postponed;",
              sum(r["status"] == "elected_29_aug" for r in rows), "elected 29 Aug;",
              sum(r["status"] == "uncontested" for r in rows), "uncontested")
    return 0


if __name__ == "__main__":
    sys.exit(main())
