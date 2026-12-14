"""Retrieval: dense (embeddings), keyword (BM25) and hybrid (reciprocal rank fusion)."""
import json
import re
import sys
from pathlib import Path

import numpy as np
from fastembed import TextEmbedding
from rank_bm25 import BM25Okapi

PROCESSED = Path("data/processed")
MODEL_NAME = "BAAI/bge-small-en-v1.5"
# bge models work best when SEARCH QUERIES (not documents) start with this sentence
QUERY_PREFIX = "Represent this sentence for searching relevant passages: "
RRF_K = 60          # the standard constant in reciprocal rank fusion
DEPTH = 50          # how many results from each ranking go into the fusion


def tokenize(text):
    return re.findall(r"[a-z0-9]+", text.lower())


class Retriever:
    def __init__(self):
        self.passages = json.loads((PROCESSED / "passages.json").read_text(encoding="utf-8"))
        self.vectors = np.load(PROCESSED / "vectors.npy")
        self.model = TextEmbedding(MODEL_NAME)
        self.bm25 = BM25Okapi([tokenize(p["text"]) for p in self.passages])

    # the three ways of ranking, each returning passage indices, best first

    def dense_ranking(self, query, allowed):
        q = np.array(list(self.model.embed([QUERY_PREFIX + query])), dtype="float32")[0]
        q /= np.linalg.norm(q)
        scores = self.vectors @ q
        return [i for i in np.argsort(-scores).tolist() if i in allowed]

    def bm25_ranking(self, query, allowed):
        scores = self.bm25.get_scores(tokenize(query))
        return [i for i in np.argsort(-scores).tolist() if i in allowed]

    def hybrid_ranking(self, query, allowed):
        fused = {}
        for ranking in (self.dense_ranking(query, allowed), self.bm25_ranking(query, allowed)):
            for rank, i in enumerate(ranking[:DEPTH]):
                fused[i] = fused.get(i, 0.0) + 1.0 / (RRF_K + rank + 1)
        return sorted(fused, key=fused.get, reverse=True)

    # the public method

    def search(self, query, k=5, mode="hybrid", regulation=None):
        """Return the top-k passages. `regulation` optionally limits the search to one law."""
        allowed = {i for i, p in enumerate(self.passages)
                   if regulation is None or p["regulation"] == regulation}
        ranking = {"dense": self.dense_ranking,
                   "bm25": self.bm25_ranking,
                   "hybrid": self.hybrid_ranking}[mode](query, allowed)
        return [self.passages[i] for i in ranking[:k]]


def short(p):
    part = f" part {p['part']}/{p['n_parts']}" if p["n_parts"] > 1 else ""
    return f"{p['regulation']} / {p['label']}{part}"


DEMO_QUERIES = [
    "penalty for failing to prevent a personal data breach",
    "social scoring of people by public authorities",
    "what must training data for high-risk AI systems look like",
    "how do I document legal and regulatory requirements for AI",
    "consent for children's personal data",
    "can a human stop the AI system",
]


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    queries = sys.argv[1:] or DEMO_QUERIES
    retriever = Retriever()
    for query in queries:
        print(f"\nQUERY: {query}")
        for mode in ("dense", "bm25", "hybrid"):
            hits = retriever.search(query, k=3, mode=mode)
            print(f"  {mode:6s} -> " + " | ".join(short(p) for p in hits))


if __name__ == "__main__":
    main()