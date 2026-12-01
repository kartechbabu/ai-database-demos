"""The Claude call for the RAG demo.

The API key comes from a .env file next to this file (see .env.example).
"""
from pathlib import Path

import anthropic
from dotenv import load_dotenv

# Read the .env file that sits next to this script, wherever Streamlit is started from.
load_dotenv(Path(__file__).with_name(".env"))

# The current Claude Opus model. Low effort keeps answers fast enough for a live demo.
MODEL = "claude-opus-5-5"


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
    serves many browser sessions at once.
    """
    client = anthropic.Anthropic(api_key=api_key) if api_key else anthropic.Anthropic()
    return client.beta.messages.create(**build_request(system, question, effort))


def ask_claude(system, question, effort="low", api_key=None):
    """Send one question to Claude and return the text of its answer."""
    try:
        response = ask_claude_raw(system, question, effort, api_key)
    except anthropic.AuthenticationError:
        return "The API key was rejected. Check the key, or clear the box to use the class key."
    except anthropic.RateLimitError:
        return "Too many requests right now. Wait a few seconds and try again."
    if response.stop_reason == "refusal":
        return "Claude declined to answer this question."
    # The reply can hold several blocks (for example, thinking); keep only the text.
    return "".join(block.text for block in response.content if block.type == "text")
