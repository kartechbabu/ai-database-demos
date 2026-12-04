"""Answer questions from product guides with retrieval-augmented generation (RAG).

Run (from this folder, so the theme in .streamlit/ is used):
    cd code/rag && python build_index.py   # once
    streamlit run app.py
"""
import re

import altair as alt
import numpy as np
import pandas as pd
import streamlit as st

import code_tab
from common import MAX_QUESTION_CHARS, check_key, check_question
from diagrams import answering_dot, indexing_dot
from examples import GROUPS
from rag_core import (EMBED_MODEL, HERE, SYSTEM_PLAIN, SYSTEM_RAG, all_chunks, answer_with_rag,
                      answer_without_rag, build_prompt, check_citations, index_version, load_collection,
                      map_2d, retrieve)

st.set_page_config(page_title="Ask the product guides", page_icon="📚", layout="wide")


def key_box():
    """An optional box for a student's own Anthropic API key. Returns (key or None, problem or None).

    The key lives only in this browser session (st.session_state): it is not saved,
    logged or shared with other users of the app. A malformed key is refused (nothing
    is sent) instead of silently falling back to the class key.
    """
    with st.expander("🔑 Use your own Anthropic API key (optional)"):
        st.text_input("API key", type="password", key="user_api_key", placeholder="sk-ant-...",
                      help="Leave empty to use the class key. Yours is kept only for this browser session.")
        st.caption("Get a key at console.anthropic.com → API Keys. Each question costs about one or two cents.")
    key, problem = check_key(st.session_state.get("user_api_key", ""))
    if problem:
        st.error(f"{problem} Nothing is sent to Claude until you fix it or clear the box.")
    return key, problem


@st.cache_resource
def collection():
    return load_collection()


@st.cache_data(show_spinner=False)
def cached_retrieve(question, k, version):
    """retrieve() for the page's fixed questions, kept per index version, so an unrelated
    click does not repeat the search. version changes whenever the index is rebuilt."""
    return retrieve(collection(), question, k)


def show_check(answer, n_sent):
    """The citation check under an answer: green if the numbers are in range, amber if not."""
    ok, message = check_citations(answer, n_sent)
    (st.success if ok else st.warning)(f"Citation check: {message}")


@st.cache_data
def chunk_table():
    """Every chunk as a row, plus its embedding and its position on the 2-D map."""
    ids, texts, metas, embeddings = all_chunks(collection())
    points, _ = map_2d(embeddings)
    table = pd.DataFrame({
        "chunk_id": ids,
        "document": [m["source"] for m in metas],
        "section": [m["section"] for m in metas],
        "words": [len(t.split()) for t in texts],
        "text": texts,
        "x": points[:, 0],
        "y": points[:, 1],
    })
    return table, embeddings


@st.cache_data
def document_table():
    """One row per guide: its title, length and number of sections."""
    rows = []
    for path in sorted((HERE / "documents").glob("*.txt")):
        text = path.read_text()
        rows.append({
            "document": path.name,
            "title": text.splitlines()[0],
            "words": len(text.split()),
            "sections": len(re.findall(r"\n.+\n-{3,}\n", text)),
        })
    return pd.DataFrame(rows)


def show_passages(passages, where=st):
    for p in passages:
        with where.expander(f"[{p['rank']}] {p['source']} · {p['section']} · {p['distance']:.2f}"):
            st.text(p["text"])


chunks, embeddings = chunk_table()
docs = document_table()
docs["chunks"] = docs["document"].map(chunks["document"].value_counts())

st.title("Ask the product guides")
st.caption(f"**{len(chunks)} chunks** from {len(docs)} product guides · retrieval-augmented generation (RAG): "
           "Claude answers only from the passages it is given.")
API_KEY, KEY_PROBLEM = key_box()
VERSION = index_version(collection())

ask_tab, why_tab, docs_tab, how_tab, code_tab_ = st.tabs(
    ["💬 Ask the guides", "💡 Why RAG?", "📚 The documents", "⚙️ How it works", "🧱 The code"]
)

# ----------------------------------------------------------------- Ask
with ask_tab:
    with st.container(border=True):
        question = st.text_input("Your question", placeholder="What hearing health features do the AirPods Pro have?",
                                 max_chars=MAX_QUESTION_CHARS)
        c1, c2, c3 = st.columns([2, 2, 1], vertical_alignment="bottom")
        use_rag = c1.toggle("Use retrieval (RAG)", value=True)
        k = c2.slider("Passages to retrieve (k)", 1, 8, 4, disabled=not use_rag)
        asked = c3.button("Ask", type="primary", use_container_width=True)

    if asked and (problem := KEY_PROBLEM or check_question(question)):
        st.error(problem)
    elif asked:
        if use_rag:
            passages = retrieve(collection(), question, k)
            with st.spinner("Claude is reading the passages..."):
                answer, problem = answer_with_rag(question, passages, API_KEY)
            left, right = st.columns([3, 2], gap="large")
            with left.container(border=True):
                st.subheader("Answer")
                if problem:  # an error or a refusal: no answer, so nothing to check
                    st.error(problem)
                else:
                    st.markdown(answer)
                    show_check(answer, len(passages))
            with right.container(border=True):
                st.subheader("Retrieved passages")
                st.caption("Smaller distance = closer in meaning to the question.")
                show_passages(passages)
        else:
            with st.spinner("Claude is answering from memory..."):
                answer, problem = answer_without_rag(question, API_KEY)
            with st.container(border=True):
                st.subheader("Answer (no retrieval)")
                if problem:
                    st.error(problem)
                else:
                    st.warning("No passages were used: this answer comes only from the model's training data.")
                    st.markdown(answer)

# ----------------------------------------------------------------- Why RAG?
with why_tab:
    st.subheader("Why not just ask the model?")
    st.markdown(
        "A language model answers from what it absorbed in training: fluent, but **you cannot see where an "
        "answer came from**, and it knows nothing about *your* documents. RAG first **retrieves** the passages "
        "that match the question, then asks the model to answer **only from them**, with citations."
    )
    cards = [
        ("📄 Grounded", "Answers come from your own documents, which can be private and up to date."),
        ("🔗 Checkable", "The answer cites numbered passages you can open and read. The app checks only "
                         "that the numbers are in range; whether a claim matches its passage is for you to read."),
        ("🛑 Honest gaps", "When the documents are silent, it says so instead of guessing."),
    ]
    for col, (title, text) in zip(st.columns(3), cards):
        with col.container(border=True):
            st.markdown(f"**{title}**")
            st.caption(text)

    for g, group in enumerate(GROUPS):
        st.markdown(f"### {group['title']}")
        st.caption(group["lead"])
        for e, ex in enumerate(group["examples"]):
            with st.container(border=True):
                st.markdown(f"#### “{ex['question']}”")
                left, right = st.columns([2, 3], gap="large")
                with left:
                    st.info(f"**What to notice:** {ex['notice']}")
                with right:
                    passages = cached_retrieve(ex["question"], 8, VERSION)
                    top = pd.DataFrame(passages)[["rank", "source", "section", "distance"]]
                    top["used (k = 4)"] = np.where(top["rank"] <= ex["k"], "✓", "")
                    st.caption("What retrieval finds (top 8; the app sends the first 4 to Claude):")
                    st.dataframe(top.round({"distance": 2}), hide_index=True, height=200)
                if st.button("Compare live: with and without retrieval", key=f"live-{g}-{e}"):
                    if KEY_PROBLEM:
                        st.error(KEY_PROBLEM)
                    else:
                        sent = passages[: ex["k"]]
                        a, b = st.columns(2, gap="large")
                        with st.spinner("Asking Claude twice..."):
                            with_rag, problem_rag = answer_with_rag(ex["question"], sent, API_KEY)
                            without, problem_plain = answer_without_rag(ex["question"], API_KEY)
                        with a.container(border=True):
                            st.markdown("**With retrieval (RAG)**")
                            if problem_rag:
                                st.error(problem_rag)
                            else:
                                st.markdown(with_rag)
                                show_check(with_rag, len(sent))
                        with b.container(border=True):
                            st.markdown("**Without retrieval (model memory only)**")
                            if problem_plain:
                                st.error(problem_plain)
                            else:
                                st.markdown(without)

# ----------------------------------------------------------------- The documents
with docs_tab:
    st.subheader("The collection")
    st.caption("RAG's equivalent of a schema: what documents exist, and how they were cut into chunks.")
    stats = [("Documents", len(docs)), ("Words", f"{docs['words'].sum():,}"),
             ("Chunks", len(chunks)), ("Numbers per embedding", embeddings.shape[1])]
    for col, (label, value) in zip(st.columns(4), stats):
        with col.container(border=True):
            st.caption(label)
            st.markdown(f"### {value}")
    st.dataframe(docs, hide_index=True)

    st.subheader("How a guide is cut into chunks")
    st.caption("build_index.py splits each guide at its section headings, and long sections into pieces of "
               "about 150 words, so each chunk is about one topic. The section title is kept with the text.")
    pick = st.selectbox("Document", docs["document"])
    doc_chunks = chunks[chunks["document"] == pick]
    st.dataframe(doc_chunks[["chunk_id", "section", "words"]], hide_index=True, height=220)
    chunk_id = st.selectbox("Read one chunk", doc_chunks["chunk_id"])
    row = chunks[chunks["chunk_id"] == chunk_id].iloc[0]
    left, right = st.columns([3, 2], gap="large")
    with left.container(border=True):
        st.markdown(f"**{row['chunk_id']}** · {row['section']} · {row['words']} words")
        st.text(row["text"])
    with right.container(border=True):
        st.markdown("**Its embedding**")
        vector = embeddings[chunks.index[chunks["chunk_id"] == chunk_id][0]]
        st.caption(f"The model {EMBED_MODEL} turns the chunk into {len(vector)} numbers. "
                   "Texts with similar meaning get similar numbers. The first ten:")
        st.code(", ".join(f"{v:+.3f}" for v in vector[:10]) + ", ...", language="text")
        st.line_chart(pd.DataFrame({"value": vector}), height=150)

    st.subheader("A map of meaning")
    st.caption("Each dot is one chunk. Its 384 numbers are squashed to 2 for this picture, so chunks with "
               "similar meaning land near each other. Type a question to see where it lands: retrieval picks "
               "the chunks nearest to it (measured on all 384 numbers, not this flat picture).")
    probe = st.text_input("Place a question on the map", value="My earbuds die too fast. What can I do?",
                          max_chars=MAX_QUESTION_CHARS)
    points = alt.Chart(chunks).mark_circle(size=70, opacity=0.75).encode(
        x=alt.X("x", axis=None), y=alt.Y("y", axis=None),
        color=alt.Color("document", legend=alt.Legend(orient="bottom")),
        tooltip=["document", "section", "words"],
    )
    layers = [points]
    if probe.strip():
        _, place = map_2d(embeddings)
        vec = collection()._embedding_function([probe])[0]
        qx, qy = place(vec)
        # Circle exactly the chunks retrieval returns (by chunk id: two chunks can share a section).
        nearest = {p["chunk_id"] for p in cached_retrieve(probe, 4, VERSION)}
        near = chunks[chunks["chunk_id"].isin(nearest)]
        layers.append(alt.Chart(near).mark_circle(size=260, fill=None, stroke="black", strokeWidth=2)
                      .encode(x="x", y="y"))
        layers.append(alt.Chart(pd.DataFrame({"x": [qx], "y": [qy], "label": ["your question"]}))
                      .mark_point(shape="diamond", size=400, filled=True, color="black")
                      .encode(x="x", y="y", tooltip=["label"]))
    st.altair_chart(alt.layer(*layers).properties(height=480), use_container_width=True)
    st.caption("◆ = your question · ○ = the 4 chunks retrieval would send to Claude.")

# ----------------------------------------------------------------- How it works
with how_tab:
    st.subheader("Phase 1, done once: build the index")
    st.graphviz_chart(indexing_dot(len(docs), len(chunks)), use_container_width=True)
    st.subheader("Phase 2, for every question: retrieve, augment, generate")
    st.graphviz_chart(answering_dot(), use_container_width=True)
    st.markdown(
        "Only step 3 calls Claude. Steps 1 and 2 are ordinary code: an embedding model on this computer "
        "and a nearest-neighbor search in ChromaDB. The rules in the prompt (*only* the passages, cite "
        "them, say when they are silent) are what make the answer checkable."
    )

    c1, c2 = st.columns(2, gap="large")
    with c1.container(border=True):
        st.markdown("**The rules sent with RAG**")
        st.code(SYSTEM_RAG, language="text", wrap_lines=True)
    with c2.container(border=True):
        st.markdown("**The rules sent without retrieval**")
        st.code(SYSTEM_PLAIN, language="text", wrap_lines=True)

    st.subheader("Try retrieval on its own (no Claude call)")
    q = st.text_input("Question", value="Is my phone protected if I drop it in the pool?", key="probe2",
                      max_chars=MAX_QUESTION_CHARS)
    kk = st.slider("k", 1, 8, 4, key="k2")
    if q.strip():
        passages = cached_retrieve(q, kk, VERSION)
        left, right = st.columns([2, 3], gap="large")
        with left:
            st.markdown("**Step 1: the passages retrieval picks**")
            show_passages(passages)
        with right:
            st.markdown("**Step 2: the exact prompt Claude would receive**")
            st.code(build_prompt(q, passages), language="text", wrap_lines=True)

    st.subheader("What \"distance\" means")
    st.caption("The same embedding model scores how close three sentences are to one question. "
               "Nothing here matches words: it compares meaning.")
    base = "My earbuds die too fast."
    others = ["AirPods battery life is up to 8 hours.", "The noise cancellation removes outside sound.",
              "The MacBook has a Liquid Retina display."]
    vecs = np.array(collection()._embedding_function([base] + others))
    dist = ((vecs[1:] - vecs[0]) ** 2).sum(axis=1)  # squared distance, as ChromaDB measures it
    st.dataframe(pd.DataFrame({"compared with “My earbuds die too fast.”": others,
                               "distance": dist.round(2)}), hide_index=True)

    with st.expander("Key terms"):
        st.markdown(
            "- **Chunk**: a short piece of a document, about one topic.\n"
            "- **Embedding**: a list of numbers (here 384) that captures a text's meaning.\n"
            "- **Vector store**: a database that finds the stored embeddings nearest to a new one (ChromaDB).\n"
            "- **Distance**: how far apart two embeddings are; smaller means closer in meaning.\n"
            "- **k**: how many passages are retrieved and sent to the model.\n"
            "- **Grounding**: answering only from supplied sources, with citations."
        )

# ----------------------------------------------------------------- The code
with code_tab_:
    code_tab.render(collection(), API_KEY, KEY_PROBLEM)
