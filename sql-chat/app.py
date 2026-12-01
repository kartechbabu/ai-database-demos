"""Ask the database in plain English: Claude writes SQL, you review it, then it runs.

Run (from this folder, so the theme in .streamlit/ is used):
    cd code/sql-chat && streamlit run app.py
Database: techmart (set DB_NAME in .env), as the read-only class account.
"""
import os
from datetime import date

import pandas as pd
import streamlit as st

from common import ask_claude, connect, extract_sql
import code_tab
from diagrams import erd_dot, pipeline_dot
from examples import GROUPS
from sql_check import check_sql

st.set_page_config(page_title="Ask the database", page_icon="🗄️", layout="wide")
# Show the SQL box in a code font, so indentation lines up.
st.markdown(
    '<style>textarea[aria-label="SQL (editable)"]{font-family: ui-monospace, Menlo, monospace; font-size: 0.85rem;}</style>',
    unsafe_allow_html=True,
)


def run_query(sql, limit=500):
    """Run one SELECT on the read-only connection; return a DataFrame."""
    conn = connect()
    cur = conn.cursor()
    cur.execute(sql)
    rows = cur.fetchmany(limit)  # never pull more than `limit` rows into the page
    columns = [d[0] for d in cur.description]
    conn.close()
    return pd.DataFrame(rows, columns=columns)


def key_box():
    """An optional box for a student's own Anthropic API key. Returns the key or None.

    The key lives only in this browser session (st.session_state): it is not saved,
    logged or shared with other users of the app.
    """
    with st.expander("🔑 Use your own Anthropic API key (optional)"):
        st.text_input("API key", type="password", key="user_api_key", placeholder="sk-ant-...",
                      help="Leave empty to use the class key. Yours is kept only for this browser session.")
        st.caption("Get a key at console.anthropic.com → API Keys. Each question costs about one or two cents.")
    key = st.session_state.get("user_api_key", "").strip()
    if key and not key.startswith("sk-ant-"):
        st.warning("That does not look like an Anthropic key (they start with sk-ant-). Using the class key.")
        return None
    return key or None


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
    return tables, list(links.itertuples(index=False, name=None))


@st.cache_data
def cached_query(sql):
    return run_query(sql)


tables, links = load_schema()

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
API_KEY = key_box()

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
            )
            if st.button("Write the SQL", type="primary") and question.strip():
                with st.spinner("Claude is writing a query..."):
                    reply = ask_claude(SYSTEM, question, api_key=API_KEY)
                sql = extract_sql(reply)
                if sql is None:  # no query: Claude says the data cannot answer this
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
                    ok, message, cleaned = check_sql(st.session_state["sql"])
                    if not ok:
                        st.error(f"Not run. {message}")
                    else:
                        st.success(message)
                        try:
                            result = run_query(cleaned)
                            st.dataframe(result, hide_index=True)
                            st.caption(f"{len(result)} row(s) shown (at most 500).")
                        except Exception as err:  # MySQL's own error is the most useful message
                            st.error(f"MySQL refused the query: {err}")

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
                    st.dataframe(cached_query(ex["sql"]), hide_index=True)
                if b2.button("Ask Claude live", key=f"live-{g}-{e}"):
                    with st.spinner("Claude is writing a query..."):
                        reply = ask_claude(SYSTEM, ex["question"], api_key=API_KEY)
                    live_sql = extract_sql(reply)
                    if live_sql is None:  # no query: Claude says the data cannot answer this
                        st.warning(f"**Claude wrote no query:** {reply}")
                    else:
                        st.markdown("**Claude's query, written just now:**")
                        st.code(live_sql, language="sql")
                        st.caption(reply.split("```")[-1].strip())
                        ok, message, cleaned = check_sql(live_sql)
                        if ok:
                            try:
                                st.dataframe(run_query(cleaned), hide_index=True)
                                st.caption("Compare with the query above: same rows? Same definition?")
                            except Exception as err:
                                st.error(f"MySQL refused the query: {err}")
                        else:
                            st.warning(f"Not run. {message}")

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
        counts = pd.DataFrame(
            [(t, int(cached_query(f"SELECT COUNT(*) AS n FROM `{t}`")["n"][0]), len(cols))
             for t, cols in tables.items()],
            columns=["table", "rows", "columns"],
        )
        st.dataframe(counts, hide_index=True)
        def one(name):  # companies -> company, products -> product
            return name[:-3] + "y" if name.endswith("ies") else name.rstrip("s")
        st.markdown("**Relationships**\n" + "\n".join(f"- one {one(rt)} has many {t}" for t, _, rt, _ in links))
    with right:
        st.subheader("A look at the data")
        table = st.selectbox("Table", list(tables))
        st.dataframe(cached_query(f"SELECT * FROM `{table}` LIMIT 5"), hide_index=True)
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
                st.dataframe(cached_query(ex["sql"]), hide_index=True)

# ----------------------------------------------------------------- The code
with code_tab_:
    code_tab.render(SYSTEM, run_query, API_KEY)
