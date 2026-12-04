"""The RAG steps, kept separate from the page layout: retrieve, augment, generate.

build_index.py must have run first (it creates chroma_db/).
"""
import re
from pathlib import Path

import chromadb
import numpy as np
from chromadb.utils.embedding_functions import DefaultEmbeddingFunction

from build_index import COLLECTION, INDEX_DIR, index_contents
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
    """Open the index that build_index.py created; rebuild it if it is missing or incomplete.

    An index is trusted only if it holds exactly the chunks documents/ produces now
    (same count, same fingerprint). A build that stopped halfway, or documents that
    changed since, both lead to a fresh build.
    """
    client = chromadb.PersistentClient(path=str(INDEX_DIR))
    ids, _, _, fingerprint = index_contents()
    if COLLECTION in [c.name for c in client.list_collections()]:
        found = client.get_collection(COLLECTION, embedding_function=DefaultEmbeddingFunction())
        if found.count() == len(ids) and (found.metadata or {}).get("fingerprint") == fingerprint:
            return found
    from build_index import main as build  # first run (for example, in the cloud), or a broken index
    build()
    return client.get_collection(COLLECTION, embedding_function=DefaultEmbeddingFunction())


def index_version(collection):
    """The fingerprint of the documents in the index: a cache key that changes when they do."""
    return (collection.metadata or {}).get("fingerprint", "")


def retrieve(collection, question, k):
    """Step 1, retrieve: the k chunks closest in meaning to the question."""
    found = collection.query(query_texts=[question], n_results=k)
    return [
        {"rank": i, "chunk_id": chunk_id, "text": text, "source": meta["source"], "section": meta["section"],
         "distance": dist}
        for i, (chunk_id, text, meta, dist) in enumerate(
            zip(found["ids"][0], found["documents"][0], found["metadatas"][0], found["distances"][0]), start=1)
    ]


def build_prompt(question, passages):
    """Step 2, augment: number the passages and put them in front of the question."""
    context = "\n\n".join(f"[{p['rank']}] ({p['source']}, {p['section']})\n{p['text']}" for p in passages)
    return f"Passages:\n{context}\n\nQuestion: {question}"


def answer_with_rag(question, passages, api_key=None):
    """Step 3, generate: Claude writes the answer from those passages only.
    Returns (answer, None) or (None, problem)."""
    return ask_claude(SYSTEM_RAG, build_prompt(question, passages), api_key=api_key)


# Brackets may hold one number or several: [2], [1, 3], [1-3].
CITATION = re.compile(r"\[(\d+(?:\s*[,\u2013-]\s*\d+)*)\]")
ABSTAIN = "the guides don't say"


def says_only_silent(answer):
    """True if the whole answer is the abstention "The guides don't say." (give or take
    bold, quotes and the final full stop), with nothing else claimed after it."""
    text = answer.lower().replace("\u2019", "'")  # models often write a curly apostrophe
    text = re.sub(r"[*_\"`\s]+", " ", text).strip(" .!")
    return text in (ABSTAIN, ABSTAIN.removeprefix("the "))


def check_citations(answer, k):
    """Check the answer's [n] citations against the k passages sent. Returns (ok, message).

    The RAG counterpart of check_sql: it cannot tell whether a claim matches its passage.
    It only catches a citation number that was never sent, a malformed one, and an answer
    that cites nothing. Each number is checked against k BEFORE a range is expanded, so
    a range such as [1-999999999] costs nothing.
    """
    cited, unknown = set(), []
    for group in CITATION.findall(answer):
        for part in re.split(r"\s*,\s*", group):
            ends = re.split(r"\s*[\u2013-]\s*", part)
            # More than 3 digits can never be a passage number (k is at most 8).
            if len(ends) > 2 or any(len(n) > 3 for n in ends):
                return False, f"Cites [{part[:20]}], which is not a usable passage number or range."
            first, last = int(ends[0]), int(ends[-1])
            if first > last:
                return False, f"Cites the range [{part}], which counts backwards, so it cannot be checked."
            bad = [n for n in (first, last) if not 1 <= n <= k]
            if bad:
                unknown += bad
                continue
            cited.update(range(first, last + 1))  # at most k numbers: both ends are within 1..k
    if unknown:
        return False, f"Cites passage(s) {sorted(set(unknown))}, but only 1 to {k} were sent."
    if not cited:
        if says_only_silent(answer):
            return True, "No citations: the whole answer is \"The guides don't say.\""
        return False, "The answer cites no passage, so nothing in it can be checked."
    return True, (f"Citation numbers are in range: {sorted(cited)}, all among the {k} sent. "
                  "The check cannot tell whether each claim matches its passage: open them and read.")


def answer_without_rag(question, api_key=None):
    """For comparison: the same question with no passages at all. Returns (answer, None) or (None, problem)."""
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
