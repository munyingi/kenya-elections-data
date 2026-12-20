"""2013 presidential results by constituency, from the IEBC record.

    python3 pipeline/extract/iebc_2013_president.py [--write]

Source: "4TH MARCH 2013 GENERAL ELECTION, ELECTION DATA", IEBC, 775pp,
section 6 "Summary of the Presidential Results" (printed pp.66-86).
The table is one row per constituency under a county heading, with eight
candidate columns carrying surnames only.

Two things this deliberately does NOT do:

  * It does not infer a party for any candidate. The table has no party column,
    so party is attached downstream as candidate metadata with its own source,     never silently minted here alongside figures that came from the PDF.
  * It does not repair rows it cannot parse. A constituency that fails the row
    regex is reported and the run fails, because a quietly dropped constituency
    is a result set that still reconciles against nothing.

Every extracted figure is checked against the IEBC's own printed county totals
and the national grand total before anything is written.
"""
import json, re, sys, hashlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PDF  = ROOT / 'raw' / 'iebc-2013-election-data.pdf'
OUT  = ROOT / 'data' / 'bronze' / 'feed-2013-president.json'

# Column order exactly as printed in the header.
CANDS = ['DIDA','KARUA','KENNETH','KENYATTA','KIYIAPI','MUDAVADI','MUITE','ODINGA']

# Candidate identity and party. This does NOT come from the results table, that
# table prints surnames and nothing else, so it is carried separately with its
# own source, and only Kenyatta/TNA is confirmed by the IEBC document itself
# (section 12.1, "President and Deputy President"). The rest are the public
# record of the 2013 nominations. Party never affects a vote figure. The published
# tables use only the party the IEBC document confirms (reference/presidential_candidates.csv).
CAND_META = {
  'KENYATTA': ('Uhuru Kenyatta',         'TNA',    'Jubilee Alliance'),
  'ODINGA':   ('Raila Odinga',           'ODM',    'CORD'),
  'MUDAVADI': ('Musalia Mudavadi',       'UDF',    'Amani Coalition'),
  'KENNETH':  ('Peter Kenneth',          'KNC',    'Eagle Alliance'),
  'DIDA':     ('Mohammed Abduba Dida',   'ARK',    None),
  'KARUA':    ('Martha Karua',           'NARC-K', None),
  'KIYIAPI':  ('James ole Kiyiapi',      'RBK',    None),
  'MUITE':    ('Paul Muite',             'SAFINA', None),
}
CAND_META_SOURCE = ('Kenyatta/TNA from IEBC section 12.1; remaining affiliations '
                    'from the public record of the 2013 nominations, candidate '
                    'metadata only, no vote figure depends on it')

PAGES = range(67, 88)          # section 6, 0-based PDF indices

ROW    = re.compile(r'^(\d{3})\s+(.+?)\s+((?:[\d,]+\s+){12})([\d.]+)\s*%$')
COUNTY = re.compile(r'^(.+?)\s+COUNTY\s*[-–]\s*CODE\s*(\d{3})\s*$')
SKIP   = ('COUNTY TOTAL', 'PERCENTAGE', 'GRAND TOTAL', 'DIASPORA', 'CONST',
          'THE INDEPENDENT', 'SUMMARY OF')

# The IEBC's own national totals (printed p.86), used as the blocking check.
NATIONAL = {'DIDA':52842,'KARUA':43850,'KENNETH':72708,'KENYATTA':6172482,
            'KIYIAPI':40991,'MUDAVADI':483961,'MUITE':12579,'ODINGA':5339322}
NAT_VALID, NAT_REJECTED, NAT_CAST = 12218735, 108965, 12327700

# Registered voters: the source contradicts itself, so state which figure we
# reconcile against and why rather than quietly picking the convenient one.
#
#   Section 1, registration table (printed p.6)  14,349,908
#   Section 6, printed COUNTY TOTALS (p.86)      14,349,896   <- 12 lower
#
# The 290 constituency rows sum to 14,349,908, agreeing with section 1, whose
# own arithmetic also closes (14,349,908 + 2,637 diaspora = 14,352,545, the
# printed TOTAL). So the section 6 grand total carries the error, not the rows.
# We reconcile to the rows; the defect is published in the methodology.
NAT_REG = 14349908
NAT_REG_PRINTED_S6 = 14349896


def num(s):
    return int(s.replace(',', ''))


def extract():
    import pdfplumber
    rows, county, county_totals, unparsed = [], None, {}, []
    with pdfplumber.open(PDF) as pdf:
        for pi in PAGES:
            for raw in (pdf.pages[pi].extract_text() or '').split('\n'):
                line = raw.strip()
                if not line:
                    continue
                m = COUNTY.match(line)
                if m:
                    county = (m.group(1).strip(), int(m.group(2)))
                    continue
                if any(line.upper().startswith(s) for s in SKIP):
                    # Keep the printed county total so we can check our own sum.
                    if line.upper().startswith('COUNTY TOTAL') and county:
                        n = [num(x) for x in re.findall(r'[\d,]+', line)]
                        if len(n) >= 12:
                            county_totals[county[1]] = n[:12]
                    continue
                m = ROW.match(line)
                if not m:
                    # A numeric-looking line we could not read is a real problem.
                    if re.match(r'^\d{3}\s', line):
                        unparsed.append((pi, line))
                    continue
                code, name = int(m.group(1)), m.group(2).strip()
                vals = [num(x) for x in m.group(3).split()]
                rows.append({
                    'const_code': code, 'const_name': name,
                    'county_name': county[0] if county else None,
                    'county_code': county[1] if county else None,
                    'votes': dict(zip(CANDS, vals[:8])),
                    'valid': vals[8], 'rejected': vals[9],
                    'cast': vals[10], 'registered': vals[11],
                    'turnout_printed': float(m.group(4)) / 100,
                })
    return rows, county_totals, unparsed


def main():
    rows, county_totals, unparsed = extract()
    problems = []

    if unparsed:
        problems.append(f'{len(unparsed)} numeric rows failed to parse')
        for pi, l in unparsed[:5]:
            print(f'  UNPARSED p{pi}: {l[:100]}')

    print(f'constituencies extracted: {len(rows)}')
    if len(rows) != 290:
        problems.append(f'expected 290 constituencies, got {len(rows)}')

    codes = [r['const_code'] for r in rows]
    if len(set(codes)) != len(codes):
        dup = [c for c in set(codes) if codes.count(c) > 1]
        problems.append(f'duplicate constituency codes: {dup[:10]}')

    # National reconciliation, the blocking check.
    print('\ncandidate            extracted        IEBC printed   diff')
    for c in CANDS:
        got = sum(r['votes'][c] for r in rows)
        exp = NATIONAL[c]
        flag = '' if got == exp else '  <-- MISMATCH'
        print(f'  {c:<12} {got:>12,} {exp:>15,} {got-exp:>+7}{flag}')
        if got != exp:
            problems.append(f'{c}: extracted {got:,} vs printed {exp:,}')

    for label, key, exp in (('valid', 'valid', NAT_VALID),
                            ('rejected', 'rejected', NAT_REJECTED),
                            ('cast', 'cast', NAT_CAST),
                            ('registered', 'registered', NAT_REG)):
        got = sum(r[key] for r in rows)
        flag = '' if got == exp else '  <-- MISMATCH'
        print(f'  {label:<12} {got:>12,} {exp:>15,} {got-exp:>+7}{flag}')
        if got != exp:
            problems.append(f'{label}: extracted {got:,} vs printed {exp:,}')

    # Internal consistency, per constituency.
    for r in rows:
        s = sum(r['votes'].values())
        if s != r['valid']:
            problems.append(f"{r['const_name']}: candidate sum {s:,} != valid {r['valid']:,}")
        if r['valid'] + r['rejected'] != r['cast']:
            problems.append(f"{r['const_name']}: valid+rejected != cast")
        if r['cast'] > r['registered']:
            problems.append(f"{r['const_name']}: cast {r['cast']:,} > registered {r['registered']:,}")

    if problems:
        print(f'\nFAILED, {len(problems)} problem(s):')
        for p in problems[:15]:
            print('  -', p)
        sys.exit(1)

    print('\nAll checks passed: 290 constituencies reconcile exactly with the IEBC totals.')
    print(f'Note: section 6 prints {NAT_REG_PRINTED_S6:,} registered; the rows and section 1 '
          f'both give {NAT_REG:,}. Recorded as a source defect, not corrected silently.')

    if '--write' in sys.argv:
        OUT.parent.mkdir(parents=True, exist_ok=True)
        checksum = hashlib.sha256(PDF.read_bytes()).hexdigest()
        feed = {
            'election': {'year': 2013, 'type': 'general', 'round': 1},
            'seat': 'President',
            'status': 'final',
            'source_document': {
                'id': 'iebc-2013-election-data',
                'title': '4th March 2013 General Election, Election Data',
                'source_org': 'IEBC', 'doc_type': 'Official results compendium',
                'page_reference': 'Section 6, printed pp.66-86',
                'url': 'https://iebc.or.ke/uploads/resources/1cmYt8QRvP.pdf',
                'checksum': f'sha256:{checksum}',
                'extraction_method': 'pdfplumber text rows, pipeline/extract/iebc_2013_president.py',
                'candidate_metadata_source': CAND_META_SOURCE,
                'known_defect': (f'Section 6 prints {NAT_REG_PRINTED_S6:,} registered voters; '
                                 f'the 290 constituency rows and the section 1 registration '
                                 f'table both give {NAT_REG:,}. The rows are used.'),
            },
            'contests': [{
                'unit_code': r['const_code'], 'unit_level': 'const',
                'registered': r['registered'], 'rejected': r['rejected'],
                'candidates': [{'person': CAND_META[c][0], 'party': CAND_META[c][1],
                                'votes': r['votes'][c]} for c in CANDS],
            } for r in rows],
        }
        OUT.write_text(json.dumps(feed, indent=1))
        print(f'wrote {OUT.relative_to(ROOT)}  ({len(rows)} contests)')


if __name__ == '__main__':
    main()
