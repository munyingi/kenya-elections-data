"""The 2017 non-presidential races: governor, senator, woman rep, MP.

    python3 pipeline/extract/iebc_2017_seats.py [--only NAME] [--write]

Source: IEBC "Data Report of 2017 Elections", sections 5.3-5.6.

These tables are far kinder than the 2013 compendium. Every row is
self-contained, the unit carries an explicit numeric code, and, most usefully, there is a PARTY ABBRV column, so party identity is read straight off the page
instead of being reconstructed from a spelled-out name. The whole canonicalisation
problem that dominated the 2013 extraction simply does not arise here.

Two facts about 2017 that the data must not smooth over:

  * There was **no election in Kitutu Chache South** on 8 August, a candidate
    died, so the National Assembly result covers 289 of 290 constituencies.
    IEBC's own Table 6 totals 289 for the same reason.
  * These tables publish votes only: no registered-voter and no rejected-ballot
    column, so turnout is unknown and is left null rather than borrowed from the
    presidential register.

Each section is checked against the document's own elected-per-party summary
(Tables 4-7), which is an end-to-end test: a misread vote, a dropped candidate
or a mis-assigned unit would all move one of those counts.
"""
import json, re, sys, hashlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PDF  = ROOT / 'raw' / 'iebc-2017-data-report.pdf'

NUM = re.compile(r'^[\d,]+$')
# An abbreviation as printed: all caps, no spaces, may carry a hyphen or dot.
ABBR = re.compile(r'^[A-Z][A-Z0-9.\-]{0,14}$')

# Column headings repeat on every page. They must never reach the record
# builder: "ABBRV" sitting in the abbreviation column was being buffered as a
# party and then handed to the first real row on that page.
HEADER = {'COUNTY','CODE','NAME','SURNAME','OTHER','NAMES','CONSTITUENCY','PARTY',
          'POLITICAL','ABBRV','VOTES','GARNERED','NO','NO.','RUNNING','MATE'}

# Section 4.0: "There was no contest for the Kikuyu Constituency for the
# position of Member of National Assembly, Anthony Kimani Ichungwa of Jubilee
# Party was gazetted." A single candidate stood, so no ballot was held and the
# results table has no row, but a member WAS returned, and IEBC's Table 6
# counts the seat. Dropping it would show Kikuyu as a gap when it is nothing of
# the kind; inventing a vote count would be worse. It is carried with its real
# winner and zero votes, flagged unopposed.
GAZETTED = {
  'Member of Parliament': [
    {'unit': 120, 'person': 'Anthony Kimani Ichungwa', 'party': 'JP', 'votes': 0,
     'unopposed': True}],
}

SECTIONS = {
 'Governor': {
   'pages': range(154, 166), 'seat': 2, 'level': 'county', 'expect': 47,
   'col': {'no':(0,50),'surname':(50,120),'other':(120,192),'rm1':(192,264),
           'rm2':(264,356),'unit':(356,400),'uname':(400,466),'pcode':(466,506),
           'pname':(506,665),'abbr':(665,712),'votes':(712,999)},
   # Table 5
   'summary': {'FORD-KENYA':2,'IND':2,'JP':25,'KANU':1,'MCCP':1,'NARC':1,'ODM':13,'WDM-K':2}},
 'Senator': {
   'pages': range(141, 154), 'seat': 3, 'level': 'county', 'expect': 47,
   'col': {'no':(0,45),'surname':(45,128),'other':(128,232),'unit':(232,278),
           'uname':(278,355),'pcode':(355,405),'pname':(405,590),
           'abbr':(590,665),'votes':(665,999)},
   # Table 4
   'summary': {'ANC':2,'CCU':1,'FORD-KENYA':1,'IND':1,'JP':24,'KANU':2,'ODM':13,'PDR':1,'WDM-K':2}},
 'Woman Representative': {
   'pages': range(128, 141), 'seat': 4, 'level': 'county', 'expect': 47,
   'col': {'no':(0,78),'surname':(78,155),'other':(155,253),'unit':(253,300),
           'uname':(300,368),'pcode':(368,406),'pname':(406,568),
           'abbr':(568,635),'votes':(635,999)},
   # Table 7
   'summary': {'ANC':1,'EFP':1,'FORD-KENYA':1,'IND':1,'JP':25,'KANU':2,'MCCP':1,
               'ODM':11,'PDR':1,'WDM-K':3}},
 'Member of Parliament': {
   'pages': range(26, 128), 'seat': 5, 'level': 'const', 'expect': 289,
   'col': {'ccode':(0,80),'cname':(80,148),'unit':(148,215),'uname':(215,292),
           'surname':(292,370),'other':(370,505),'pcode':(505,540),
           'pname':(540,640),'abbr':(640,690),'votes':(690,999)},
   # Table 6, totals 289, not 290: no poll in Kitutu Chache South.
   'summary': {'ANC':12,'CCM':2,'CCU':1,'DP':1,'EFP':4,'FORD-KENYA':10,'FAP':1,'IND':13,
               'JP':140,'KANU':8,'KNC':2,'KPP':2,'MCCP':3,'MUUNGANO':1,'NAPK':1,'ND':1,
               'ODM':62,'PDR':3,'PNU':1,'PDP':2,'WDM-K':19}},
}


# The report abbreviates two parties differently from the other tables.
# Same party, one spelling, otherwise Wiper and Ford-Kenya would appear twice.
ABBR_ALIAS = {'WDM-K': 'WDM', 'FORD-KENYA': 'FORD-K'}


def band(w, col):
    for k, (lo, hi) in col.items():
        if lo <= w['x0'] < hi:
            return k
    return None


def lines_of(page, col):
    rows = {}
    for w in page.extract_words():
        rows.setdefault(round(w['top'] / 3), []).append(w)
    out = []
    for k in sorted(rows):
        ws = sorted(rows[k], key=lambda w: w['x0'])
        top = min(w['top'] for w in ws)
        votes = None
        if ws and NUM.match(ws[-1]['text']) and ws[-1]['x0'] >= col['votes'][0] - 45:
            votes = int(ws.pop()['text'].replace(',', ''))
        # The abbreviation column has no fixed left edge, a long abbreviation
        # such as FORD-KENYA starts measurably further left than JP, and a band
        # tight enough to exclude the party name also loses it. So it is taken
        # from the right, like the vote figure: rightmost remaining token, if it
        # looks like an abbreviation and sits past the party-name column.
        abbr_tok = None
        amin = col.get('abbr', (0, 0))[0] - 40
        if ws and ABBR.match(ws[-1]['text']) and ws[-1]['x0'] >= amin:
            abbr_tok = ws.pop()['text']
        cols = {}
        for w in ws:
            b = band(w, col)
            if b in (None, 'votes'):
                continue
            bucket = cols.setdefault(b, [])
            if bucket and w['x0'] - bucket[-1][1] < 1.5:      # letter-spacing
                bucket[-1] = (bucket[-1][0] + w['text'], w['x1'])
            else:
                bucket.append((w['text'], w['x1']))
        line = {k2: ' '.join(t for t, _ in v) for k2, v in cols.items()}
        if abbr_tok is not None:
            line['abbr'] = abbr_tok
        line['_votes'] = votes
        line['_top'] = top
        out.append(line)
    return out


def extract(cfg):
    """Read the rows of one section.

    A name too long for its cell wraps onto extra lines. In these tables the cells are top-aligned, so the extra lines
    sit below their own row, and a wrapped line is given to the row above it on the same page. (Giving every wrapped
    line to the row below put "MIGUDO", the last name of Siaya candidate Winja, in front of Kisumu's governor-elect.)
    Only wrapped lines at the top of a page, before any row, go to the row below.
    """
    import pdfplumber
    col = cfg['col']
    recs, pend, awaiting = [], {}, None
    with pdfplumber.open(PDF) as pdf:
        for pi in cfg['pages']:
            last, last_top, waiting = None, None, []   # waiting: wrapped lines not yet given to a row

            def settle(row_top):
                """Give each waiting wrapped line to the nearer row: the last row, or the row at row_top."""
                ahead = []
                for c in waiting:
                    if last is not None:
                        if c['oth']: last['oth'].append(c['oth'])
                        frag = c['sur'].replace(' ', '')
                        if c['sur'] and len(frag) <= 3 and last['sur'] and all(len(t) <= 2 for t in c['sur'].split()):
                            # the end of a long surname, letter-spaced onto the next line ("LONYANG'AP" / "U O")
                            last['sur'][-1] += frag
                        elif c['sur']:
                            last['sur'].append(c['sur'])
                    else:
                        ahead.append(c)
                waiting.clear()
                return ahead

            for L in lines_of(pdf.pages[pi], col):
                votes = L.pop('_votes')
                top = L.pop('_top')
                words = {t for v in L.values() if isinstance(v, str) for t in v.upper().split()}
                if words and words <= HEADER:
                    pend = {}
                    waiting.clear()
                    continue
                text = ' '.join(v for v in L.values() if isinstance(v, str))
                if re.search(r'\bPage\b|\b\d+ of \d+\b', text):     # the page footer
                    continue
                unit = (L.get('unit') or '').strip()
                abbr = (L.get('abbr') or '').strip()
                sur  = (L.get('surname') or '').strip()
                oth  = (L.get('other') or '').strip()

                def new_row(u, party, v):
                    ahead = settle(top)
                    r = {'unit': u, 'oth': [c['oth'] for c in ahead if c['oth']] + ([oth] if oth else []),
                         'sur': [c['sur'] for c in ahead if c['sur']] + ([sur] if sur else []), 'party': party, 'votes': v}
                    return r

                # A complete row whose vote figure sits on the NEXT line. Homa
                # Bay's ODM woman-rep candidate (476,875) is one: skipping the
                # row and orphaning the number left the county with a single
                # candidate and the wrong winner.
                if re.fullmatch(r'\d{1,3}', unit) and votes is None and (sur or oth) and abbr:
                    awaiting = new_row(int(unit), abbr, None)
                    last, last_top = awaiting, top
                    pend = {}
                    continue
                if votes is not None and awaiting is not None and not unit and not abbr:
                    awaiting['votes'] = votes
                    recs.append(awaiting)
                    awaiting = None
                    continue

                if not re.fullmatch(r'[\dA-Z]{1,4}', unit) or votes is None:
                    # Continuation line. An abbreviation that ends in a hyphen
                    # is cut in half by the line break, "FORD-" here, "KENYA"
                    # on the next line, so finish the previous row rather than
                    # leaving a party nothing can match.
                    if abbr and recs and recs[-1]['party'] and recs[-1]['party'].endswith('-'):
                        recs[-1]['party'] += abbr
                    elif abbr and not votes:
                        pend['abbr'] = abbr
                    if sur or oth:
                        waiting.append({'top': top, 'sur': sur, 'oth': oth})
                    continue
                if not unit.isdigit():
                    pend = {}
                    waiting.clear()
                    continue
                r = new_row(int(unit), abbr or pend.get('abbr', '') or None, votes)
                recs.append(r)
                last, last_top = r, top
                pend = {}
            settle(None)
    for r in recs:
        r['person'] = re.sub(r'\s+', ' ', ' '.join(r.pop('oth') + r.pop('sur'))).strip()
    return recs


def run(label, cfg, write):
    recs = extract(cfg)
    for g in GAZETTED.get(label, []):
        if g['unit'] not in {r['unit'] for r in recs}:
            recs.append(dict(g))
    units = sorted({r['unit'] for r in recs})
    problems = []
    print(f'\n=== {label} ===')
    print(f'  candidate rows : {len(recs):,}')
    print(f'  units          : {len(units)}   expected {cfg["expect"]}')
    if len(units) != cfg['expect']:
        miss = [u for u in range(1, (291 if cfg['level']=='const' else 48)) if u not in units]
        problems.append(f'{len(units)} units, expected {cfg["expect"]}; missing {miss[:10]}')

    noparty = [r for r in recs if not r['party']]
    if noparty:
        print(f'  {len(noparty)} row(s) with no party abbreviation')

    winners = {}
    for u in units:
        w = max((r for r in recs if r['unit'] == u), key=lambda r: r['votes'])
        winners[w['party']] = winners.get(w['party'], 0) + 1

    exp = cfg['summary']
    diffs = [(p, winners.get(p, 0), n) for p, n in exp.items() if winners.get(p, 0) != n]
    extra = {p: n for p, n in winners.items() if p not in exp}
    if diffs or extra:
        print(f'  seats per party DIFFER from the IEBC summary:')
        for p, got, want in diffs:
            print(f'     {p:<8} ours {got:>3}   summary {want:>3}')
        if extra:
            print(f'     winners in parties absent from the summary: {extra}')
        problems.append(f'{len(diffs)+len(extra)} party seat count(s) disagree')
    else:
        print(f'  seats per party agree with the IEBC summary for all '
              f'{len(exp)} parties ({sum(exp.values())} seats)')

    print(f'  total votes    : {sum(r["votes"] for r in recs):,}')
    if problems:
        print(f'  FAILED, {len(problems)} problem(s):')
        for p in problems[:6]:
            print('   -', p)
        return None
    return recs


def main():
    only = None
    if '--only' in sys.argv:
        only = sys.argv[sys.argv.index('--only') + 1]
    write = '--write' in sys.argv
    results = {}
    ok = True
    for label, cfg in SECTIONS.items():
        if only and only.lower() not in label.lower():
            continue
        r = run(label, cfg, write)
        if r is None:
            ok = False
        else:
            results[label] = (r, cfg)
    if not ok:
        sys.exit(1)

    if write:
        checksum = hashlib.sha256(PDF.read_bytes()).hexdigest()
        for label, (recs, cfg) in results.items():
            by = {}
            for r in recs:
                by.setdefault(r['unit'], []).append(r)
            feed = {
                'election': {'year': 2017, 'type': 'general', 'round': 1},
                'seat': label, 'status': 'final',
                'registered_not_published': True,
                'source_document': {
                    'id': 'iebc-2017-data-report',
                    'title': 'IEBC Data Report of 2017 Elections',
                    'source_org': 'IEBC', 'doc_type': 'Official results compendium',
                    'page_reference': f'Section for {label}',
                    'url': 'https://www.iebc.or.ke/uploads/resources/siEABKREDq.pdf',
                    'checksum': f'sha256:{checksum}',
                    'extraction_method': 'pdfplumber column bands, pipeline/extract/iebc_2017_seats.py',
                    'known_limitation': ('Votes only, no registered-voter or rejected-ballot '
                                         'column exists for this race, so turnout is unknown.'),
                },
                'contests': [{
                    'unit_code': u, 'unit_level': cfg['level'], 'rejected': 0,
                    'unopposed': True if any(r.get('unopposed') for r in rows) else None,
                    'candidates': [{'person': r['person'],
                                    'party': ABBR_ALIAS.get(r['party'], r['party']),
                                    'votes': r['votes']} for r in rows],
                } for u, rows in sorted(by.items())],
            }
            slug = label.lower().replace(' ', '-')
            out = ROOT / 'data' / 'bronze' / f'feed-2017-{slug}.json'
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(json.dumps(feed, indent=1))
            print(f'wrote {out.relative_to(ROOT)}  ({len(feed["contests"])} units)')


if __name__ == '__main__':
    main()
