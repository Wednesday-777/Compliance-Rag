"""Structure-aware chunker: Articles / Annexes (EU) and Sections / Schedule items (DPDP)."""
import json
import re
import sys
from collections import Counter
from pathlib import Path

import pymupdf
from nist_chunker import nist_chunks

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
        or re.match(r"^\d+ of \d{4}\.$", line) is not None     # footnotes like "21 of 2000."
        or re.search(r"[\u0900-\u097F]", line) is not None      # Hindi registration number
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


def read_dpdp():
    """The DPDP Schedule is a table that PyMuPDF reads out of order. So on the
    last page we (1) read the table separately as rows, and (2) give the normal
    chunker only the text ABOVE the table."""
    doc = pymupdf.open(RAW / "dpdp_act.pdf")
    last = len(doc) - 1
    lines, rows = [], []
    for page_index, page in enumerate(doc):
        clip = None
        if page_index == last:
            tables = page.find_tables().tables
            if tables:
                rows = tables[0].extract()
                clip = pymupdf.Rect(0, 0, page.rect.width, tables[0].bbox[1])
        for raw in page.get_text(clip=clip).splitlines():
            line = raw.strip()
            if line and not is_noise_dpdp(line):
                lines.append((page_index + 1, line))
    return lines, rows, last + 1


# 2. Per-document settings 

EU_CFG = {
    "reg_id": "eu_ai_act",
    "regulation": "EU AI Act",
    "unit_name": "Article",
    "unit_re": r"^Article (?P<num>\d+)(?P<suffix>[a-z]?)$",
    "title_next_line": True,          # "Article 10" is followed by its title
    "chapter_re": r"^CHAPTER ([IVX]+)$",
    "section_re": r"^SECTION (\d+)$",
    "extra_re": r"^ANNEX ([IVX]+)$",
    "extra_name": "Annex",
    "stop_re": None,
}

DPDP_CFG = {
    "reg_id": "dpdp_act",
    "regulation": "DPDP Act 2023",
    "unit_name": "Section",
    "unit_re": r"^(?P<num>\d+)(?P<suffix>)\.\s",
    "title_next_line": False,         # the number and text share one line
    "chapter_re": r"^CHAPTER ([IVX]+)$",
    "section_re": None,
    "extra_re": None,
    "extra_name": None,
    # The Schedule heading ends the Act's body; the table is handled separately.
    "stop_re": r"^(THE\s+SCHEDULE|\[See section)",
}


# 3. The chunker 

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
    want_title = 0         # 0 = no, 1 = next line is the title, 2 = maybe a wrapped 2nd title line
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
        text = heading + "\n" + "\n".join(current.pop("lines"))
        # a soft hyphen at a line end means "this word was split": glue it back together
        current["text"] = text.replace("\u00ad\n", "").replace("\u00ad", "")
        chunks.append(current)
        current = None

    for page, line in lines:
        # EUR-Lex amendment markers: remember the state, drop the line
        if re.match(r"^▼[BM]\d*(\s*_+)?$", line):
            state = "B" if line == "▼B" else "M"
            if current is not None and line.endswith("_"):
                current["amended"] = True
            continue
        # end of the Act's body (DPDP: the Schedule table is read separately)
        if cfg["stop_re"] and re.match(cfg["stop_re"], line):
            break

        # the line right after "Article N" is that article's title
        if want_title == 1:
            current["title"] = line
            want_title = 2
            continue
        if want_title == 2:
            # a wrapped title continues on the next line(s): the line starts in
            # lowercase, or is a short capitalised fragment such as "Board"
            looks_wrapped = re.match(r"^[a-z]", line) or (
                len(line.split()) <= 2 and not re.match(r"^(\d|\()", line)
            )
            if looks_wrapped:
                current["title"] += " " + line
                continue
            want_title = 0
            # otherwise fall through and treat this line normally

        # chapter / section headings close the current chunk
        m = re.match(cfg["chapter_re"], line)
        if m:
            flush()
            chapter = "CHAPTER " + m.group(1)
            continue
        if cfg["section_re"] and re.match(cfg["section_re"], line):
            flush()
            continue

        # an annex starts a new chunk
        if cfg["extra_re"]:
            m = re.match(cfg["extra_re"], line)
            if m:
                flush()
                label = cfg["extra_name"] + (" " + m.group(1) if m.groups() else "")
                current = new_chunk(label, cfg["extra_name"].lower(), page, None)
                continue

        # a numbered unit, but ONLY if it is the one we expect next:
        # either the next number (5 after 4) or the next letter (4a after 4)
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
                    want_title = 1
                else:
                    current["lines"].append(line)
                continue

        # ordinary text belongs to the open chunk (front matter is dropped)
        if current is not None:
            if state == "M":
                current["amended"] = True
            current["lines"].append(line)

    flush()
    return chunks


# 4. DPDP Schedule: one chunk per penalty item 

def parse_schedule(rows):
    """Turn table rows into items, merging wrapped continuation rows."""
    items = []
    for row in rows:
        cells = [(c or "").strip() for c in row]
        if len(cells) < 3:
            continue
        sl, breach, penalty = cells[:3]
        if re.match(r"^\d+\.$", sl):                 # a new item starts: "1.", "2.", ...
            items.append({"no": sl.rstrip("."), "breach": breach, "penalty": penalty})
        elif items:                                  # continuation row: empty first cell
            items[-1]["breach"] += " " + breach
            items[-1]["penalty"] += " " + penalty
        # header rows ("Sl. No.", "(1)") come before any item, so they are skipped
    for item in items:
        item["breach"] = " ".join(item["breach"].split())
        item["penalty"] = " ".join(item["penalty"].split())
    return items


def schedule_chunks(items, page):
    chunks = []
    for item in items:
        label = f"Schedule, Item {item['no']}"
        chunks.append({
            "id": f"dpdp_act:schedule-item-{item['no']}",
            "regulation": DPDP_CFG["regulation"],
            "kind": "schedule_item",
            "label": label,
            "title": "Penalty",
            "chapter": None,
            "page": page,
            "amended": False,
            "text": f"{label} — Penalty\nBreach: {item['breach']}\nPenalty: {item['penalty']}",
        })
    return chunks


# 5. Report and run 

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


def find(chunks, chunk_id):
    return next((c for c in chunks if c["id"] == chunk_id), None)


def show(chunks, chunk_id, n=700):
    chunk = find(chunks, chunk_id)
    print(f"\n--- SAMPLE: {chunk_id} (first {n} chars) ---")
    print(chunk["text"][:n] if chunk else "NOT FOUND")


def show_tail(chunks, chunk_id, n=300):
    chunk = find(chunks, chunk_id)
    print(f"\n--- TAIL: {chunk_id} (last {n} chars) ---")
    print(chunk["text"][-n:] if chunk else "NOT FOUND")


def main():
    sys.stdout.reconfigure(encoding="utf-8")   # legal text has symbols Windows may choke on
    OUT.mkdir(parents=True, exist_ok=True)

    chunks = []
    chunks += chunk_document(read_lines("eu_ai_act.pdf", is_noise_eu), EU_CFG)

    dpdp_lines, schedule_rows, last_page = read_dpdp()
    chunks += chunk_document(dpdp_lines, DPDP_CFG)
    chunks += schedule_chunks(parse_schedule(schedule_rows), last_page)
    nist, _, _ = nist_chunks()
    chunks += nist

    (OUT / "chunks.json").write_text(
        json.dumps(chunks, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    report(chunks)
    show(chunks, "eu_ai_act:article-4a", 300)
    show(chunks, "dpdp_act:schedule-item-1", 400)
    show(chunks, "dpdp_act:schedule-item-6", 500)
    show_tail(chunks, "dpdp_act:section-44", 300)
    show(chunks, "nist_ai_rmf:govern-1.2", 400)


if __name__ == "__main__":
    main()