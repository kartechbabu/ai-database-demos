"""Diagrams for the RAG app, written in Graphviz's DOT language (drawn by Streamlit)."""

NAVY = "#354CA1"
STYLE = """  rankdir=LR; bgcolor=transparent; nodesep=0.3;
  node [shape=box, style="rounded,filled", fontname="Helvetica", fontsize=11,
        fillcolor="#F3F5FA", color="#C9CFE3"];
  edge [color="#7A86B8"];"""


def indexing_dot(n_docs, n_chunks):
    """Phase 1, done once: build the index (build_index.py)."""
    return f"""digraph indexing {{
{STYLE}
  d [label="{n_docs} product guides\\n(text files)"];
  c [label="Split into chunks\\n(one section, about 150 words)"];
  e [label="Embed each chunk\\n384 numbers = its meaning", fillcolor="#FFF4D6", color="#E5C46B"];
  v [label="Vector store (ChromaDB)\\n{n_chunks} chunks + embeddings", shape=cylinder];
  d -> c -> e -> v;
}}"""


def answering_dot():
    """Phase 2, for every question: retrieve, augment, generate (app.py)."""
    return f"""digraph answering {{
{STYLE}
  q [label="Your question"];
  e [label="Embed the question\\n(same model)", fillcolor="#FFF4D6", color="#E5C46B"];
  r [label="1. Retrieve\\nk closest chunks"];
  a [label="2. Augment\\nnumbered passages + question + rules"];
  g [label="3. Generate\\nClaude answers from the passages", fillcolor="{NAVY}", fontcolor="white", color="{NAVY}"];
  out [label="Answer with [n]\\ncitations"];
  v [label="Vector store", shape=cylinder];
  q -> e -> r -> a -> g -> out;
  v -> r [style=dashed];
}}"""
