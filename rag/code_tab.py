"""The "🧱 The code" tab: how the files fit together, step by step, with the real source."""
import ast
import json
from pathlib import Path

import pandas as pd
import streamlit as st

from common import MAX_QUESTION_CHARS, build_request, call_claude, check_question
from rag_core import SYSTEM_RAG, build_prompt, check_citations, retrieve

HERE = Path(__file__).parent
PRICE_IN, PRICE_OUT = 4.00, 20.00  # Claude Opus 5.5, dollars per million tokens (2026-11)

FILES_DOT = """digraph files {
  rankdir=LR; bgcolor=transparent; nodesep=0.35; ranksep=0.7;
  node [shape=box, style="rounded,filled", fontname="Helvetica", fontsize=11,
        fillcolor="#F3F5FA", color="#C9CFE3"];
  edge [color="#7A86B8", fontname="Helvetica", fontsize=9, fontcolor="#4A5578"];
  subgraph cluster_once { label="Run once"; fontname="Helvetica"; fontsize=10; color="#C9CFE3";
    docs [label="documents/\\n5 text files"];
    build [label="build_index.py\\nchunks_of(), main()"];
  }
  store [label="chroma_db/\\nchunks + embeddings", shape=cylinder];
  embed [label="Embedding model\\nall-MiniLM-L6-v2\\n(on this computer)", fillcolor="#FFF4D6", color="#E5C46B"];
  user [label="You\\n(browser)", shape=ellipse];
  app [label="app.py\\npage and tabs", fillcolor="#354CA1", fontcolor="white", color="#354CA1"];
  core [label="rag_core.py\\nretrieve(), build_prompt(),\\nanswer_with_rag(), check_citations()"];
  common [label="common.py\\ncall_claude(), ask_claude()"];
  claude [label="Claude API\\n(Anthropic)", shape=cylinder];
  docs -> build [label="read"];
  build -> embed [label="embed chunks"];
  build -> store [label="collection.add()"];
  user -> app [label="question, k"];
  app -> core [label="retrieve(), answer_with_rag()"];
  core -> store [label="collection.query()"];
  store -> embed [label="embed the question", style=dashed];
  core -> common [label="ask_claude(SYSTEM_RAG, prompt)"];
  common -> claude [label="HTTPS request"];
}"""

STEPS = [
    ("once", "chunks_of(text)", "build_index.py", "one guide", "(section, chunk) pairs of about 150 words",
     "Sections stay whole where possible, so a chunk is about one topic"),
    ("once", "collection.add(...)", "build_index.py", "chunk texts + source and section",
     "88 stored chunks, each with 384 numbers", "The index is rebuilt from scratch each run and stamped with a "
     "fingerprint of documents/ only when complete; load_collection() rebuilds an index whose count or "
     "fingerprint does not match"),
    ("1", "retrieve(collection, question, k)", "rag_core.py", "your question and k",
     "k passages: rank, chunk id, text, source, section, distance", "No Claude call: an embedding on this "
     "computer and a nearest-neighbor search; distances show how close each match is"),
    ("2", "build_prompt(question, passages)", "rag_core.py", "the question + passages",
     "one text: numbered passages, then the question", "Numbers let the answer cite [n] and let you check it"),
    ("3", "ask_claude(SYSTEM_RAG, prompt)", "common.py", "the rules + that text (your question: at most "
     "500 characters)", "the answer with [n] citations, or a problem message",
     "The rules: only the passages, cite them, say \"The guides don't say\" when they are silent. An error or "
     "refusal comes back as a short message (never the raw error), and is not checked as an answer"),
    ("4", "check_citations(answer, len(passages))", "rag_core.py", "the answer and how many passages were sent",
     "ok?, message", "\"Citation numbers are in range\" at best. Flags a number never sent, a malformed or "
     "backwards range, and an answer that cites nothing (unless the whole answer is \"The guides don't say.\")"),
    ("5", "you", "browser", "answer + passages side by side", "trust, or not",
     "Open the cited passages: the check cannot tell whether a claim matches its passage"),
]

SOURCES = [
    ("chunks_of()", "build_index.py", "chunks_of"), ("retrieve()", "rag_core.py", "retrieve"),
    ("build_prompt()", "rag_core.py", "build_prompt"), ("answer_with_rag()", "rag_core.py", "answer_with_rag"),
    ("check_citations()", "rag_core.py", "check_citations"), ("ask_claude()", "common.py", "ask_claude"),
    ("call_claude()", "common.py", "call_claude"), ("load_collection()", "rag_core.py", "load_collection"),
    ("build_request()", "common.py", "build_request"), ("main() of build_index", "build_index.py", "main"),
]


def source_of(filename, name):
    """The current source of one function, read from the file itself."""
    text = (HERE / filename).read_text()
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, ast.FunctionDef) and node.name == name:
            lines = text.splitlines()
            start = min([d.lineno for d in node.decorator_list] + [node.lineno]) - 1
            return "\n".join(lines[start:node.end_lineno])
    return f"# {name} not found in {filename}"


def render(collection, api_key=None, key_problem=None):
    st.subheader("How the files fit together")
    st.caption("build_index.py runs once and fills chroma_db/. Every question then goes app.py → rag_core.py "
               "→ common.py. Only common.py talks to Claude; retrieval never leaves this computer.")
    st.graphviz_chart(FILES_DOT, use_container_width=True)

    st.subheader("One question, step by step")
    # st.table wraps long text, so the "how it is checked" column stays readable.
    st.table(pd.DataFrame(STEPS, columns=["step", "function", "file", "takes", "gives back",
                                          "how it is checked"]).set_index("step"))

    st.subheader("What is sent to Claude, and what comes back")
    q = st.text_input("Question", value="How long does the Apple Watch battery last?", key="code-q",
                      max_chars=MAX_QUESTION_CHARS)
    k = st.slider("k", 1, 8, 4, key="code-k")
    if st.button("Send it and show everything", key="code-send"):
        problem = key_problem or check_question(q)
        if problem:
            st.error(problem)
        else:
            passages = retrieve(collection, q, k)
            st.markdown("**Step 1, `retrieve()`** returned:")
            st.dataframe(pd.DataFrame(passages)[["rank", "chunk_id", "source", "section", "distance"]]
                         .round({"distance": 2}), hide_index=True)
            prompt = build_prompt(q, passages)
            request = build_request(SYSTEM_RAG, prompt)
            shown = dict(request, messages=[{"role": "user",
                                             "content": prompt[:300] + f" … ({len(prompt):,} characters)"}])
            left, right = st.columns(2, gap="large")
            with left.container(border=True):
                st.markdown("**Steps 2–3, the request** (`build_prompt` + `build_request`)")
                st.code(json.dumps(shown, indent=2), language="json")
            with st.spinner("Waiting for Claude..."):
                response, problem = call_claude(SYSTEM_RAG, prompt, api_key=api_key)
            with right.container(border=True):
                st.markdown("**The response** (`call_claude`)")
                if problem:
                    st.error(problem)
                else:
                    blocks = [{"type": b.type, "text": (getattr(b, "text", "") or "")[:400]}
                              for b in response.content]
                    cost = (response.usage.input_tokens * PRICE_IN / 1e6
                            + response.usage.output_tokens * PRICE_OUT / 1e6)
                    st.code(json.dumps({"model": response.model, "stop_reason": response.stop_reason,
                                        "content": blocks,
                                        "usage": {"input_tokens": response.usage.input_tokens,
                                                  "output_tokens": response.usage.output_tokens}}, indent=2),
                            language="json")
                    st.caption(f"Cost of this call: about ${cost:.4f}. Most input tokens are the passages: "
                               "a bigger k costs more on every question.")
            if not problem:  # an error or refusal is not an answer, so it is not checked
                answer = "".join(b.text for b in response.content if b.type == "text")
                ok, message = check_citations(answer, len(passages))
                st.markdown(f"**Step 4, `check_citations(answer, {len(passages)})`** → "
                            f"**{'passes' if ok else 'flags it'}**: {message}")

    st.subheader("Read the code")
    st.caption("Read live from the files, so this is always the code that is running.")
    labels = [label for label, _, _ in SOURCES]
    pick = st.radio("Function", labels, horizontal=True, key="code-pick")
    _, filename, name = SOURCES[labels.index(pick)]
    st.caption(f"from {filename}")
    st.code(source_of(filename, name), language="python")
