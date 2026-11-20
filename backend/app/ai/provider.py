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
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Protocol
from urllib.parse import urlsplit

from ..config import Settings
from .guards import MAX_SOURCE_CHARS
from .prompts import MASTER_RULES, build_user_prompt

DEFAULT_TIMEOUT = 20.0

# base_url defaults; the model is always explicit in configuration so a silent
# upgrade to a bigger, pricier model is impossible.
DEFAULT_BASE_URLS = {
    "openai": "https://api.openai.com/v1",
    "deepseek": "https://api.deepseek.com/v1",
    "groq": "https://api.groq.com/openai/v1",
    "openrouter": "https://openrouter.ai/api/v1",
    "together": "https://api.together.xyz/v1",
}

SUPPORTED_PROVIDERS = tuple(DEFAULT_BASE_URLS)
DISABLED_PROVIDERS = {"", "none", "off", "disabled"}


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
    ) -> None:
        self.name = name
        self.endpoint = base_url.rstrip("/") + "/chat/completions"
        self.api_key = api_key
        self.model = model
        self.timeout = timeout
        self.max_tokens = max_tokens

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
        self, system: str, user: str, *, max_tokens: int | None = None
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
            timeout=self.timeout,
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
        body = json.dumps(
            {
                "model": self.model,
                "temperature": 0.1,
                # An explicit ceiling: a reasoning model that is allowed to think
                # without a budget outlives the 45s provider / 60s function limit.
                "max_tokens": max_tokens or self.max_tokens,
                "messages": messages,
            }
        ).encode("utf-8")

        try:
            request = urllib.request.Request(
                self.endpoint,
                data=body,
                method="POST",
                headers={
                    "Content-Type": "application/json",
                    "Authorization": f"Bearer {self.api_key}",
                },
            )
            with _OPENER.open(request, timeout=timeout or self.timeout) as response:
                raw = response.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as exc:  # status is safe to report; body is not
            code = "auth_error" if exc.code in (401, 403) else f"provider_http_{exc.code}"
            return "", code
        except TimeoutError:
            # A timeout is not an outage. Saying "unreachable" sent volunteers to
            # check their connection while the model was simply still thinking.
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
    if not settings.ai_api_key.strip() or not settings.ai_model.strip():
        return NoopTranslator(code="provider_not_configured")

    base_url = (settings.ai_base_url or DEFAULT_BASE_URLS[provider]).strip()
    if urlsplit(base_url).scheme not in {"http", "https"}:
        # A URL without http(s):// would raise inside urlopen; refuse it here and
        # let the status endpoint say why, instead of failing on the first CV.
        return NoopTranslator(code="provider_bad_base_url")
    return OpenAICompatTranslator(
        name=provider,
        base_url=base_url,
        api_key=settings.ai_api_key,
        model=settings.ai_model,
        timeout=settings.ai_timeout,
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
