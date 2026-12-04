"""Build the search index for the RAG demo. Run once (and again after changing documents/).

Run:  cd code/rag && python build_index.py

Steps: split each product guide into small chunks (one section, or part of a
long section), turn every chunk into an embedding (a list of 384 numbers that
captures its meaning), and store chunks + embeddings in a ChromaDB folder.
The embedding model runs on your computer; no API key is needed for this step.
"""
import hashlib
import os
import re
from pathlib import Path

import chromadb
from chromadb.utils.embedding_functions import DefaultEmbeddingFunction

HERE = Path(__file__).parent
MAX_WORDS = 150  # keep chunks short, so each one is about a single topic
COLLECTION = "product_guides"
# Where the index lives (RAG_INDEX_DIR can point elsewhere, for example for a test copy).
INDEX_DIR = Path(os.environ.get("RAG_INDEX_DIR", HERE / "chroma_db"))


def chunks_of(text):
    """Yield (section title, chunk text) pairs from one guide."""
    # A section heading is a line followed by a line of dashes.
    parts = re.split(r"\n(.+)\n-{3,}\n", text)
    # parts = [intro, title1, body1, title2, body2, ...]
    for title, body in zip(parts[1::2], parts[2::2]):
        piece = []
        for paragraph in body.strip().split("\n\n"):
            piece.append(paragraph)
            if len(" ".join(piece).split()) >= MAX_WORDS:
                yield title.strip(), "\n\n".join(piece)
                piece = []
        if piece:
            yield title.strip(), "\n\n".join(piece)


def index_contents():
    """Every chunk the documents produce: (ids, texts, metadata, fingerprint).

    The fingerprint is a hash of all ids and texts. It is stored with the finished
    index, so the app can tell a complete, current index from a broken or stale one.
    """
    ids, texts, metadata = [], [], []
    for path in sorted((HERE / "documents").glob("*.txt")):
        for n, (section, chunk) in enumerate(chunks_of(path.read_text())):
            ids.append(f"{path.stem}-{n}")
            # Put the section title into the text, so it counts toward the meaning.
            texts.append(f"{section}\n{chunk}")
            metadata.append({"source": path.name, "section": section})
    fingerprint = hashlib.sha256("\0".join(ids + texts).encode()).hexdigest()[:16]
    return ids, texts, metadata, fingerprint


def main():
    # ChromaDB's built-in all-MiniLM-L6-v2 (ONNX): small, free, downloaded once, then cached.
    embed = DefaultEmbeddingFunction()
    client = chromadb.PersistentClient(path=str(INDEX_DIR))
    # Start fresh each time, so the index always matches the documents folder.
    if COLLECTION in [c.name for c in client.list_collections()]:
        client.delete_collection(COLLECTION)
    collection = client.create_collection(COLLECTION, embedding_function=embed)

    ids, texts, metadata, fingerprint = index_contents()
    collection.add(ids=ids, documents=texts, metadatas=metadata)
    # Mark the index complete only after every chunk is stored. If the build stops
    # before this line, the app sees no fingerprint and builds again.
    collection.modify(metadata={"fingerprint": fingerprint})
    print(f"Indexed {len(ids)} chunks from {len({m['source'] for m in metadata})} documents.")


if __name__ == "__main__":
    main()
