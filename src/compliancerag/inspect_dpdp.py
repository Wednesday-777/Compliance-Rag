import json
import sys
from pathlib import Path

import pymupdf

sys.stdout.reconfigure(encoding="utf-8")

# A) Does PyMuPDF see the Schedule as a table?
doc = pymupdf.open("data/raw/dpdp_act.pdf")
for page_index in range(len(doc) - 3, len(doc)):      # the last 3 pages
    page = doc[page_index]
    tables = page.find_tables().tables
    print(f"\n--- page {page_index + 1}: {len(tables)} table(s) ---")
    for t in tables:
        for row in t.extract():
            print(row)

# B) Do section headings leak into the END of the previous section?
chunks = json.loads(Path("data/processed/chunks.json").read_text(encoding="utf-8"))
for cid in ["dpdp_act:section-3", "dpdp_act:section-4"]:
    c = next(c for c in chunks if c["id"] == cid)
    print(f"\n--- end of {cid} ---")
    print(c["text"][-250:])