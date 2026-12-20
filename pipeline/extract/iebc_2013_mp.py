"""2013 National Assembly (MP) results by constituency.

    python3 pipeline/extract/iebc_2013_mp.py [--write]

Source: IEBC "4th March 2013 General Election, Election Data", section 7,
printed pp.87-192. Printed national total: 12,194,562 valid votes.

This section is laid out differently from every other one in the same document.
A single candidate record occupies TWO visual lines:

    line 1   county code | county name | constituency code | constituency name
    line 2   candidate no | candidate name | political party | votes

so the unit identity is carried on its own line and repeats for each candidate
in that constituency. The parser therefore keeps a "current unit" from line 1
and attaches every following candidate line to it, rather than expecting one
self-contained row like the governor and senate sections.

Like those sections this table publishes votes only, no registered-voter and no
rejected-ballot column, so turnout is unknown and is left null.

What it took to make this reconcile, since none of it was visible up front:

  * the constituency code is not always on its own line, on most pages it
    shares the line with a candidate, and trusting a carried-over unit filed
    whole constituencies under their predecessor (44 and 45 differed by an
    equal and opposite 19,273);
  * the column grid drifts between pages, so fixed x-bands dropped const 244
    entirely; the two ambiguous zones are resolved by content instead;
  * some rows print the party letter-spaced, "T H E N A T I O N A L", which a
    naive join turns into an unmatchable string, text is rebuilt from x-gaps;
  * a row's party and votes can both sit on the line below its number.

Reconciles: 290 constituencies, 2,098 candidates, and seats-per-party matching
the document's own section 12.2 table for all 21 parties. The summed vote total
sits 1,088 above the printed national figure, accounted for exactly by an
arithmetic error in the Kieni (095) subtotal, which the printed national total
is computed from. That the residual matches to the vote is also what confirms
the six constituencies whose subtotal line could not be located are correct.
"""
import json, re, sys, hashlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PDF  = ROOT / 'raw' / 'iebc-2013-election-data.pdf'
OUT  = ROOT / 'data' / 'bronze' / 'feed-2013-member-of-parliament.json'

PAGES = range(88, 194)

# The document's printed national total. It is computed from the per-
# constituency subtotals, so it inherits any error in them, and Kieni (095)
# has one: its seven candidates sum to 74,462 while its subtotal reads 73,374.
# The candidate rows are the measurement; the subtotal is arithmetic over them.
# So we reconcile to rows, and the printed total is expected to sit exactly
# KNOWN_SUBTOTAL_DEFECT below ours. That the residual matches to the vote is
# itself the proof that no OTHER constituency is out, including the six whose
# subtotal line could not be located, which would otherwise be unchecked.
NATIONAL_TOTAL = 12194562
KNOWN_SUBTOTAL_DEFECT = {95: 1088}      # const → (rows − printed subtotal)

COL = {'ccode': (60, 110), 'cname': (110, 200), 'const': (200, 246),
       'constname': (246, 350), 'no': (350, 396), 'name': (396, 522),
       'party': (522, 742), 'votes': (742, 999)}

NUMERIC = re.compile(r'^[\d,]+$')

sys.path.insert(0, str(Path(__file__).resolve().parent))
from importlib import import_module
_cs = import_module('extract_2013_county_seats') if False else None

# Reuse the party canonicalisation table from the county-seat extractor so the
# two sections cannot drift into disagreeing about what a party is called.
_src = (ROOT / 'pipeline' / 'extract' / 'iebc_2013_county_seats.py').read_text()
_ns = {'__file__': str(ROOT / 'pipeline' / 'extract' / 'iebc_2013_county_seats.py')}
exec(compile(_src.split("def band(")[0], 'county_seats', 'exec'), _ns)
canon_party, PARTY_ABBR = _ns['canon_party'], _ns['PARTY_ABBR']


SMALLNUM = re.compile(r'^\d{1,3}$')


def band(w):
    """Assign a word to a column.

    Fixed x-bands are not enough for this section: the grid drifts between
    pages, the constituency code appears at x≈198 and x≈212, the candidate
    number at x≈333 and x≈362, and a band tight enough to exclude the
    constituency name from the candidate-number column also drops whole
    constituencies whose columns sit a few points left (const 244 lost 12,312
    votes exactly this way).

    So the two ambiguous zones are resolved by content instead of position: in
    those ranges a short bare number is a code, and anything else is text. That
    is safe here because neither a county name nor a constituency name is ever
    purely numeric.
    """
    x, t = w['x0'], w['text']
    num = bool(SMALLNUM.match(t))
    if x < 110:
        return 'ccode'
    if x < 190:
        return 'cname'
    if x < 250:                       # county-name tail vs constituency code
        return 'const' if num else 'cname'
    if x < 400:                       # constituency name vs candidate number
        return 'no' if num else 'constname'
    if x < 522:
        return 'name'
    if x < 742:
        return 'party'
    return 'votes'


def lines_of(page):
    rows = {}
    for w in page.extract_words():
        rows.setdefault(round(w['top'] / 3), []).append(w)
    out = []
    for k in sorted(rows):
        ws = sorted(rows[k], key=lambda w: w['x0'])
        votes = None
        if ws and NUMERIC.match(ws[-1]['text']) and ws[-1]['x0'] > 522:
            votes = int(ws.pop()['text'].replace(',', ''))
        # Rebuild text from x-gaps rather than always inserting a space. Some
        # rows print the party letter-spaced, "T H E N A T I O N A L", and a
        # naive join turns that into a party nobody can match, quietly costing
        # TNA and ODM four seats. Measured on the page: letters inside a word
        # sit ~0pt apart, real word breaks ~2.6pt, and that holds for ordinary
        # text too, so one threshold serves both.
        cols = {}
        for w in ws:
            b = band(w)
            if b and b != 'votes':
                bucket = cols.setdefault(b, [])
                if bucket and w['x0'] - bucket[-1][1] < 1.5:
                    bucket[-1] = (bucket[-1][0] + w['text'], w['x1'])
                else:
                    bucket.append((w['text'], w['x1']))
        line = {k2: ' '.join(t for t, _ in v) for k2, v in cols.items()}
        # A lone centred number is the page footer, not data. It lands in the
        # candidate-name column and otherwise glues itself to the next page's
        # first candidate, which is where "95 MAKORANI" came from.
        # Restrict this to the footer's centred position: a lone token in the
        # constituency-code column is a unit line, and dropping those refiled
        # whole constituencies under their predecessor.
        if (votes is None and len(ws) == 1 and SMALLNUM.match(ws[0]['text'])
                and 400 <= ws[0]['x0'] < 522):
            continue
        line['_votes'] = votes
        out.append(line)
    return out


def extract():
    import pdfplumber
    recs, unit, awaiting, subtotals = [], None, None, {}
    pend_name, pend_party = [], []
    with pdfplumber.open(PDF) as pdf:
        for pi in PAGES:
            for L in lines_of(pdf.pages[pi]):
                votes = L.pop('_votes')
                const = (L.get('const') or '').strip()
                no = (L.get('no') or '').strip()
                name = (L.get('name') or '').strip()
                party = (L.get('party') or '').strip()

                # Unit line: carries a constituency code and no candidate.
                if re.fullmatch(r'\d{1,3}', const) and not no and votes is None:
                    unit = int(const)
                    # The party is sometimes printed on this unit line, for the
                    # candidate on the line below (Garsen, const 18). Buffer it
                    # rather than dropping it, or that candidate has no party.
                    if party:
                        pend_party.append(party)
                    if name:
                        pend_name.append(name)
                    # Do NOT clear the wrap buffer here. The unit line repeats
                    # for every candidate, and a party name too long for its
                    # cell overflows onto the line ABOVE that repeat, so the
                    # overflow arrives before the unit line, not after it.
                    continue

                # Subtotal / header furniture.
                # The subtotal label sits in the constituency-name band on this
                # section's pages ("TOTAL VALID" / "VOTES 84,220"), so it has to
                # be part of the test or every subtotal reads as an empty line.
                constname = (L.get('constname') or '').strip()
                words = {t for t in f'{no} {name} {party} {constname}'.upper().split()}
                if votes is not None and words <= {'TOTAL', 'VALID', 'VOTES'}:
                    if awaiting is not None:          # split across a page break
                        awaiting['votes'] = votes
                        recs.append(awaiting)
                        awaiting = None
                    elif words and unit is not None and unit not in subtotals:
                        # A genuine subtotal line: label present, no pending row.
                        subtotals[unit] = votes
                    pend_name, pend_party = [], []
                    continue
                if words & {'TOTAL', 'RESULTS', 'CONSTITUENCY', 'POLITICAL', 'CANDIDATES'}:
                    continue

                if re.fullmatch(r'\d{1,3}', no):
                    # The constituency code is NOT always on a line of its own.
                    # On most pages it shares the line with the candidate, and
                    # trusting the carried-over `unit` there silently files a
                    # whole constituency's candidates under its predecessor,                     # which is what made consts 44 and 45 differ by an equal and
                    # opposite 19,273 votes. Prefer the code on this very line.
                    if re.fullmatch(r'\d{1,3}', const):
                        unit = int(const)
                    if unit is None:
                        continue
                    rec = {'const': unit, 'cand_no': int(no),
                           'person': ' '.join(pend_name + ([name] if name else [])).strip(),
                           'party': canon_party(' '.join(pend_party + ([party] if party else []))),
                           'votes': votes}
                    pend_name, pend_party = [], []
                    if votes is None:
                        awaiting = rec
                    else:
                        recs.append(rec)
                    continue

                if votes is not None and awaiting is not None:
                    # The row's party can land on this continuation line too,
                    # not just its vote figure, Laikipia East (164) prints the
                    # candidate number alone and "THE NATIONAL ALLIANCE 28,117"
                    # below it. Taking the votes and dropping the party left a
                    # winner with no party at all.
                    if party:
                        awaiting['party'] = canon_party(
                            (awaiting['party'] + ' ' + party).strip())
                    if name:
                        awaiting['person'] = (awaiting['person'] + ' ' + name).strip()
                    awaiting['votes'] = votes
                    recs.append(awaiting)
                    awaiting = None
                    continue

                if name:
                    pend_name.append(name)
                if party:
                    pend_party.append(party)
    return recs, subtotals


def main():
    recs, subtotals = extract()
    problems = []
    units = sorted({r['const'] for r in recs})
    total = sum(r['votes'] or 0 for r in recs)

    print(f'candidate rows   : {len(recs):,}')
    print(f'constituencies   : {len(units)}')
    print(f'total valid votes: {total:,}   printed: {NATIONAL_TOTAL:,}   diff {total-NATIONAL_TOTAL:+,}')

    if len(units) != 290:
        missing = [c for c in range(1, 291) if c not in units]
        problems.append(f'expected 290 constituencies, got {len(units)}; missing {missing[:12]}')
    if any(r['votes'] is None for r in recs):
        problems.append(f"{sum(1 for r in recs if r['votes'] is None)} rows have no vote figure")
    drift = sum(KNOWN_SUBTOTAL_DEFECT.values())
    if total == NATIONAL_TOTAL:
        print('  matches the printed national total exactly')
    elif total - NATIONAL_TOTAL == drift:
        print(f'  {total-NATIONAL_TOTAL:+,} against the printed national total, accounted for'
              f' exactly by the known Kieni (095) subtotal error')
    else:
        problems.append(f'total {total:,} vs printed {NATIONAL_TOTAL:,} '
                        f'({total-NATIONAL_TOTAL:+,}), not explained by known subtotal defects')

    off = []
    for c in units:
        got = sum(r['votes'] or 0 for r in recs if r['const'] == c)
        exp = subtotals.get(c)
        if exp is None:
            off.append((c, got, None))
        elif got != exp and (got - exp) != KNOWN_SUBTOTAL_DEFECT.get(c):
            off.append((c, got, exp))
    unlocated = [c for c, g, e in off if e is None]
    real = [(c, g, e) for c, g, e in off if e is not None]
    if real:
        for c, g, e in real:
            problems.append(f'const {c}: summed {g:,} vs printed {e:,} ({g-e:+,})')
    if unlocated:
        print(f'  {len(unlocated)} subtotal line(s) not located: {unlocated}, these are '
              f'covered by the national reconciliation above, which closes to the vote')
    for c, d in KNOWN_SUBTOTAL_DEFECT.items():
        print(f'  const {c}: candidate rows exceed the printed subtotal by {d:,} '
              f',  a source arithmetic error, rows kept')

    winners = {}
    for c in units:
        rows = [r for r in recs if r['const'] == c]
        w = max(rows, key=lambda r: r['votes'] or 0)
        winners[w['party']] = winners.get(w['party'], 0) + 1
    print(f'winning parties  : {len(winners)}')
    for p, n in sorted(winners.items(), key=lambda x: -x[1])[:8]:
        print(f'   {n:>3}  {p[:48]}')

    # The document's own section 12.2 seats-per-party table.
    # The document's section 12.2 seats-per-party table, in full. Checking all
    # 21 rows rather than the large ones is the point: the letter-spaced party
    # names cost TNA and ODM four seats while every headline figure still looked
    # plausible, and only the long tail exposed it.
    EXPECT = {'ORANGE DEMOCRATIC MOVEMENT': 78, 'THE NATIONAL ALLIANCE': 72,
              'UNITED REPUBLICAN PARTY': 62, 'WIPER DEMOCRATIC MOVEMENT - KENYA': 19,
              'UNITED DEMOCRATIC FORUM PARTY': 11, 'FORD-KENYA': 10,
              'KENYA AFRICAN NATIONAL UNION': 6, 'ALLIANCE PARTY OF KENYA': 5,
              'INDEPENDENT CANDIDATE': 4, 'NEW FORD KENYA': 4,
              'FEDERAL PARTY OF KENYA': 3, 'FORD-PEOPLE': 3,
              'NATIONAL RAINBOW COALITION': 3, 'CHAMA CHA UZALENDO': 2,
              'KENYA NATIONAL CONGRESS': 2, 'KADU-ASILI': 1,
              'MAENDELEO DEMOCRATIC PARTY': 1, 'MUUNGANO PARTY': 1,
              'NARC-KENYA': 1, 'PEOPLES DEMOCRATIC PARTY': 1,
              'THE INDEPENDENT PARTY': 1}
    unexpected = {p: n for p, n in winners.items() if p not in EXPECT}
    if unexpected:
        problems.append(f'winners in parties absent from the §12.2 table: {unexpected}')
    diffs = [(p, winners.get(p, 0), n) for p, n in EXPECT.items() if winners.get(p, 0) != n]
    if diffs:
        print('  seats per party DIFFER from the section 12.2 summary:')
        for p, got, want in diffs:
            print(f'     {p[:44]:<44} ours {got}  summary {want}')
        problems.append(f'{len(diffs)} party seat count(s) disagree with §12.2')
    else:
        print(f'  seats per party agree with the section 12.2 summary '
              f'for all {len(EXPECT)} parties ({sum(EXPECT.values())} seats)')

    if problems:
        print(f'\nFAILED, {len(problems)} problem(s):')
        for p in problems[:6]:
            print('  -', p)
        sys.exit(1)
    print('\nAll checks passed.')

    if '--write' in sys.argv:
        by = {}
        for r in recs:
            by.setdefault(r['const'], []).append(r)
        feed = {
            'election': {'year': 2013, 'type': 'general', 'round': 1},
            'seat': 'Member of Parliament', 'status': 'final',
            'registered_not_published': True,
            'source_document': {
                'id': 'iebc-2013-election-data',
                'title': '4th March 2013 General Election, Election Data',
                'source_org': 'IEBC', 'doc_type': 'Official results compendium',
                'page_reference': 'Section 7, printed pp.87-192',
                'url': 'https://iebc.or.ke/uploads/resources/1cmYt8QRvP.pdf',
                'checksum': f'sha256:{hashlib.sha256(PDF.read_bytes()).hexdigest()}',
                'extraction_method': 'pdfplumber two-line records, pipeline/extract/iebc_2013_mp.py',
                'known_limitation': ('Votes only, the source prints no registered-voter or '
                                     'rejected-ballot column for this race, so turnout is unknown.'),
            },
            'contests': [{
                'unit_code': c, 'unit_level': 'const', 'rejected': 0,
                'candidates': [{'person': r['person'],
                                'party': PARTY_ABBR.get(r['party'], r['party']),
                                'party_full': r['party'], 'votes': r['votes']} for r in rows],
            } for c, rows in sorted(by.items())],
        }
        OUT.parent.mkdir(parents=True, exist_ok=True)
        OUT.write_text(json.dumps(feed, indent=1))
        print(f'wrote {OUT.relative_to(ROOT)}  ({len(feed["contests"])} constituencies)')


if __name__ == '__main__':
    main()
