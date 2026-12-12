"""Split article/section chunks into retrieval passages (paragraph-aware)."""
import json
import re
import sys
from pathlib import Path

PROCESSED = Path("data/processed")
MAX_CHARS = 1500   # about 350-400 tokens: comfortably inside the embedding model's limit

# A line that starts a numbered paragraph: "1.", "2.", "(1)", "(2)" - alone or followed by text
PARA_START = re.compile(r"^(\d+\.|\(\d+\))(\s|$)")


def split_units(body_lines):
    """Group lines into paragraph units. A new unit starts at each paragraph marker."""
    units, current = [], []
    for line in body_lines:
        if PARA_START.match(line) and current:
            units.append(current)
            current = []
        current.append(line)
    if current:
        units.append(current)
    return units


def size_of(lines):
    return sum(len(line) + 1 for line in lines)


def cut_oversized(unit, max_chars):
    """If one paragraph is longer than max_chars, cut it at line boundaries."""
    if size_of(unit) <= max_chars:
        return [unit]
    pieces, buf = [], []
    for line in unit:
        if buf and size_of(buf) + len(line) + 1 > max_chars:
            pieces.append(buf)
            buf = []
        buf.append(line)
    if buf:
        pieces.append(buf)
    return pieces


def pack(units, max_chars):
    """Greedily pack consecutive paragraphs into passages up to max_chars."""
    passages, current = [], []
    for unit in units:
        for piece in cut_oversized(unit, max_chars):
            if current and size_of(current) + size_of(piece) > max_chars:
                passages.append(current)
                current = []
            current.extend(piece)
    if current:
        passages.append(current)
    return passages


def make_passages(parent):
    body = parent["text"].split("\n")[1:]          # line 0 is the heading
    parts = pack(split_units(body), MAX_CHARS)
    n = len(parts)
    result = []
    for k, lines in enumerate(parts, start=1):
        header = f"{parent['regulation']} | {parent['label']}"
        if parent["title"]:
            header += f" — {parent['title']}"
        if n > 1:
            header += f" (part {k}/{n})"
        paras = [PARA_START.match(l).group(1).strip(".()") for l in lines if PARA_START.match(l)]
        result.append({
            "id": f"{parent['id']}#{k}",
            "parent_id": parent["id"],
            "regulation": parent["regulation"],
            "kind": parent["kind"],
            "label": parent["label"],
            "title": parent["title"],
            "chapter": parent["chapter"],
            "page": parent["page"],
            "amended": parent["amended"],
            "part": k,
            "n_parts": n,
            "paragraphs": paras,
            "text": header + "\n" + "\n".join(lines),
        })
    return result


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    parents = json.loads((PROCESSED / "chunks.json").read_text(encoding="utf-8"))

    passages = []
    for parent in parents:
        passages += make_passages(parent)

    (PROCESSED / "passages.json").write_text(
        json.dumps(passages, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    n_split = len({p["parent_id"] for p in passages if p["n_parts"] > 1})
    lengths = sorted(len(p["text"]) for p in passages)
    print(f"{len(parents)} parent chunks -> {len(passages)} passages "
          f"({n_split} parents were split)")
    print(f"passage length: min {lengths[0]}, median {lengths[len(lengths)//2]}, max {lengths[-1]}")

    print("\nParents split into the most passages:")
    counts = {}
    for p in passages:
        counts[p["parent_id"]] = p["n_parts"]
    for pid, n in sorted(counts.items(), key=lambda kv: kv[1], reverse=True)[:6]:
        print(f"  {pid}: {n} passages")

    print("\n--- Article 3, first 3 passages (start only) ---")
    for p in [x for x in passages if x["parent_id"] == "eu_ai_act:article-3"][:3]:
        print(f"[{p['id']}] paragraphs={p['paragraphs'][:6]} ...")
        print(p["text"][:260].replace("\n", " | "))
        print()

    print("--- Article 5, passage 1 (start only) ---")
    p5 = next(x for x in passages if x["id"] == "eu_ai_act:article-5#1")
    print(p5["text"][:500])


if __name__ == "__main__":
    main()