"""Build the search index: embed every passage and save the vectors."""
import json
import sys
from pathlib import Path

import numpy as np
from fastembed import TextEmbedding

PROCESSED = Path("data/processed")
MODEL_NAME = "BAAI/bge-small-en-v1.5"


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    passages = json.loads((PROCESSED / "passages.json").read_text(encoding="utf-8"))
    texts = [p["text"] for p in passages]

    print(f"Embedding {len(texts)} passages with {MODEL_NAME} "
          "(the first run downloads the model, about 130 MB)...")
    model = TextEmbedding(MODEL_NAME)
    vectors = np.array(list(model.embed(texts, batch_size=32)), dtype="float32")

    # Normalise every vector to length 1, so a dot product equals cosine similarity.
    vectors /= np.linalg.norm(vectors, axis=1, keepdims=True)

    np.save(PROCESSED / "vectors.npy", vectors)
    print("saved:", PROCESSED / "vectors.npy", "| shape:", vectors.shape)


if __name__ == "__main__":
    main()