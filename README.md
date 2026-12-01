# AI database demos

Two small Streamlit apps for a database course (Fall 2026):

| Folder | App | What it shows |
|---|---|---|
| [`sql-chat/`](sql-chat/) | Ask the database | A question in plain English → Claude writes SQL → **you review and edit it** → a check → it runs on a read-only MySQL account |
| [`rag/`](rag/) | Ask the product guides | Retrieval-augmented generation: retrieve the passages closest in meaning, answer **only** from them, with citations |

Each app has tabs that explain itself: example questions, the data, how it works, and the code.

## Run locally

```bash
cd sql-chat            # or: cd rag
pip install -r requirements.txt
cp .env.example .env   # fill in your own values; never commit .env
streamlit run app.py
```

## Deploy on Streamlit Community Cloud

Main file: `sql-chat/app.py` or `rag/app.py`. Put the settings from `.env.example` into the
app's **Settings → Secrets** (TOML), never into the repository. Both apps also accept a
visitor's own Anthropic API key in the page; it is kept only for that browser session.

The code is maintained in the course's private repository and mirrored here.
