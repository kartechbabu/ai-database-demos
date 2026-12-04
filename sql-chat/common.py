"""Helpers for the SQL chat demo: the database connection and the Claude call.

Settings come from a .env file next to this file (see .env.example):
DB_HOST, DB_PORT, DB_USER, DB_PASSWORD, DB_NAME and ANTHROPIC_API_KEY.
Use a READ-ONLY database account (the class account itom6265_student):
it is the last line of defense if a bad query ever gets through.
"""
import logging
import os
import re
import time
from pathlib import Path

import anthropic
import mysql.connector
from dotenv import load_dotenv
from mysql.connector.constants import ClientFlag

# Read the .env file that sits next to this script, wherever Streamlit is started from.
load_dotenv(Path(__file__).with_name(".env"))

# Details of failures go to the terminal (or the Cloud log), never to the page.
log = logging.getLogger("sql_chat")

# The current Claude Opus model. Low effort keeps answers fast enough for a live demo.
MODEL = "claude-opus-5-5"

# A question longer than this is refused before any call (it would only cost more).
MAX_QUESTION_CHARS = 500


def connect(attempts=3):
    """Open a connection to MySQL with the settings from .env.

    A refused or dropped connection attempt (errors 2003, 2013) is tried again, up to
    three times in all: no query has been sent yet, so trying again repeats nothing.
    """
    for attempt in range(1, attempts + 1):
        try:
            return connect_once()
        except mysql.connector.Error as err:
            if attempt == attempts or getattr(err, "errno", None) not in (2003, 2013):
                raise
            log.info("Connection attempt %d failed (error %s); trying again.", attempt, err.errno)
            time.sleep(0.5 * attempt)


def connect_once():
    """One connection attempt, then the 5-second limit for the session."""
    settings = dict(
        host=os.environ["DB_HOST"],
        port=int(os.environ["DB_PORT"]),
        user=os.environ["DB_USER"],
        password=os.environ["DB_PASSWORD"],
        database=os.environ["DB_NAME"],
        # Give up after 10 seconds if the server does not answer the connection,
        # and after 15 seconds if it stops sending a result.
        connection_timeout=10,
        read_timeout=15,
        # Exactly one statement per call: without this flag the server refuses
        # "SELECT 1; SELECT 2" (and the connector's DELIMITER scripts) as a syntax error.
        client_flags=[-ClientFlag.MULTI_STATEMENTS],
        allow_local_infile=False,
    )
    # Optional: verify the server's certificate and host name (see README, "TLS").
    if os.environ.get("DB_SSL_CA"):
        settings.update(ssl_ca=os.environ["DB_SSL_CA"], ssl_verify_cert=True, ssl_verify_identity=True)
    conn = mysql.connector.connect(**settings)
    try:
        cursor = conn.cursor()
        # Stop any single query after 5 seconds (milliseconds; SELECT statements only).
        cursor.execute("SET SESSION max_execution_time = 5000")
        cursor.close()
    except Exception:
        conn.close()
        raise
    return conn


def describe_db_error(err):
    """A sentence for the page. MySQL's own message for a refused query; a plain
    sentence for connection problems, whose messages can contain the server address."""
    errno = getattr(err, "errno", None)
    # Server errors are numbered 1000-1999 and 3000+ (syntax, unknown column, the 5-second
    # limit is 3024); 2000-2999 are the client's own connection errors.
    if errno is not None and errno >= 1000 and not 2000 <= errno < 3000:
        return f"MySQL refused the query: {getattr(err, 'msg', '') or err}"
    log.warning("Database problem: %r", err)  # full details in the terminal only
    return "The database could not be reached just now. Try again in a moment."


def check_key(raw):
    """Check the key typed into the page. Returns (key or None, problem or None).

    Empty box -> (None, None): use the class key. A malformed key is refused with a
    message (it is never sent anywhere, and the class key is NOT used instead).
    """
    key = (raw or "").strip()
    if not key:
        return None, None
    if not key.startswith("sk-ant-"):
        return None, "That does not look like an Anthropic key (they start with sk-ant-)."
    if len(key) > 300 or not re.fullmatch(r"sk-ant-[A-Za-z0-9_\-]+", key):
        return None, "That key contains spaces or characters an Anthropic key never has. Paste it again."
    return key, None


def check_question(question):
    """Return a problem with the question, or None if it may be sent."""
    if not question.strip():
        return "Type a question first."
    if len(question) > MAX_QUESTION_CHARS:
        return f"Questions are limited to {MAX_QUESTION_CHARS} characters (this one has {len(question)})."
    return None


def build_request(system, question, effort="low"):
    """The exact arguments sent to the Claude Messages API."""
    return {
        "model": MODEL,
        "max_tokens": 4000,
        "system": system,
        "messages": [{"role": "user", "content": question}],
        "output_config": {"effort": effort},
        # If the model declines a request, let the API retry it on a fallback model.
        "betas": ["server-side-fallback-2026-07-01"],
        "fallbacks": "default",
    }


def ask_claude_raw(system, question, effort="low", api_key=None):
    """Send one request and return Claude's full response object (blocks, usage, stop reason).

    api_key: a student's own key from the page, or None to use ANTHROPIC_API_KEY from .env.
    It is passed in on every call (never stored in this module), because one running app
    serves many browser sessions at once. Errors are NOT caught here: call call_claude().
    """
    client = anthropic.Anthropic(api_key=api_key) if api_key else anthropic.Anthropic()
    return client.beta.messages.create(**build_request(system, question, effort))


def call_claude(system, question, effort="low", api_key=None):
    """ask_claude_raw() with every failure turned into a short sentence.

    Returns (response, None) on success or (None, problem). The error itself is never
    shown on the page: some errors repeat what was sent, which can include the key.
    """
    try:
        response = ask_claude_raw(system, question, effort, api_key)
    except anthropic.AuthenticationError:
        return None, "The API key was rejected. Check the key, or clear the box to use the class key."
    except anthropic.RateLimitError:
        return None, "Too many requests right now. Wait a few seconds and try again."
    except anthropic.APIError as err:  # connection problems, an overloaded server, ...
        log.warning("Claude call failed: %s", type(err).__name__)
        return None, f"Claude could not answer just now ({type(err).__name__}). Try again in a moment."
    except Exception as err:  # anything else, for example a malformed header value
        log.warning("Claude call failed: %s", type(err).__name__)
        return None, "Claude could not be called just now. Try again in a moment."
    if response.stop_reason == "refusal":
        return None, "Claude declined to answer this question."
    return response, None


def ask_claude(system, question, effort="low", api_key=None):
    """Send one question to Claude. Returns (answer text, None) or (None, problem)."""
    response, problem = call_claude(system, question, effort, api_key)
    if problem:
        return None, problem
    # The reply can hold several blocks (for example, thinking); keep only the text.
    return "".join(block.text for block in response.content if block.type == "text"), None


def extract_sql(reply):
    """Pull the query out of a ```sql ... ``` block, or return None if Claude wrote no query
    (for example, when it explains that the data cannot answer the question)."""
    match = re.search(r"```(?:sql)?\s*(.*?)```", reply, re.DOTALL | re.IGNORECASE)
    return match.group(1).strip() if match else None
