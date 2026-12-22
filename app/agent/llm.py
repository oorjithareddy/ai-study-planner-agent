"""
Gemini access. Everything here returns None when no key is set or a call fails,
and every caller has a rule-based alternative, so the app always works.
"""

from __future__ import annotations

import logging
from functools import lru_cache

from pydantic import BaseModel

from app import config

log = logging.getLogger(__name__)


def available() -> bool:
    return bool(config.GEMINI_API_KEY)


@lru_cache(maxsize=4)
def chat_model(model: str | None = None):
    from langchain_google_genai import ChatGoogleGenerativeAI

    return ChatGoogleGenerativeAI(
        model=model or config.GEMINI_MODEL,
        google_api_key=config.GEMINI_API_KEY,
        timeout=config.GEMINI_TIMEOUT,
        max_retries=1,
    )


def _models():
    names = [config.GEMINI_MODEL]
    if config.GEMINI_FALLBACK_MODEL and config.GEMINI_FALLBACK_MODEL not in names:
        names.append(config.GEMINI_FALLBACK_MODEL)
    return names


def message_text(message) -> str:
    content = message.content
    if isinstance(content, str):
        return content.strip()
    return "".join(p if isinstance(p, str) else p.get("text", "") for p in content).strip()


def write(prompt: str) -> str | None:
    """Plain text answer, or None."""
    if not available():
        return None
    for name in _models():
        try:
            return message_text(chat_model(name).invoke(prompt)) or None
        except Exception as error:
            log.warning("Gemini (%s) failed: %s", name, type(error).__name__)
    return None


def structured(prompt: str, schema: type[BaseModel]):
    """Answer that matches a Pydantic schema, or None."""
    if not available():
        return None
    for name in _models():
        try:
            return chat_model(name).with_structured_output(schema).invoke(prompt)
        except Exception as error:
            log.warning("Gemini (%s) structured call failed: %s", name, type(error).__name__)
    return None


def with_tools(messages: list, tools: list):
    """One step of a tool-calling conversation, or None."""
    if not available():
        return None
    for name in _models():
        try:
            return chat_model(name).bind_tools(tools).invoke(messages)
        except Exception as error:
            log.warning("Gemini (%s) tool call failed: %s", name, type(error).__name__)
    return None
