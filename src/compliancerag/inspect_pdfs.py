import re
from pathlib import Path

import pymupdf  # this is PyMuPDF

RAW = Path("data/raw")


def show_first_pages(pdf_name, pages=(0, 1, 2)):
    """Print the start of a few pages so we can see what the text looks like."""
    doc = pymupdf.open(RAW / pdf_name)
    print(f"\n===== {pdf_name} | {len(doc)} pages =====")
    for p in pages:
        print(f"\n--- page {p + 1} ---")
        print(doc[p].get_text()[:500])


def find_lines(pdf_name, pattern, limit=15):
    """Print lines that match a pattern, with their page numbers."""
    doc = pymupdf.open(RAW / pdf_name)
    hits = 0
    print(f"\n##### {pdf_name} | pattern: {pattern}")
    for i, page in enumerate(doc):
        for line in page.get_text().splitlines():
            if re.match(pattern, line.strip()):
                hits += 1
                if hits <= limit:
                    print(f"page {i + 1}: {line.strip()}")
    print(f"TOTAL MATCHES: {hits}")


if __name__ == "__main__":
    for name in ["eu_ai_act.pdf", "nist_ai_rmf.pdf", "dpdp_act.pdf"]:
        show_first_pages(name)

    # Structure hunting
    find_lines("eu_ai_act.pdf", r"^Article \d+$")
    find_lines("eu_ai_act.pdf", r"^CHAPTER [IVX]+$")
    find_lines("eu_ai_act.pdf", r"^ANNEX [IVX]+$")
    find_lines("dpdp_act.pdf", r"^\d+\. ")
    find_lines("nist_ai_rmf.pdf", r"^(GOVERN|MAP|MEASURE|MANAGE) \d+\.\d+")