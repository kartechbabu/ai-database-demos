"""The Claude call for the RAG demo.

The API key comes from a .env file next to this file (see .env.example).
"""
import logging
import re
from pathlib import Path

import anthropic
from dotenv import load_dotenv

# Read the .env file that sits next to this script, wherever Streamlit is started from.
load_dotenv(Path(__file__).with_name(".env"))

# Details of failures go to the terminal (or the Cloud log), never to the page.
log = logging.getLogger("rag")

# The current Claude Opus model. Low effort keeps answers fast enough for a live demo.
MODEL = "claude-opus-5-5"

# A question longer than this is refused before any call (it would only cost more).
MAX_QUESTION_CHARS = 500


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
