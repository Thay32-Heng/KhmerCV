"""Translation providers behind one narrow interface.

Only OpenAI-compatible ``/chat/completions`` endpoints are implemented, because
that single shape covers OpenAI, DeepSeek, Groq, OpenRouter, and Together without
adding an SDK dependency to the Vercel bundle. Standard library only: the API
must stay deployable on a serverless filesystem.

Every failure is returned as a code, never raised into a request handler, so a
provider outage produces "nothing was generated" instead of a 500.
"""

from __future__ import annotations

import base64
import http.client
import json
import logging
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any, Protocol, cast
from urllib.parse import urlsplit
from uuid import uuid4

from ..config import Settings
from ..util import utcnow_iso
from .guards import MAX_SOURCE_CHARS
from .prompts import MASTER_RULES, build_user_prompt

logger = logging.getLogger("khmercv.ai")

DEFAULT_TIMEOUT = 20.0

# base_url defaults; the model is always explicit in configuration so a silent
# upgrade to a bigger, pricier model is impossible.
DEFAULT_BASE_URLS = {
    "openai": "https://api.openai.com/v1",
    "gemini": "https://generativelanguage.googleapis.com/v1beta/openai",
    "deepseek": "https://api.deepseek.com/v1",
    "groq": "https://api.groq.com/openai/v1",
    "openrouter": "https://openrouter.ai/api/v1",
    "together": "https://api.together.xyz/v1",
    "opencode-go": "https://opencode.ai/inference/go/openai/v1",
}

SUPPORTED_PROVIDERS = tuple(DEFAULT_BASE_URLS)
DISABLED_PROVIDERS = {"", "none", "off", "disabled"}
# Go requires a stable session for routing and prompt-cache reuse. Keep one for
# this backend process rather than generating a new route for every CV field.
_OPENCODE_SESSION_ID = f"ses_{uuid4().hex}"

# "Busy" is worth a second model; "refused" is not. A retired gateway or a bad key
# fails identically on any model, so retrying it only wastes the timeout budget.
RETRYABLE_CODES = {
    "provider_http_429",
    "provider_http_500",
    "provider_http_502",
    "provider_http_503",
    "provider_http_504",
}


class _RefuseRedirects(urllib.request.HTTPRedirectHandler):
    """Never follow a redirect: it would re-send the bearer key to a new host."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[override]
        raise urllib.error.HTTPError(req.full_url, code, "redirect refused", headers, fp)


_OPENER = urllib.request.build_opener(_RefuseRedirects)

# Bodies say why far better than a status code: "gateway_retired" and "proxy key
# required" are both 5xx/401, and only one of them is fixable in this codebase.
_ERROR_HINTS = (
    ("gateway_retired", "provider_retired"),
    ("gateway was removed", "provider_retired"),
    ("proxy key required", "provider_key_required"),
)

# A 401 only means "your key is wrong" when the body says so. An account
# suspension or a model the key may not use also answers 401, and those keep
# their body so the admin can read what actually happened.
_KEY_REJECTION_WORDS = (
    "api key",
    "api_key",
    "apikey",
    "invalid key",
    "incorrect key",
    "unauthorized",
    "authentication",
    "unauthenticated",
)


def _error_hint(status: int, body: bytes) -> str:
    """Map a provider's own JSON body to a code a human can act on.

    ``body`` is the bytes already read by the caller: reading the ``HTTPError``
    a second time returns nothing, which is how a plain 401 used to fall through
    to ``provider_http_401-{"error":"invalid_api_key"}`` instead of ``auth_error``.
    """
    try:
        text = body.decode("utf-8", "replace").lower()
    except Exception:  # noqa: BLE001 - a body is diagnostic, never essential
        text = ""
    # The body is more specific than the status: a proxy-key wall also answers
    # 401, and it must not be reported as a wrong API key.
    for needle, code in _ERROR_HINTS:
        if needle in text:
            return code
    # Re-worded proxy walls ("Proxy API key required") would otherwise match
    # "api key" below and tell the admin to re-paste a key that is not theirs.
    if status == 401 and "proxy" in text:
        return "provider_key_required"
    if status == 401 and any(word in text for word in _KEY_REJECTION_WORDS):
        return "auth_error"
    return ""



@dataclass(frozen=True)
class ProviderResult:
    """Outcome of one translation attempt. Never carries secrets."""

    ok: bool
    text: str = ""
    code: str = ""
    provider: str = "none"


class Translator(Protocol):
    name: str

    def translate(self, field_key: str, source: str, mode: str) -> ProviderResult: ...


class NoopTranslator:
    """The default. Makes no network call and generates nothing."""

    name = "none"

    def __init__(self, code: str = "provider_disabled") -> None:
        self.code = code

    def translate(self, field_key: str, source: str, mode: str) -> ProviderResult:
        return ProviderResult(ok=False, code=self.code, provider=self.name)


def _extract_english(content: str) -> tuple[str, str]:
    """Pull the JSON contract out of a chat completion. Empty text = refused."""
    text = content.strip()
    if text.startswith("```"):
        text = text.strip("`")
        if text.lower().startswith("json"):
            text = text[4:]
        text = text.strip()
    try:
        payload = json.loads(text)
    except json.JSONDecodeError:
        return "", "malformed_response"
    if not isinstance(payload, dict):
        return "", "malformed_response"
    if payload.get("refused") is True:
        return "", "provider_refused"
    english = payload.get("english")
    if not isinstance(english, str) or not english.strip():
        return "", "empty_result"
    return english.strip(), ""


class OpenAICompatTranslator:
    """POSTs to ``{base_url}/chat/completions`` with the Master Rules."""

    def __init__(
        self,
        *,
        name: str,
        base_url: str,
        api_key: str,
        model: str,
        timeout: float = DEFAULT_TIMEOUT,
        max_tokens: int = 4096,
        extra_headers: dict[str, str] | None = None,
        reasoning_effort: str = "",
        fallback_model: str = "",
    ) -> None:
        self.name = name
        self.endpoint = base_url.rstrip("/") + "/chat/completions"
        self.api_key = api_key.strip().strip('"').strip("'")
        self.model = model
        self.timeout = timeout
        self.max_tokens = max_tokens
        self.extra_headers = extra_headers or {}
        # Gemini answers "return one JSON object" with a sentence of reasoning
        # unless this is lowered, which the importer then rejects as malformed.
        self.reasoning_effort = reasoning_effort
        # A free tier answers 503 "high demand" at random. One named second model
        # is the difference between "try again later" and a working import.
        self.fallback_model = fallback_model

    def translate(self, field_key: str, source: str, mode: str) -> ProviderResult:
        if len(source) > MAX_SOURCE_CHARS:
            return ProviderResult(ok=False, code="source_too_long", provider=self.name)

        content, code = self._post_resilient(
            [
                {"role": "system", "content": MASTER_RULES},
                {"role": "user", "content": build_user_prompt(field_key, source, mode)},
            ],
            # One field answers in seconds; keeping this short means a hung call
            # cannot hold the wizard for the whole import budget.
            timeout=min(self.timeout, 20.0),
            # A field translation is one short paragraph; a reasoning model must
            # not spend the whole timeout thinking about it.
            max_tokens=min(self.max_tokens, 900),
        )
        if code:
            return ProviderResult(ok=False, code=code, provider=self.name)

        english, guard = _extract_english(content)
        if guard:
            return ProviderResult(ok=False, code=guard, provider=self.name)
        return ProviderResult(ok=True, text=english, provider=self.name)

    def complete_json(
        self,
        system: str,
        user: str,
        *,
        max_tokens: int | None = None,
        timeout: float | None = None,
    ) -> tuple[dict | None, str]:
        """One JSON-shaped completion, used by the importer and the CV writer.

        Returns ``(payload, code)``. A provider error is a code, never an exception,
        and a response that is not a single JSON object is ``malformed_response``.

        ``max_tokens`` lets a caller whose answer is known to be short (a paragraph,
        a skills note) refuse to pay for the full row budget.
        """
        content, code = self._post_resilient(
            [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            # A whole row is a much bigger request than one field: give it the
            # configured budget instead of the short per-field one.
            timeout=timeout or self.timeout,
            max_tokens=max_tokens or self.max_tokens,
        )
        if code:
            return None, code

        text = content.strip()
        if text.startswith("```"):
            text = text.strip("`")
            if text.lower().startswith("json"):
                text = text[4:]
            text = text.strip()
        try:
            payload = json.loads(text)
        except json.JSONDecodeError:
            return None, "malformed_response"
        if not isinstance(payload, dict):
            return None, "malformed_response"
        return payload, ""

    def read_images(
        self,
        system: str,
        user: str,
        images: list[bytes],
        *,
        max_tokens: int | None = None,
        timeout: float | None = None,
    ) -> tuple[str, str]:
        """One vision completion over ordered JPEG pages.

        Used by the CV importer when a document has no selectable text (a scan
        or a phone photo). Same provider, auth and retry path as translation;
        only the message content shape differs.
        """
        if not images:
            return "", "no_images"
        parts: list[dict[str, Any]] = [{"type": "text", "text": user}]
        for image in images:
            parts.append(
                {
                    "type": "image_url",
                    "image_url": {
                        "url": "data:image/jpeg;base64,"
                        + base64.b64encode(image).decode("ascii")
                    },
                }
            )
        return self._post_resilient(
            [
                {"role": "system", "content": system},
                {"role": "user", "content": parts},
            ],
            timeout=timeout or self.timeout,
            max_tokens=max_tokens or self.max_tokens,
        )

    def _post_resilient(
        self,
        messages: list[dict[str, Any]],
        *,
        timeout: float | None = None,
        max_tokens: int | None = None,
    ) -> tuple[str, str]:
        """One attempt, then one attempt on the fallback model when the provider
        says "busy" rather than "wrong". Both attempts share one timeout budget."""
        budget = timeout if timeout is not None else self.timeout
        deadline = time.monotonic() + budget
        content, code = self._post(
            messages, timeout=budget, max_tokens=max_tokens
        )
        if not code or code not in RETRYABLE_CODES or not self.fallback_model:
            return content, code
        if self.fallback_model == self.model:
            return content, code
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return "", "provider_timeout"
        return self._post(
            messages,
            timeout=remaining,
            max_tokens=max_tokens,
            model=self.fallback_model,
        )

    def _post(
        self,
        messages: list[dict[str, Any]],
        *,
        timeout: float | None = None,
        max_tokens: int | None = None,
        model: str | None = None,
    ) -> tuple[str, str]:
        """POST one chat completion. Returns ``(content, error_code)``."""
        active_model = model or self.model
        uses_gpt_oss = self.name == "groq" and active_model.startswith("openai/gpt-oss-")
        request_messages: list[dict[str, Any]] = messages
        if uses_gpt_oss:
            # Groq recommends putting GPT-OSS instructions in the user message.
            # This model also returns reasoning separately; suppress it so only
            # the requested JSON/text reaches the existing response parser.
            instructions = "\n\n".join(
                str(message["content"])
                for message in messages
                if message["role"] == "system"
            )
            tasks = [
                str(message["content"])
                for message in messages
                if message["role"] != "system"
            ]
            request_messages = [
                {"role": "user", "content": "\n\n".join([instructions, *tasks])}
            ]

        token_limit = max_tokens or self.max_tokens
        body_data: dict[str, object] = {
            "model": active_model,
            "messages": request_messages,
            **({} if self.name == "gemini" else {"temperature": 0.1}),
        }
        if self.name == "groq":
            # Groq supports max_completion_tokens; max_tokens is deprecated.
            body_data["max_completion_tokens"] = token_limit
        else:
            body_data["max_tokens"] = token_limit
        if uses_gpt_oss:
            body_data["reasoning_effort"] = "low"
            body_data["include_reasoning"] = False
        elif self.reasoning_effort:
            body_data["reasoning_effort"] = self.reasoning_effort
        body = json.dumps(body_data).encode("utf-8")

        budget = timeout or self.timeout
        deadline = time.monotonic() + budget
        try:
            request = urllib.request.Request(
                self.endpoint,
                data=body,
                method="POST",
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json",
                    "Accept": "application/json",
                    "User-Agent": "KhmerCV/1.0",
                    **self.extra_headers,
                },
            )
        except (OSError, ValueError):
            return "", "provider_unreachable"
        raw = ""
        for attempt in range(2):
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return "", "provider_timeout"
            try:
                with _OPENER.open(request, timeout=remaining) as response:
                    raw = response.read().decode("utf-8", "replace")
                break
            except urllib.error.HTTPError as exc:
                # Gemini documents 503 as temporary service overload. Retry once
                # with a short backoff, staying within the original call budget.
                if exc.code == 503 and attempt == 0 and remaining > 1.25:
                    time.sleep(1.0)
                    continue
                try:
                    raw_bytes = exc.read()
                except Exception:
                    raw_bytes = b""
                hint = _error_hint(exc.code, raw_bytes)
                if not hint and raw_bytes:
                    try:
                        parsed = json.loads(raw_bytes.decode("utf-8", "replace"))
                    except (OSError, ValueError):
                        parsed = {}
                    if isinstance(parsed, dict):
                        err = parsed.get("error")
                        err_code = (
                            err if isinstance(err, str) else err.get("code") if isinstance(err, dict) else ""
                        )
                        if err_code == "gateway_retired":
                            hint = "provider_retired"
                if hint:
                    return "", hint
                raw_body = raw_bytes.decode("utf-8", "replace")
                body_snippet = raw_body[:300].strip()
                if self.api_key:
                    body_snippet = body_snippet.replace(self.api_key, "[REDACTED]")
                logger.error("Provider HTTP %d: %s", exc.code, body_snippet)
                code = f"provider_http_{exc.code}" + (f"-{body_snippet}" if body_snippet else "")
                return "", code
            except TimeoutError:
                return "", "provider_timeout"
            except urllib.error.URLError as exc:
                if isinstance(getattr(exc, "reason", None), TimeoutError):
                    return "", "provider_timeout"
                return "", "provider_unreachable"
            except (OSError, ValueError):
                # ValueError covers a schemeless or malformed base URL pasted into .env.
                return "", "provider_unreachable"
            except http.client.IncompleteRead:
                return "", "malformed_response"

        try:
            envelope = json.loads(raw)
            content = envelope["choices"][0]["message"]["content"]
        except (json.JSONDecodeError, KeyError, IndexError, TypeError):
            return "", "malformed_response"
        if isinstance(content, list):
            # Some OpenAI-compatible vision endpoints answer with content parts
            # instead of one string; keep the text parts in order.
            content = "".join(
                str(part.get("text", ""))
                for part in content
                if isinstance(part, dict)
            )
        if not isinstance(content, str):
            return "", "malformed_response"
        return content, ""


def build_translator(settings: Settings) -> Translator:
    """Build the configured provider, or the inert one when anything is missing."""
    provider = (settings.ai_provider or "").strip().lower()
    if provider in DISABLED_PROVIDERS:
        return NoopTranslator()
    if provider not in SUPPORTED_PROVIDERS:
        return NoopTranslator(code="provider_unknown")
    api_key = settings.ai_api_key.strip().strip('"').strip("'")
    model = settings.ai_model.strip().strip('"').strip("'")
    if not api_key or not model:
        return NoopTranslator(code="provider_not_configured")

    base_url = (settings.ai_base_url or DEFAULT_BASE_URLS[provider]).strip().strip('"').strip("'")
    parsed_base_url = urlsplit(base_url)
    if (
        parsed_base_url.scheme not in {"http", "https"}
        or not parsed_base_url.netloc
        or parsed_base_url.query
        or parsed_base_url.fragment
    ):
        # Refuse malformed API roots here instead of turning them into a provider
        # authentication error on the first CV.
        return NoopTranslator(code="provider_bad_base_url")
    extra_headers = (
        {
            "x-opencode-session": _OPENCODE_SESSION_ID,
        }
        if provider == "opencode-go"
        else None
    )
    return OpenAICompatTranslator(
        name=provider,
        base_url=base_url,
        api_key=api_key,
        model=model,
        timeout=settings.ai_timeout,
        extra_headers=extra_headers,
        max_tokens=settings.ai_max_tokens,
        reasoning_effort=settings.ai_reasoning_effort,
        fallback_model=settings.ai_fallback_model,
    )


def translator_status(settings: Settings) -> dict[str, object]:
    """Configuration health for ``GET /api/ai/status`` — never returns the key."""
    translator = build_translator(settings)
    configured = not isinstance(translator, NoopTranslator)
    return {
        "provider": translator.name,
        "configured": configured,
        "model": settings.ai_model if configured else "",
        "timeout_seconds": settings.ai_timeout,
        "reasoning_effort": settings.ai_reasoning_effort,
        "detail": "" if configured else getattr(translator, "code", "provider_disabled"),
    }


# One cached measurement per endpoint. A status probe is a real provider call, so
# a busy status page must not become a busy supplier account.
PROBE_TTL_SECONDS = 120.0
_probe_cache: dict[tuple[str, str], tuple[float, dict[str, object]]] = {}


def probe_provider(settings: Settings, *, force: bool = False) -> dict[str, object]:
    """Configuration health plus one tiny live call.

    Configuration alone is not evidence: a provider can be fully configured and
    retired at the same time, which is exactly what happened on 2026-11-26.
    """
    status = translator_status(settings)
    built = build_translator(settings)
    if isinstance(built, NoopTranslator):
        return {
            **status,
            "ok": False,
            "code": status["detail"] or "provider_disabled",
            "latency_ms": 0,
            "checked_at": utcnow_iso(),
            "cached": False,
        }

    # Only the live provider exposes an endpoint and a raw ``_post``; the inert one
    # returned above, so this narrowing is safe and explicit for the type checker.
    translator = cast(OpenAICompatTranslator, built)
    cache_key = (translator.endpoint, translator.model)
    now = time.monotonic()
    cached = _probe_cache.get(cache_key)
    if cached is not None and not force and now - cached[0] < PROBE_TTL_SECONDS:
        return {**cached[1], "cached": True}

    started = time.monotonic()
    _, code = translator._post(
        [{"role": "user", "content": "Reply with the single word: OK"}],
        # A probe that outlives a page load is useless: fail fast and say so.
        timeout=min(settings.ai_timeout, 12.0),
        # Gemini's reasoning tokens count against max_tokens; 8 can be consumed
        # before it emits content, making a healthy endpoint look malformed.
        max_tokens=128,
    )
    result: dict[str, object] = {
        **status,
        "ok": not code,
        "code": code,
        "latency_ms": int((time.monotonic() - started) * 1000),
        "checked_at": utcnow_iso(),
        "endpoint_host": urlsplit(translator.endpoint).netloc,
        "cached": False,
    }
    _probe_cache[cache_key] = (now, result)
    return result
