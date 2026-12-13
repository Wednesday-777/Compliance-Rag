import re
import sys

import pymupdf

sys.stdout.reconfigure(encoding="utf-8")
doc = pymupdf.open("data/raw/nist_ai_rmf.pdf")

# Raw lines of the first two Core pages; repr() makes invisible characters visible
for p in (26, 27):        # pages 27 and 28
    print(f"\n===== page {p + 1}: first 45 lines =====")
    for line in doc[p].get_text().splitlines()[:45]:
        print(repr(line))

# B) Which character ends a wrapped, hyphenated line?
print("\n===== lines ending in a hyphen-like character =====")
shown = 0
for page in doc:
    for line in page.get_text().splitlines():
        if line and line[-1] in "-\u2010\u2011\u00ad":
            print(repr(line[-30:]), "| last char:", hex(ord(line[-1])))
            shown += 1
            if shown >= 8:
                break
    if shown >= 8:
        break

# Category headings, "GOVERN 1: ..."
print("\n===== category headings =====")
cat = re.compile(r"^(GOVERN|MAP|MEASURE|MANAGE) \d+:")
for i, page in enumerate(doc):
    for line in page.get_text().splitlines():
        if cat.match(line.strip()):
            print(f"page {i + 1}: {line.strip()[:90]}")

# Section headings in the narrative part (skipping the table of contents)
print("\n===== numbered headings after page 8 =====")
head = re.compile(r"^(\d+(\.\d+)*|Appendix [A-D])\s+[A-Z]")
for i, page in enumerate(doc):
    if i < 8:
        continue
    for line in page.get_text().splitlines():
        if head.match(line.strip()) and len(line.strip()) < 90:
            print(f"page {i + 1}: {line.strip()}")

# Running headers and footers: first and last 3 lines of a few pages
for p in (10, 30, 40):
    lines = [l for l in doc[p].get_text().splitlines() if l.strip()]
    print(f"\n===== page {p + 1}: first 3 / last 3 lines =====")
    for l in lines[:3] + ["..."] + lines[-3:]:
        print(repr(l))