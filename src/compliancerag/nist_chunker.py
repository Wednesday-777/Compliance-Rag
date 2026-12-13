"""NIST AI RMF 1.0: one chunk per subcategory, carrying its category as context."""
import re
import sys
from collections import Counter
from pathlib import Path

import pymupdf

RAW = Path("data/raw")

FUNCS = "GOVERN|MAP|MEASURE|MANAGE"
CATEGORY_RE = re.compile(rf"^({FUNCS}) (\d+):\s*(.*)$")           # "GOVERN 1:"
SUBCATEGORY_RE = re.compile(rf"^({FUNCS}) (\d+)\.(\d+):\s*(.*)$")  # "GOVERN 1.1: ..."

# The real framework has exactly this many subcategories per function.
EXPECTED = {"GOVERN": 19, "MAP": 18, "MEASURE": 22, "MANAGE": 13}


# 1. Reading and cleaning 

def is_noise_nist(line):
    return (
        line in ("NIST AI 100-1", "AI RMF 1.0", "Categories", "Subcategories",
                 "Continued on next page")
        or re.match(r"^Page \d+$", line) is not None
        or re.match(r"^Table \d+: Categories and subcategories for the \w+ function\.", line)
        is not None
    )


def read_nist():
    doc = pymupdf.open(RAW / "nist_ai_rmf.pdf")
    lines = []
    for page_index, page in enumerate(doc):
        for raw in page.get_text().splitlines():
            line = raw.strip()
            if line and not is_noise_nist(line):
                lines.append((page_index + 1, line))
    return lines


# 2. Joining hyphenated line wraps 

def build_vocab(lines):
    """Every word (or hyphenated compound) that appears unbroken somewhere in the PDF."""
    vocab = set()
    for _, line in lines:
        words = re.findall(r"[A-Za-z]+(?:-[A-Za-z]+)*", line)
        if line.endswith("-") and words:
            words = words[:-1]            # the last piece is a broken fragment: skip it
        vocab.update(w.lower() for w in words)
    return vocab


def join_lines(lines, vocab, uncertain):
    """Join wrapped lines into one string, repairing words split across lines."""
    if not lines:
        return ""
    text = lines[0]
    for line in lines[1:]:
        before = re.search(r"([A-Za-z]+)-$", text)
        after = re.match(r"([A-Za-z]+)", line)
        if before and after and line[:1].islower():
            a, b = before.group(1).lower(), after.group(1).lower()
            if f"{a}-{b}" in vocab:        # rule 1: a real compound
                text += line
            elif a + b in vocab:           # rule 2: a split word
                text = text[:-1] + line
            else:                          # rule 3: a guess, so log it
                keep_hyphen = len(a) >= 4 and len(b) >= 5 and a in vocab and b in vocab
                uncertain.append(f"{a}- + {b}  ->  {'kept hyphen' if keep_hyphen else 'joined'}")
                text = (text + line) if keep_hyphen else (text[:-1] + line)
        else:
            text += " " + line
    return text


# 3. Parsing the Core tables 

def parse_core(lines):
    categories = {}            # ("GOVERN", 1) -> {"page": n, "lines": [...]}
    subs = []                  # one dict per subcategory
    mode, closed, current_cat = None, False, None
    cat_open = False           # True while a category sentence has not yet ended with a period
    for page, line in lines:
        m = SUBCATEGORY_RE.match(line)
        if m:
            rest = m.group(4)
            subs.append({"func": m.group(1), "cat": int(m.group(2)),
                         "num": int(m.group(3)), "page": page, "lines": [rest]})
            mode, closed = "sub", rest.endswith(".")
            continue
        m = CATEGORY_RE.match(line)
        if m:
            current_cat = (m.group(1), int(m.group(2)))
            categories[current_cat] = {"page": page, "lines": [m.group(3)]}
            mode = "cat"
            cat_open = not line.endswith(".")
            continue
        if mode == "cat":
            categories[current_cat]["lines"].append(line)
            cat_open = not line.endswith(".")
        elif mode == "sub" and not closed:        # every subcategory ends with a period
            subs[-1]["lines"].append(line)
            closed = line.endswith(".")
        elif mode == "sub" and cat_open:
            # a category sentence that a page break cut in half continues here
            categories[current_cat]["lines"].append(line)
            cat_open = not line.endswith(".")
        # anything else (narrative text between the tables) is ignored
    return categories, subs


def nist_chunks():
    lines = read_nist()
    vocab = build_vocab(lines)
    uncertain = []
    categories, subs = parse_core(lines)

    cat_text = {
        key: join_lines([l for l in c["lines"] if l], vocab, uncertain)
        for key, c in categories.items()
    }

    chunks = []
    for s in subs:
        func, cat, num = s["func"], s["cat"], s["num"]
        label = f"{func} {cat}.{num}"
        outcome = join_lines([l for l in s["lines"] if l], vocab, uncertain)
        text = f"{label}\n{outcome}\nCategory {func} {cat}: {cat_text.get((func, cat), '')}"
        chunks.append({
            "id": "nist_ai_rmf:" + label.lower().replace(" ", "-"),
            "regulation": "NIST AI RMF 1.0",
            "kind": "subcategory",
            "label": label,
            "title": "",
            "chapter": f"{func} function",
            "page": s["page"],
            "amended": False,
            "text": text,
        })
    return chunks, uncertain, cat_text


# 4. Standalone report 

def main():
    sys.stdout.reconfigure(encoding="utf-8")
    chunks, uncertain, cat_text = nist_chunks()

    counts = Counter(c["label"].split()[0] for c in chunks)
    print("subcategories per function:", dict(counts))
    print("expected:                  ", EXPECTED)
    print(f"categories found: {len(cat_text)} (expected 19)")

    print("\nCATEGORY TEXTS")
    for (func, num), text in cat_text.items():
        print(f"  {func} {num}: {text}")

    print("\nCATEGORIES NOT ENDING WITH A PERIOD:")
    for (func, num), text in cat_text.items():
        if not text.endswith("."):
            print(f"  {func} {num}: ...{text[-60:]}")

    print("\nSUSPICIOUS SUBCATEGORIES (no final period, or very short / very long):")
    for c in chunks:
        outcome = c["text"].split("\n")[1]
        if not outcome.endswith(".") or len(outcome) < 40 or len(outcome) > 350:
            print(f"  {c['label']}: {outcome[:120]!r}")

    print(f"\nUNCERTAIN HYPHEN JOINS ({len(uncertain)}):")
    for u in uncertain:
        print("  ", u)

    for cid in ("nist_ai_rmf:govern-4.1", "nist_ai_rmf:govern-4.2", "nist_ai_rmf:govern-1.5"):
        chunk = next(c for c in chunks if c["id"] == cid)
        print(f"\n--- {cid} (page {chunk['page']}) ---")
        print(chunk["text"])

   

if __name__ == "__main__":
    main()