"""Sanity checks on data/processed/chunks.json."""
import json
import re
import sys
from pathlib import Path
import unicodedata
from collections import Counter

sys.stdout.reconfigure(encoding="utf-8")
chunks = json.loads(Path("data/processed/chunks.json").read_text(encoding="utf-8"))

print("1) Lettered article headings hiding inside other chunks:")
for c in chunks:
    for line in c["text"].splitlines():
        if re.match(r"^Article \d+[a-z]$", line.strip()):
            print(f"   inside {c['label']}: {line.strip()}")

print("\n2) Lines starting with 'THE SCHEDULE' anywhere in DPDP:")
for c in chunks:
    if c["regulation"] == "DPDP Act 2023":
        for line in c["text"].splitlines():
            if line.strip().upper().startswith("THE SCHEDULE"):
                print(f"   inside {c['label']}: {line.strip()}")

print("\n3) End of DPDP Section 44:")
sec44 = next(c for c in chunks if c["id"] == "dpdp_act:section-44")
print(sec44["text"][-600:])

print("\n4) Articles whose first body line does not look like a paragraph start:")
for c in chunks:
    if c["kind"] == "article":
        body = c["text"].split("\n")[1:]
        first = body[0].strip() if body else ""
        if not re.match(r"^(\d+\.|\()", first):
            print(f"   {c['label']}: title='{c['title']}' | first line='{first[:60]}'")

print("\n5) Unusual (non-ASCII) characters in all chunk text:")
counter = Counter(ch for c in chunks for ch in c["text"] if ord(ch) > 127)
for ch, n in counter.most_common(15):
    print(f"   {n:6d}  U+{ord(ch):04X}  {unicodedata.name(ch, '?')}")

print("\n6) Where do leftover markers / Devanagari characters sit?")
for c in chunks:
    for line in c["text"].splitlines():
        if "\u25bc" in line or re.search(r"[\u0900-\u097F]", line):
            print(f"   {c['label']}: {line.strip()[:100]!r}")