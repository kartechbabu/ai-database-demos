"""The RAG steps, kept separate from the page layout: retrieve, augment, generate.

build_index.py must have run first (it creates chroma_db/).
"""
import re
from pathlib import Path

import chromadb
import numpy as np
from chromadb.utils.embedding_functions import DefaultEmbeddingFunction

from common import ask_claude

HERE = Path(__file__).parent
# ChromaDB's built-in embedding model: all-MiniLM-L6-v2 in ONNX form. Small, free, runs on this
# computer, and needs no PyTorch, so the app also fits on Streamlit Community Cloud.
EMBED_MODEL = "all-MiniLM-L6-v2"

# With retrieval: answer ONLY from the passages, and cite them.
SYSTEM_RAG = """You answer questions about consumer tech products using ONLY the
numbered passages provided. Cite the passages you use like [1] or [2].
If the passages do not contain the answer, say "The guides don't say." and stop."""

# Without retrieval: the model answers from what it learned in training.
SYSTEM_PLAIN = "You answer questions about consumer tech products. Be brief."


def load_collection():
    """Open the index that build_index.py created."""
    client = chromadb.PersistentClient(path=str(HERE / "chroma_db"))
    if "product_guides" not in [c.name for c in client.list_collections()]:
        from build_index import main as build  # first run (for example, in the cloud): build it now
        build()
    return client.get_collection("product_guides", embedding_function=DefaultEmbeddingFunction())


def retrieve(collection, question, k):
    """Step 1, retrieve: the k chunks closest in meaning to the question."""
    found = collection.query(query_texts=[question], n_results=k)
    return [
        {"rank": i, "text": text, "source": meta["source"], "section": meta["section"], "distance": dist}
        for i, (text, meta, dist) in enumerate(
            zip(found["documents"][0], found["metadatas"][0], found["distances"][0]), start=1)
    ]


def build_prompt(question, passages):
    """Step 2, augment: number the passages and put them in front of the question."""
    context = "\n\n".join(f"[{p['rank']}] ({p['source']}, {p['section']})\n{p['text']}" for p in passages)
    return f"Passages:\n{context}\n\nQuestion: {question}"


def answer_with_rag(question, passages, api_key=None):
    """Step 3, generate: Claude writes the answer from those passages only."""
    return ask_claude(SYSTEM_RAG, build_prompt(question, passages), api_key=api_key)


def check_citations(answer, k):
    """Check the answer's [n] citations against the k passages sent. Returns (ok, message).

    The RAG counterpart of check_sql: it cannot prove the answer is true, but it catches a
    citation to a passage that was never sent, and an answer that cites nothing.
    """
    cited = sorted({int(n) for n in re.findall(r"\[(\d+)\]", answer)})
    if "guides don't say" in answer.lower() and not cited:
        return True, "No citations: the answer says the guides don't cover this."
    if not cited:
        return False, "The answer cites no passage, so nothing in it can be checked."
    unknown = [n for n in cited if not 1 <= n <= k]
    if unknown:
        return False, f"Cites passage(s) {unknown}, but only 1 to {k} were sent."
    return True, f"Cites passage(s) {cited}; all were among the {k} sent. Open them to check the claims."


def answer_without_rag(question, api_key=None):
    """For comparison: the same question with no passages at all."""
    return ask_claude(SYSTEM_PLAIN, question, api_key=api_key)


def all_chunks(collection):
    """Every chunk with its text, source, section and embedding (384 numbers)."""
    data = collection.get(include=["documents", "metadatas", "embeddings"])
    return data["ids"], data["documents"], data["metadatas"], np.array(data["embeddings"])


def map_2d(embeddings):
    """Squash 384 numbers per chunk down to 2 (principal component analysis) for a picture.

    Returns the 2-D points and a function that places any new embedding on the same map.
    """
    center = embeddings.mean(axis=0)
    _, _, components = np.linalg.svd(embeddings - center, full_matrices=False)
    axes = components[:2].T
    return (embeddings - center) @ axes, lambda vec: (np.asarray(vec) - center) @ axes
