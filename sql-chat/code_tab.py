"""The "🧱 The code" tab: how the files fit together, step by step, with the real source."""
import ast
import json
from pathlib import Path

import pandas as pd
import streamlit as st

from common import MAX_QUESTION_CHARS, build_request, call_claude, check_question, extract_sql
from sql_check import check_sql

HERE = Path(__file__).parent
PRICE_IN, PRICE_OUT = 4.00, 20.00  # Claude Opus 5.5, dollars per million tokens (2026-11)

FILES_DOT = """digraph files {
  rankdir=LR; bgcolor=transparent; nodesep=0.35; ranksep=0.7;
  node [shape=box, style="rounded,filled", fontname="Helvetica", fontsize=11,
        fillcolor="#F3F5FA", color="#C9CFE3"];
  edge [color="#7A86B8", fontname="Helvetica", fontsize=9, fontcolor="#4A5578"];
  user [label="You\\n(browser)", shape=ellipse];
  app [label="app.py\\npage and tabs\\nload_schema(), run_query()", fillcolor="#354CA1", fontcolor="white", color="#354CA1"];
  common [label="common.py\\nconnect(), call_claude(),\\nask_claude(), extract_sql()"];
  check [label="sql_check.py\\ncheck_sql()", fillcolor="#FFF4D6", color="#E5C46B"];
  others [label="examples.py, diagrams.py\\nexample questions, ERD"];
  claude [label="Claude API\\n(Anthropic)", shape=cylinder];
  mysql [label="MySQL techmart\\n(read-only account)", shape=cylinder];
  user -> app [label="question, edits"];
  app -> common [label="ask_claude(SYSTEM, question)"];
  common -> claude [label="HTTPS request"];
  app -> check [label="check_sql(sql)"];
  app -> common [label="connect()"];
  common -> mysql [label="SQL"];
  app -> others;
}"""

STEPS = [
    ("1", "load_schema()", "app.py", "the database catalog (information_schema)",
     "tables, columns, foreign keys", "Read once and cached; runs on the read-only account"),
    ("2", "SYSTEM", "app.py", "schema text + rules + today's date",
     "the instructions sent with every question", "The rules ask for one SELECT, listed columns only, and "
     "\"say so\" when the data cannot answer"),
    ("3", "ask_claude(SYSTEM, question)", "common.py", "instructions + your question (at most 500 characters)",
     "Claude's reply: a ```sql block and one sentence", "A malformed key or an over-long question is refused "
     "before any call; call_claude() turns every error or refusal into a short message (never the raw "
     "error, which could repeat the key); thinking blocks are dropped; a declined request is retried on a "
     "fallback model"),
    ("4", "extract_sql(reply)", "common.py", "the reply text",
     "the SQL, or None", "No code block → \"Claude wrote no query\" instead of prose in the SQL box"),
    ("5", "you", "browser", "the SQL in an editable box", "the SQL you approve",
     "Safety layer 1: a person reads it. Nothing Claude writes runs until you press a run button"),
    ("6", "check_sql(sql)", "sql_check.py", "the edited SQL", "ok?, message, cleaned SQL",
     "Safety layer 2: one statement, starts with SELECT/WITH, no data-changing keywords or DELIMITER, "
     "no other database's tables"),
    ("7", "run_query(cleaned)", "app.py → connect()", "the checked SQL", "a table of at most 500 rows",
     "Safety layer 3: run_query() repeats the check; read-only account; multi-statement mode off, so MySQL "
     "runs one statement at most; 5-second query limit; connect and read time-outs; the connection is "
     "closed even on an error; MySQL's own message shown if it refuses the query"),
]

SOURCES = [
    ("ask_claude_raw()", "common.py", "ask_claude_raw"), ("build_request()", "common.py", "build_request"),
    ("ask_claude()", "common.py", "ask_claude"), ("extract_sql()", "common.py", "extract_sql"),
    ("check_sql()", "sql_check.py", "check_sql"), ("connect()", "common.py", "connect"),
    ("call_claude()", "common.py", "call_claude"),
    ("run_query()", "app.py", "run_query"), ("load_schema()", "app.py", "load_schema"),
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


def render(system, check_and_show, api_key=None, key_problem=None):
    """Draw the tab. check_and_show(sql) is app.py's check_sql() + run_query() step."""
    st.subheader("How the files fit together")
    st.caption("Each box is a file; each arrow is a call. Only common.py talks to the outside world "
               "(Claude and MySQL), so the secrets in .env are used in one place.")
    st.graphviz_chart(FILES_DOT, use_container_width=True)

    st.subheader("One question, step by step")
    # st.table wraps long text, so the "how it is checked" column stays readable.
    st.table(pd.DataFrame(STEPS, columns=["step", "function", "file", "takes", "gives back",
                                          "how it is checked"]).set_index("step"))

    st.subheader("What is sent to Claude, and what comes back")
    st.caption("A real request. The instructions (system) are shortened here; open the full prompt "
               "on the How it works tab. The query Claude writes is shown, not run: running it is a "
               "separate click, after the check.")
    q = st.text_input("Question", value="Which companies are located on the East Coast?", key="code-q",
                      max_chars=MAX_QUESTION_CHARS)
    if st.button("Send it and show everything", key="code-send"):
        problem = key_problem or check_question(q)
        response = None
        if not problem:
            with st.spinner("Waiting for Claude..."):
                response, problem = call_claude(system, q, api_key=api_key)
        # Kept for this session, so the "Check and run" button below can use it.
        st.session_state["code-result"] = (q, response, problem)

    if "code-result" in st.session_state:
        q_sent, response, problem = st.session_state["code-result"]
        request = build_request(system, q_sent)
        shown = dict(request, system=request["system"][:240] + f" … ({len(request['system']):,} characters)")
        left, right = st.columns(2, gap="large")
        with left.container(border=True):
            st.markdown("**The request** (`build_request`)")
            st.code(json.dumps(shown, indent=2), language="json")
        with right.container(border=True):
            st.markdown("**The response** (`call_claude`)")
            if problem:
                st.error(problem)
            else:
                blocks = [{"type": b.type, "text": (getattr(b, "text", "") or "")[:300]} for b in response.content]
                cost = (response.usage.input_tokens * PRICE_IN / 1e6
                        + response.usage.output_tokens * PRICE_OUT / 1e6)
                st.code(json.dumps({"model": response.model, "stop_reason": response.stop_reason,
                                    "content": blocks,
                                    "usage": {"input_tokens": response.usage.input_tokens,
                                              "output_tokens": response.usage.output_tokens}}, indent=2),
                        language="json")
                st.caption(f"Cost of this call: about ${cost:.4f}. The schema in the instructions is most of "
                           "the input tokens, and it is sent with every question.")
        if response is not None:
            reply = "".join(b.text for b in response.content if b.type == "text")
            sql = extract_sql(reply)
            with st.container(border=True):
                st.markdown("**Then the app's own code takes over**")
                st.markdown(f"`extract_sql(reply)` → {'no query' if sql is None else 'the SQL below'}")
                if sql:
                    st.code(sql, language="sql")
                    ok, message, _ = check_sql(sql)
                    st.markdown(f"`check_sql(sql)` → **{'passes' if ok else 'refuses'}**: {message}")
                    st.caption("Step 5 is yours: read the query. It runs only when you press the button.")
                    if st.button("Check and run this query", key="code-run"):
                        st.markdown("`check_sql(sql)` then `run_query(cleaned)` →")
                        check_and_show(sql)

    st.subheader("Read the code")
    st.caption("Read live from the files, so this is always the code that is running.")
    labels = [label for label, _, _ in SOURCES]
    pick = st.radio("Function", labels, horizontal=True, key="code-pick")
    _, filename, name = SOURCES[labels.index(pick)]
    st.caption(f"from {filename}")
    st.code(source_of(filename, name), language="python")
