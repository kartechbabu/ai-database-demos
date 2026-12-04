"""Ask the database in plain English: Claude writes SQL, you review it, then it runs.

Run (from this folder, so the theme in .streamlit/ is used):
    cd code/sql-chat && streamlit run app.py
Database: techmart (set DB_NAME in .env), as the read-only class account.
"""
import logging
import os
import threading
from datetime import date

import mysql.connector
import pandas as pd
import streamlit as st

from common import (MAX_QUESTION_CHARS, ask_claude, check_key, check_question, connect,
                    describe_db_error, extract_sql)
import code_tab
from diagrams import erd_dot, pipeline_dot
from examples import GROUPS
from sql_check import SYSTEM_DATABASES, check_sql

log = logging.getLogger("sql_chat")

st.set_page_config(page_title="Ask the database", page_icon="🗄️", layout="wide")
# Show the SQL box in a code font, so indentation lines up.
st.markdown(
    '<style>textarea[aria-label="SQL (editable)"]{font-family: ui-monospace, Menlo, monospace; font-size: 0.85rem;}</style>',
    unsafe_allow_html=True,
)


# At most four queries at once for everyone using this app; the rest wait up to 10 seconds.
QUERY_SLOTS = threading.BoundedSemaphore(4)


class Busy(Exception):
    """Too many queries are running right now."""


def run_query(sql, limit=500):
    """Run one SELECT on a fresh read-only connection; return a DataFrame.

    It refuses anything check_sql() refuses, so no path in the app can skip the check.
    The connection is closed even when the query fails.
    """
    ok, message, cleaned = check_sql(sql)
    if not ok:
        raise ValueError(message)
    if not QUERY_SLOTS.acquire(timeout=10):
        raise Busy()
    conn = None
    try:
        conn = connect()
        cur = conn.cursor()
        cur.execute(cleaned)
        rows = cur.fetchmany(limit)  # never pull more than `limit` rows into the page
        columns = [d[0] for d in cur.description]
        return pd.DataFrame(rows, columns=columns)
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass  # already closed, for example after a timeout
        QUERY_SLOTS.release()


def query_problem(err):
    """A sentence for the page about a query that could not run."""
    if isinstance(err, ValueError):
        return f"Not run. {err}"
    if isinstance(err, Busy):
        return "Many people are running queries right now. Try again in a few seconds."
    if isinstance(err, mysql.connector.Error):
        return describe_db_error(err)
    log.warning("Query failed: %r", err)
    return "The query could not run just now. Try again in a moment."


def show_result(sql):
    """Run a query and show its rows, or a short message if it fails. Returns True if it ran."""
    try:
        result = run_query(sql)
    except Exception as err:
        st.error(query_problem(err))
        return False
    st.dataframe(result, hide_index=True)
    st.caption(f"{len(result)} row(s) shown (at most 500).")
    return True


def check_and_show(sql):
    """Safety layer 2, then layer 3: check the SQL; run it only if the check passes."""
    ok, message, cleaned = check_sql(sql, OTHER_DATABASES)
    if not ok:
        st.error(f"Not run. {message}")
        return False
    st.success(message)
    return show_result(cleaned)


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


@st.cache_data
def load_schema():
    """Read every table, column and foreign key from the database's catalog."""
    columns = run_query(
        "SELECT table_name, column_name, column_type, column_key "
        "FROM information_schema.columns WHERE table_schema = DATABASE() "
        "ORDER BY table_name, ordinal_position"
    )
    tables = {}
    for table, column, col_type, key in columns.itertuples(index=False):
        tables.setdefault(table, []).append((column, col_type, key == "PRI"))
    links = run_query(
        "SELECT table_name, column_name, referenced_table_name, referenced_column_name "
        "FROM information_schema.key_column_usage "
        "WHERE table_schema = DATABASE() AND referenced_table_name IS NOT NULL"
    )
    # The other databases this account can see: generated queries may not reach into them.
    others = run_query(
        "SELECT schema_name FROM information_schema.schemata WHERE schema_name <> DATABASE()"
    )
    return tables, list(links.itertuples(index=False, name=None)), list(others.iloc[:, 0])


@st.cache_data(show_spinner=False)
def cached_query(sql):
    return run_query(sql)  # a failure raises, and is not cached


def safe_table(sql, **options):
    """Show the (cached) result of one of the app's own queries, or a short message."""
    try:
        st.dataframe(cached_query(sql), hide_index=True, **options)
    except Exception as err:
        st.error(query_problem(err))


# Read the schema once. If the database cannot be reached, say so and stop this run
# (the details go to the terminal, never the server address to the page).
try:
    tables, links, other_dbs = load_schema()
except Exception as err:
    st.title("Ask the database")
    st.error(query_problem(err))
    st.stop()
OTHER_DATABASES = tuple(other_dbs) + SYSTEM_DATABASES

# The schema as plain text: this, not the data, is what Claude receives.
schema_text = "\n".join(
    f"{t}({', '.join(f'{c} {ty}' + (' PRIMARY KEY' if pk else '') for c, ty, pk in cols)})"
    for t, cols in tables.items()
) + "\n\nForeign keys:\n" + "\n".join(f"{t}.{c} -> {rt}.{rc}" for t, c, rt, rc in links)

# The instructions Claude receives with every question: the schema plus the rules.
SYSTEM = f"""You write MySQL 8 queries for a retail database. Today's date is {date.today().isoformat()}.
Its tables:

{schema_text}

Rules:
- Write exactly one read-only SELECT query that answers the question.
- Use only the tables and columns listed above; join on the foreign keys.
- Give computed columns readable aliases.
- If the question cannot be answered from these tables, say so instead of guessing.
Reply with the query in a ```sql code block, then one sentence saying what it does."""

# Worked examples: how the words of a question become parts of a query.
EXAMPLES = [
    {
        "question": "How many products does each company make?",
        "sql": """SELECT c.company_name,
       COUNT(p.product_id) AS product_count
FROM companies AS c
LEFT JOIN products AS p ON p.company_id = c.company_id
GROUP BY c.company_name
ORDER BY product_count DESC""",
        "map": [
            ("how many products", "COUNT(p.product_id)"),
            ("each company", "GROUP BY c.company_name"),
            ("company ↔ products", "JOIN on the foreign key products.company_id → companies"),
            ("(a company with no products still counts)", "LEFT JOIN instead of JOIN"),
        ],
    },
    {
        "question": "Which products cost more than $1,000?",
        "sql": """SELECT product_name, list_price
FROM products
WHERE list_price > 1000
ORDER BY list_price DESC""",
        "map": [
            ("which products", "SELECT product_name ... FROM products"),
            ("cost more than $1,000", "WHERE list_price > 1000"),
            ("(most expensive first: not asked, a choice)", "ORDER BY list_price DESC"),
        ],
    },
    {
        "question": "What is the average rating of each product that has reviews?",
        "sql": """SELECT p.product_name,
       ROUND(AVG(r.rating), 1) AS avg_rating,
       COUNT(*) AS review_count
FROM products AS p
JOIN reviews AS r ON r.product_id = p.product_id
GROUP BY p.product_name
ORDER BY avg_rating DESC, review_count DESC""",
        "map": [
            ("average rating", "ROUND(AVG(r.rating), 1)"),
            ("of each product", "GROUP BY p.product_name"),
            ("that has reviews", "an inner JOIN drops products with no reviews"),
            ("(how many reviews: not asked, but helps judge the average)", "COUNT(*) AS review_count"),
        ],
    },
]

st.title("Ask the database")
st.caption(f"Database **{os.environ['DB_NAME']}** · read-only account · "
           "Claude writes the SQL, you check it before it runs.")
API_KEY, KEY_PROBLEM = key_box()

ask_tab, why_tab, db_tab, how_tab, code_tab_ = st.tabs(
    ["💬 Ask the database", "💡 Why natural language?", "🗂️ The database (ERD)", "⚙️ How it works",
     "🧱 The code"]
)

# ----------------------------------------------------------------- Ask
with ask_tab:
    _, middle, _ = st.columns([1, 6, 1])
    with middle:
        with st.container(border=True):
            st.subheader("1 · Ask a question")
            question = st.text_area(
                "Your question",
                placeholder="Which companies are located on the East Coast?",
                label_visibility="collapsed",
                max_chars=MAX_QUESTION_CHARS,
            )
            if st.button("Write the SQL", type="primary"):
                problem = KEY_PROBLEM or check_question(question)
                if not problem:
                    with st.spinner("Claude is writing a query..."):
                        reply, problem = ask_claude(SYSTEM, question, api_key=API_KEY)
                if problem:
                    st.error(problem)
                elif (sql := extract_sql(reply)) is None:  # no query: the data cannot answer this
                    st.session_state.pop("sql", None)
                    st.warning(f"**Claude wrote no query:** {reply}")
                else:
                    st.session_state["sql"] = sql  # fills the editable box below
                    # Whatever follows the code block is Claude's one-sentence explanation.
                    st.session_state["why"] = reply.split("```")[-1].strip()

        if "sql" in st.session_state:
            with st.container(border=True):
                st.subheader("2 · Review and edit the SQL")
                if st.session_state.get("why"):
                    st.info(f"**Claude says:** {st.session_state['why']}")
                st.text_area("SQL (editable)", key="sql", height=320, label_visibility="collapsed")
                st.caption("Read it before you run it. Does it answer *your* question? "
                           "Check the tables and joins against the ERD tab.")

            with st.container(border=True):
                st.subheader("3 · Check and run")
                if st.button("Check and run", type="primary"):
                    check_and_show(st.session_state["sql"])

# ----------------------------------------------------------------- Why natural language?
with why_tab:
    st.subheader("Why ask in plain English instead of writing SQL?")
    st.markdown(
        "The database stores plain facts: cities, state codes, dates, prices. It has **no** region, "
        "coast, holiday or season columns. Every question below needs knowledge that is **not in the "
        "database**, and the model supplies it while it writes the SQL. Writing the same queries yourself "
        "means looking that knowledge up *and* knowing the SQL to express it."
    )
    cards = [
        ("🧠 Knowledge it brings", "Maps, calendars, everyday vocabulary, definitions such as Q3 or the Midwest."),
        ("🛠️ SQL it writes for you", "Joins, CASE maps, date arithmetic, window functions, spatial functions."),
        ("👀 What stays your job", "Checking that the query means what you meant, and choosing definitions."),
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
                    st.info(f"**What the model had to know (not in the database):** {ex['knows']}")
                    st.caption(f"**To write it yourself:** {ex['yourself']}")
                with right:
                    st.code(ex["sql"], language="sql")
                b1, b2 = st.columns(2)
                with b1.expander("Result of this query"):
                    safe_table(ex["sql"])
                live = f"live-{g}-{e}"
                if b2.button("Ask Claude live", key=live):
                    if KEY_PROBLEM:
                        st.session_state[f"{live}-reply"] = (None, KEY_PROBLEM)
                    else:
                        with st.spinner("Claude is writing a query..."):
                            st.session_state[f"{live}-reply"] = ask_claude(SYSTEM, ex["question"],
                                                                           api_key=API_KEY)
                # Claude's answer is kept for this session, so the run button below can use it.
                if f"{live}-reply" in st.session_state:
                    reply, problem = st.session_state[f"{live}-reply"]
                    if problem:
                        st.error(problem)
                    elif (live_sql := extract_sql(reply)) is None:  # the data cannot answer this
                        st.warning(f"**Claude wrote no query:** {reply}")
                    else:
                        st.markdown("**Claude's query, written just now (not run yet):**")
                        st.code(live_sql, language="sql")
                        st.caption(reply.split("```")[-1].strip())
                        st.caption("Read it first. Nothing runs until you press the button.")
                        if st.button("Check and run Claude's query", key=f"{live}-run"):
                            if check_and_show(live_sql):
                                st.caption("Compare with the query above: same rows? Same definition?")

# ----------------------------------------------------------------- The database
with db_tab:
    st.subheader("Entity-relationship diagram")
    st.caption("Drawn from the database's own catalog (information_schema). "
               "PK = primary key, FK = foreign key. A line runs from the foreign key to the key it "
               "points to: the crow's foot marks the *many* side, the bar the *one* side.")
    st.graphviz_chart(erd_dot(tables, links), use_container_width=True)

    left, right = st.columns([1, 2], gap="large")
    with left:
        st.subheader("Tables")
        try:
            counts = pd.DataFrame(
                [(t, int(cached_query(f"SELECT COUNT(*) AS n FROM `{t}`")["n"][0]), len(cols))
                 for t, cols in tables.items()],
                columns=["table", "rows", "columns"],
            )
            st.dataframe(counts, hide_index=True)
        except Exception as err:
            st.error(query_problem(err))
        def one(name):  # companies -> company, products -> product
            return name[:-3] + "y" if name.endswith("ies") else name.rstrip("s")
        st.markdown("**Relationships**\n" + "\n".join(f"- one {one(rt)} has many {t}" for t, _, rt, _ in links))
    with right:
        st.subheader("A look at the data")
        table = st.selectbox("Table", list(tables))
        safe_table(f"SELECT * FROM `{table}` LIMIT 5")
        st.caption("Claude never sees these rows, only the table and column names. "
                   "That is why it can write a correct query for data it has never seen, "
                   "and also why it can misread what a column means.")

# ----------------------------------------------------------------- How it works
with how_tab:
    st.subheader("From a question to a result")
    st.graphviz_chart(pipeline_dot(), use_container_width=True)
    st.markdown(
        "The yellow boxes are the **three safety layers**. Each one catches what the one before it "
        "misses: you can overlook a mistake, the code check is simple on purpose, and the read-only "
        "account refuses any change no matter what reaches it."
    )

    with st.expander("What Claude receives with every question (the prompt)"):
        st.code(SYSTEM, language="text", wrap_lines=True)

    st.subheader("What natural language to SQL looks like")
    st.caption("Three worked examples. Each phrase of the question becomes one part of the query; "
               "rows in (parentheses) are choices the question did not spell out.")
    for ex in EXAMPLES:
        with st.container(border=True):
            st.markdown(f"#### “{ex['question']}”")
            c1, c2 = st.columns([1, 1], gap="large")
            with c1:
                st.code(ex["sql"], language="sql")
            with c2:
                mapping = pd.DataFrame(ex["map"], columns=["In the question", "In the SQL"])
                st.dataframe(mapping, hide_index=True)
            with st.expander("Result"):
                safe_table(ex["sql"])

# ----------------------------------------------------------------- The code
with code_tab_:
    code_tab.render(SYSTEM, check_and_show, API_KEY, KEY_PROBLEM)
