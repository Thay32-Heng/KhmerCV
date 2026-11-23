"""Translation providers behind one narrow interface.

Only OpenAI-compatible ``/chat/completions`` endpoints are implemented, because
that single shape covers OpenAI, DeepSeek, Groq, OpenRouter, and Together without
adding an SDK dependency to the Vercel bundle. Standard library only: the API
must stay deployable on a serverless filesystem.

Every failure is returned as a code, never raised into a request handler, so a
provider outage produces "nothing was generated" instead of a 500.
"""

from __future__ import annotations

import http.client
import json
import logging
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Protocol
from urllib.parse import urlsplit
from uuid import uuid4

from ..config import Settings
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


class _RefuseRedirects(urllib.request.HTTPRedirectHandler):
    """Never follow a redirect: it would re-send the bearer key to a new host."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[override]
        raise urllib.error.HTTPError(req.full_url, code, "redirect refused", headers, fp)


_OPENER = urllib.request.build_opener(_RefuseRedirects)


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
    ) -> None:
        self.name = name
        self.endpoint = base_url.rstrip("/") + "/chat/completions"
        self.api_key = api_key.strip().strip('"').strip("'")
        self.model = model
        self.timeout = timeout
        self.max_tokens = max_tokens
        self.extra_headers = extra_headers or {}

    def translate(self, field_key: str, source: str, mode: str) -> ProviderResult:
        if len(source) > MAX_SOURCE_CHARS:
            return ProviderResult(ok=False, code="source_too_long", provider=self.name)

        content, code = self._post(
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
        content, code = self._post(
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

    def _post(
        self,
        messages: list[dict[str, str]],
        *,
        timeout: float | None = None,
        max_tokens: int | None = None,
    ) -> tuple[str, str]:
        """POST one chat completion. Returns ``(content, error_code)``."""
        uses_gpt_oss = self.name == "groq" and self.model.startswith("openai/gpt-oss-")
        request_messages = messages
        if uses_gpt_oss:
            # Groq recommends putting GPT-OSS instructions in the user message.
            # This model also returns reasoning separately; suppress it so only
            # the requested JSON/text reaches the existing response parser.
            instructions = "\n\n".join(
                message["content"] for message in messages if message["role"] == "system"
            )
            tasks = [message["content"] for message in messages if message["role"] != "system"]
            request_messages = [
                {"role": "user", "content": "\n\n".join([instructions, *tasks])}
            ]

        token_limit = max_tokens or self.max_tokens
        body_data = {
            "model": self.model,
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
                    raw_body = exc.read().decode("utf-8", "replace")
                except Exception:
                    raw_body = ""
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
        "detail": "" if configured else getattr(translator, "code", "provider_disabled"),
    }
