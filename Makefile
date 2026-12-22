# Kenya elections data: the whole pipeline in four steps.
#   make sources    download the official PDFs into raw/ and verify their checksums
#   make extract    rebuild data/bronze/ from raw/ (needs the PDFs, pdftotext and tesseract)
#   make gold       rebuild data/gold/ from data/bronze/ (no PDFs needed)
#   make check      run every reconciliation check and the tests

PY ?= python3

.PHONY: all sources extract gold check
all: gold check

sources:
	$(PY) scripts/fetch_sources.py

extract:
	$(PY) pipeline/extract/iebc_2022_register.py
	$(PY) pipeline/extract/iebc_2022_form34c.py
	$(PY) pipeline/extract/iebc_2022_candidates.py
	$(PY) pipeline/extract/iebc_2022_gazette_winners.py
	$(PY) pipeline/extract/iebc_2017_form34c.py
	$(PY) pipeline/extract/iebc_2017_fresh_president.py --write
	$(PY) pipeline/extract/iebc_2017_seats.py --write
	$(PY) pipeline/extract/iebc_2013_president.py --write
	$(PY) pipeline/extract/iebc_2013_county_seats.py --write
	$(PY) pipeline/extract/iebc_2013_mp.py --write
	$(PY) pipeline/extract/iebc_2013_elected_mps.py
	$(PY) pipeline/extract/eck_1997_president.py
	$(PY) pipeline/extract/iebc_2017_mca.py
	$(PY) pipeline/extract/iebc_2013_mca_winners.py
	$(PY) pipeline/extract/gazette_mca_winners.py
	$(PY) pipeline/extract/iebc_2013_mca_results.py
	$(PY) pipeline/extract/iebc_2022_nominated.py
	$(PY) pipeline/extract/iebc_2026_register_status.py
	$(PY) pipeline/extract/iebc_2026_ecvr_phase1.py

gold:
	$(PY) pipeline/build.py

check:
	$(PY) pipeline/validate.py
	$(PY) -m pytest -q tests
