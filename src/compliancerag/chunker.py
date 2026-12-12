"""Structure-aware chunker: splits regulations into Articles / Sections / Annexes."""
import json
import re
import sys
from collections import Counter
from pathlib import Path

import pymupdf

RAW = Path("data/raw")
OUT = Path("data/processed")


# 1. Reading and cleaning 

def is_noise_eu(line):
    # Every EUR-Lex page starts with a running header like "02024R1689 — EN — ..."
    return line.startswith("02024R1689")


def is_noise_dpdp(line):
    return (
        line.isdigit()                                          # lone page numbers
        or line.startswith("THE GAZETTE OF INDIA")              # running header
        or line.startswith("[PART II")                          # running header
        or re.match(r"^SEC\.\s*\d+\s*\]", line) is not None     # running header
    )


def read_lines(pdf_name, is_noise):
    """Return [(page_number, line), ...] with blank and noise lines removed."""
    doc = pymupdf.open(RAW / pdf_name)
    lines = []
    for page_index, page in enumerate(doc):
        for raw in page.get_text().splitlines():
            line = raw.strip()
            if line and not is_noise(line):
                lines.append((page_index + 1, line))
    return lines


# 2. Per-document settings 

EU_CFG = {
    "reg_id": "eu_ai_act",
    "regulation": "EU AI Act",
    "unit_name": "Article",
    "unit_re": r"^Article (?P<num>\d+)(?P<suffix>[a-z]?)$",
    "title_next_line": True,     # "Article 10" is followed by its title
    "chapter_re": r"^CHAPTER ([IVX]+)$",
    "section_re": r"^SECTION (\d+)$",
    "extra_re": r"^ANNEX ([IVX]+)$",
    "extra_name": "Annex",
}

DPDP_CFG = {
    "reg_id": "dpdp_act",
    "regulation": "DPDP Act 2023",
    "unit_name": "Section",
    "unit_re": r"^(?P<num>\d+)(?P<suffix>)\.\s",
    "title_next_line": False,    # the number and text share one line
    "chapter_re": r"^CHAPTER ([IVX]+)$",
    "section_re": None,
    "extra_re": r"^THE SCHEDULE",
    "extra_name": "Schedule",
}


#3. The chunker

def make_id(reg_id, label):
    return f"{reg_id}:" + re.sub(r"\s+", "-", label.lower())


def next_letter(suffix):
    """'' -> 'a', 'a' -> 'b', ..."""
    return "a" if suffix == "" else chr(ord(suffix) + 1)


def chunk_document(lines, cfg):
    chunks = []
    current = None         # the chunk we are currently filling
    last_num = 0           # number of the last unit we accepted
    last_suffix = ""       # its letter ("a" for Article 4a), if any
    chapter = None
    want_title = False
    state = "B"            # "B" = original text, "M" = amended text

    def new_chunk(label, kind, page, chap):
        return {
            "id": make_id(cfg["reg_id"], label),
            "regulation": cfg["regulation"],
            "kind": kind,
            "label": label,
            "title": "",
            "chapter": chap,
            "page": page,
            "amended": state == "M",
            "lines": [],
        }

    def flush():
        nonlocal current
        if current is None:
            return
        heading = current["label"]
        if current["title"]:
            heading += " — " + current["title"]
        current["text"] = heading + "\n" + "\n".join(current.pop("lines"))
        chunks.append(current)
        current = None

    for page, line in lines:
        # 0) EUR-Lex amendment markers: remember the state, drop the line
        if re.match(r"^▼[BM]\d*$", line):
            state = "B" if line == "▼B" else "M"
            continue

        # a) the line right after "Article N" is that article's title
        if want_title:
            current["title"] = line
            want_title = False
            continue

        # b) chapter / section headings close the current chunk
        m = re.match(cfg["chapter_re"], line)
        if m:
            flush()
            chapter = "CHAPTER " + m.group(1)
            continue
        if cfg["section_re"] and re.match(cfg["section_re"], line):
            flush()
            continue

        # c) an annex / schedule starts a new chunk
        m = re.match(cfg["extra_re"], line)
        if m:
            flush()
            label = cfg["extra_name"] + (" " + m.group(1) if m.groups() else "")
            current = new_chunk(label, cfg["extra_name"].lower(), page, None)
            continue

        # d) a numbered unit, but ONLY if it is the one we expect next:
        #    either the next number (5 after 4) or the next letter (4a after 4)
        m = re.match(cfg["unit_re"], line)
        if m:
            num = int(m.group("num"))
            suffix = m.group("suffix")
            is_next_number = suffix == "" and num == last_num + 1
            is_next_letter = (
                suffix != "" and num == last_num and suffix == next_letter(last_suffix)
            )
            if is_next_number or is_next_letter:
                flush()
                label = f"{cfg['unit_name']} {num}{suffix}"
                current = new_chunk(label, cfg["unit_name"].lower(), page, chapter)
                last_num, last_suffix = num, suffix
                if cfg["title_next_line"]:
                    want_title = True
                else:
                    current["lines"].append(line)
                continue

        # e) ordinary text belongs to the open chunk (front matter is dropped)
        if current is not None:
            if state == "M":
                current["amended"] = True
            current["lines"].append(line)

    flush()
    return chunks


# 4. Report and run

def report(chunks):
    for reg in sorted({c["regulation"] for c in chunks}):
        mine = [c for c in chunks if c["regulation"] == reg]
        print(f"\n=== {reg}: {len(mine)} chunks ===")
        print("by kind:", dict(Counter(c["kind"] for c in mine)))
        print("amended chunks:", sum(c["amended"] for c in mine))
        print("first:", mine[0]["label"], "| last:", mine[-1]["label"])
        print("longest chunks (characters):")
        for c in sorted(mine, key=lambda c: len(c["text"]), reverse=True)[:5]:
            print(f"  {c['label']}: {len(c['text'])}")
        print("shortest chunks (characters):")
        for c in sorted(mine, key=lambda c: len(c["text"]))[:3]:
            print(f"  {c['label']}: {len(c['text'])}")


def show(chunks, chunk_id, n=700):
    chunk = next((c for c in chunks if c["id"] == chunk_id), None)
    print(f"\n--- SAMPLE: {chunk_id} (first {n} chars) ---")
    print(chunk["text"][:n] if chunk else "NOT FOUND")


def main():
    sys.stdout.reconfigure(encoding="utf-8")   # legal text has symbols Windows may choke on
    OUT.mkdir(parents=True, exist_ok=True)

    chunks = []
    chunks += chunk_document(read_lines("eu_ai_act.pdf", is_noise_eu), EU_CFG)
    chunks += chunk_document(read_lines("dpdp_act.pdf", is_noise_dpdp), DPDP_CFG)

    (OUT / "chunks.json").write_text(
        json.dumps(chunks, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    report(chunks)
    show(chunks, "eu_ai_act:article-10")
    show(chunks, "dpdp_act:section-4")
    show(chunks, "eu_ai_act:article-4a")


if __name__ == "__main__":
    main()