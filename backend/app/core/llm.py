"""Gemini client with retry/backoff on rate limits and clean token accounting.

Every agent node talks to the model ONLY through the two functions at the bottom:
    llm_text(messages)               -> (text, tokens)
    llm_structured(Schema, messages) -> (parsed_pydantic_object, tokens)

Why a wrapper: (1) free-tier 429s are normal, not exceptional, so retrying with
exponential backoff must be automatic; (2) structured-output calls hide token usage
unless you ask for the raw message (`include_raw=True`), and the classify/grade
nodes would otherwise report 0 tokens; (3) one choke point is easy to fake in tests.
"""
import asyncio
import logging
import random
import re
import socket
import time
from functools import lru_cache
from typing import TypeVar

import httpx
from langchain_core.messages import BaseMessage
from langchain_google_genai import ChatGoogleGenerativeAI
from pydantic import BaseModel

from app.core.config import settings

log = logging.getLogger(__name__)
T = TypeVar("T", bound=BaseModel)


class LLMError(RuntimeError):
    """The model could not be reached or returned unusable output after all retries."""


@lru_cache
def get_llm() -> ChatGoogleGenerativeAI:
    if not settings.gemini_api_key or not settings.llm_model:
        raise LLMError("GEMINI_API_KEY and LLM_MODEL must be set in backend/.env")
    return ChatGoogleGenerativeAI(
        model=settings.llm_model,
        google_api_key=settings.gemini_api_key,
        temperature=settings.llm_temperature,
        timeout=settings.llm_timeout_seconds,
        # We do our own retrying (below) so we control backoff and can count attempts.
        max_retries=0,
    )


# ---------------------------------------------------------------- retry logic
_RETRYABLE_CODES = {408, 429, 500, 502, 503, 504}
_RETRYABLE_NAMES = ("ResourceExhausted", "ServiceUnavailable", "DeadlineExceeded", "InternalServerError", "TooManyRequests")
_RETRYABLE_TEXT = ("429", "resource_exhausted", "rate limit", "quota", "overloaded", "unavailable", "timed out", "timeout")


def _is_retryable(exc: Exception) -> bool:
    code = getattr(exc, "code", None) or getattr(exc, "status_code", None)
    if isinstance(code, int) and code in _RETRYABLE_CODES:
        return True
    if any(n in type(exc).__name__ for n in _RETRYABLE_NAMES):
        return True
    return any(t in str(exc).lower() for t in _RETRYABLE_TEXT)


def _server_suggested_delay(exc: Exception) -> float:
    """Gemini 429s often say 'Please retry in 12.3s'. Honour it when present."""
    m = re.search(r"retry[^0-9]{0,30}(\d+(?:\.\d+)?)\s*s", str(exc), re.IGNORECASE)
    return float(m.group(1)) if m else 0.0


# ------------------------------------------------------ transient network errors
# DNS blips, connection resets and timeouts (e.g. Windows "[Errno 11001] getaddrinfo failed")
# are not rate limits: they get their own short fixed schedule. 3 waits = 4 attempts in total.
NETWORK_BACKOFF_SECONDS = (2.0, 5.0, 10.0)
_NETWORK_TYPES = (httpx.TimeoutException, httpx.NetworkError, httpx.RemoteProtocolError,
                  socket.gaierror, ConnectionError, TimeoutError)
_NETWORK_NAMES = ("ConnectError", "ConnectTimeout", "ReadTimeout", "ReadError", "WriteError", "PoolTimeout",
                  "RemoteProtocolError", "gaierror", "ServerDisconnectedError", "ClientConnectorError")
_NETWORK_TEXT = ("getaddrinfo failed", "name or service not known", "temporary failure in name resolution",
                 "nodename nor servname", "connection refused", "connection reset", "connection aborted",
                 "network is unreachable", "server disconnected", "remote end closed")


def _is_network_error(exc: BaseException) -> bool:
    """True for transient connectivity failures. Walks the __cause__/__context__ chain
    because client libraries often wrap the real httpx/socket error."""
    seen: set[int] = set()
    cur: BaseException | None = exc
    while cur is not None and id(cur) not in seen:
        seen.add(id(cur))
        if (isinstance(cur, _NETWORK_TYPES) or type(cur).__name__ in _NETWORK_NAMES
                or any(t in str(cur).lower() for t in _NETWORK_TEXT)):
            return True
        cur = cur.__cause__ or cur.__context__
    return False


# Client-side pacing so we mostly avoid 429s instead of recovering from them.
_pace_lock = asyncio.Lock()
_last_call = 0.0


async def _pace() -> None:
    global _last_call
    gap = settings.llm_min_interval_seconds
    if gap <= 0:
        return
    async with _pace_lock:  # one waiter at a time keeps spacing correct under concurrency
        wait = _last_call + gap - time.monotonic()
        if wait > 0:
            await asyncio.sleep(wait)
        _last_call = time.monotonic()


async def _call_with_retry(make_call):
    """Run `make_call()` (an async factory), retrying transient failures with backoff.

    Two independent budgets:
      * rate limits / 5xx   -> exponential backoff, up to settings.llm_max_retries retries
      * network / DNS / timeouts -> waits of NETWORK_BACKOFF_SECONDS (2s, 5s, 10s), up to 4 attempts
    Every attempt, retries included, goes through _pace() first, so LLM_MIN_INTERVAL_SECONDS
    still spaces calls out and a retry can't push you into a 429.
    """
    last_exc: Exception | None = None
    api_retries = net_retries = attempts = 0
    while True:
        await _pace()
        attempts += 1
        try:
            return await make_call()
        except LLMError:
            raise
        except Exception as exc:
            last_exc = exc
            if _is_network_error(exc):
                if net_retries >= len(NETWORK_BACKOFF_SECONDS):
                    break
                delay = NETWORK_BACKOFF_SECONDS[net_retries] + random.uniform(0, 0.5)
                net_retries += 1
                log.warning("LLM network error (%s); retry %d/%d in %.1fs",
                            type(exc).__name__, net_retries, len(NETWORK_BACKOFF_SECONDS), delay)
            elif _is_retryable(exc):
                if api_retries >= settings.llm_max_retries:
                    break
                # Exponential backoff with jitter: 2s, 4s, 8s... (jitter prevents several
                # waiting requests from all retrying at the same instant).
                delay = min(settings.llm_backoff_base_seconds * (2**api_retries), settings.llm_backoff_max_seconds)
                delay = max(delay, _server_suggested_delay(exc)) + random.uniform(0, 1)
                api_retries += 1
                log.warning("LLM call failed (%s); retry %d in %.1fs", type(exc).__name__, api_retries, delay)
            else:
                break
            await asyncio.sleep(delay)
    raise LLMError(f"LLM call failed after {attempts} attempt(s): {type(last_exc).__name__}: {last_exc}") from last_exc


# ------------------------------------------------------------ token accounting
def tokens_from(message: BaseMessage | None) -> int:
    """Read total tokens from an AIMessage's usage_metadata (0 if unavailable)."""
    usage = getattr(message, "usage_metadata", None) or {}
    total = usage.get("total_tokens")
    if total is None:
        total = (usage.get("input_tokens") or 0) + (usage.get("output_tokens") or 0)
    return int(total or 0)


# ------------------------------------------------------------------ public API
def _flatten_text(content) -> str:
    """Gemini can return content as a plain string or a list of typed parts."""
    if isinstance(content, str):
        return content
    parts = []
    for part in content or []:
        if isinstance(part, str):
            parts.append(part)
        elif isinstance(part, dict) and part.get("type") == "text":
            parts.append(part.get("text", ""))
    return "".join(parts)


async def llm_text(messages: list[BaseMessage]) -> tuple[str, int]:
    """Free-text completion. Returns (text, total_tokens)."""
    msg = await _call_with_retry(lambda: get_llm().ainvoke(messages))
    return _flatten_text(msg.content).strip(), tokens_from(msg)


async def llm_structured(schema: type[T], messages: list[BaseMessage]) -> tuple[T, int]:
    """Structured output validated by a Pydantic schema. Returns (object, total_tokens).

    include_raw=True returns {"raw": AIMessage, "parsed": obj|None, "parsing_error": ...};
    the raw message is the only place token usage lives for structured calls.
    """
    runnable = get_llm().with_structured_output(schema, include_raw=True)
    result = await _call_with_retry(lambda: runnable.ainvoke(messages))
    tokens = tokens_from(result.get("raw"))
    parsed = result.get("parsed")
    if parsed is None:
        raise LLMError(f"Model returned output that did not match {schema.__name__}: {result.get('parsing_error')}")
    return parsed, tokens
