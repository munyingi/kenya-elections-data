"""Download the official source documents into raw/ and verify each one against its SHA-256.

    python scripts/fetch_sources.py            # download what has a direct link, then verify everything
    python scripts/fetch_sources.py --check    # verify only

Documents from the Parliament of Kenya library, Kenya Law and the ACE network sit behind landing pages,
so they are listed with their page: open it, download the PDF, save it under the file name shown, and
run --check. A file whose checksum differs is reported, never used.
"""

from __future__ import annotations

import hashlib
import json
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REG = json.loads((ROOT / "sources" / "sources.json").read_text(encoding="utf-8"))


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    check_only = "--check" in sys.argv
    (ROOT / "raw").mkdir(exist_ok=True)
    bad = 0
    for d in REG["documents"]:
        path = ROOT / d["file"]
        if not path.exists() and d["download_url"] and not check_only:
            print(f"downloading {d['id']} ({d['bytes'] / 1e6:.1f} MB)")
            req = urllib.request.Request(d["download_url"], headers={"User-Agent": "kenya-elections-data/1.0"})
            with urllib.request.urlopen(req, timeout=120) as r, open(path, "wb") as f:
                f.write(r.read())
        if not path.exists():
            print(f"missing   {d['file']}  <- download from {d['landing_page']}")
            bad += 1
        elif sha256(path) != d["sha256"]:
            print(f"MISMATCH  {d['file']}  (expected sha256 {d['sha256'][:16]}...)")
            bad += 1
        else:
            print(f"ok        {d['file']}")
    print(f"\n{len(REG['documents']) - bad} of {len(REG['documents'])} documents present and verified.")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
