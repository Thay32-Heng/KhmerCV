"""Contract tests for Step 3: the provider seam and its guards.

The point of these tests is that a bad provider can never put an invented fact on
a CV: every failure path must return ``unavailable`` with a reason.
"""

from __future__ import annotations

import http.server
import io
import json
import threading
import urllib.error
from dataclasses import replace

import pytest

from app.ai.guards import validate_english
from app.ai import provider as provider_module
from app.ai.provider import (
    OpenAICompatTranslator,
    ProviderResult,
    build_translator,
    translator_status,
)
from app.config import Settings, settings
from app.translation import generate_translation

HOTEL_KHMER = "ធ្វើសន្តិសុខនៅសណ្ឋាគារ ២ឆ្នាំ មើលឡាន និងការពារភ្ញៀវ"
UNMATCHED_KHMER = "គ្រូបង្រៀនភាសាអង់គ្លេសនៅសាលាឯកជន"


class FakeTranslator:
    """A provider that answers exactly what the test tells it to."""

    name = "fake"

    def __init__(self, text: str = "", code: str = "") -> None:
        self.text = text
        self.code = code
        self.calls: list[tuple[str, str, str]] = []

    def translate(self, field_key: str, source: str, mode: str) -> ProviderResult:
        self.calls.append((field_key, source, mode))
        if self.code:
            return ProviderResult(ok=False, code=self.code, provider=self.name)
        return ProviderResult(ok=True, text=self.text, provider=self.name)


def test_good_result_is_labelled_ai_and_unapproved() -> None:
    provider = FakeTranslator(text="Worked as a hotel security guard for two years.")

    result, message = generate_translation(
        "experience:x", HOTEL_KHMER, "Professional", translator=provider
    )

    assert result.result_type == "ai"
    assert result.is_demo_output is False
    assert result.source_snapshot == HOTEL_KHMER
    assert "needs-review" in message


def test_provider_that_leaves_khmer_is_rejected() -> None:
    provider = FakeTranslator(text="Worked as សន្តិសុខ for two years.")

    result, message = generate_translation("experience:x", HOTEL_KHMER, translator=provider)

    assert result.result_type == "unavailable"
    assert result.english_result == ""
    assert "Khmer" in message


def test_dropped_number_is_rejected() -> None:
    provider = FakeTranslator(text="Worked as a hotel security guard.")

    result, message = generate_translation("experience:x", HOTEL_KHMER, translator=provider)

    assert result.result_type == "unavailable"
    assert "number" in message.lower()
    assert "2" in message


def test_number_written_as_a_word_is_accepted() -> None:
    provider = FakeTranslator(text="Worked as a hotel security guard for two years.")

    result, _ = generate_translation("experience:x", HOTEL_KHMER, translator=provider)

    assert result.result_type == "ai"


def test_compound_word_number_is_accepted() -> None:
    provider = FakeTranslator(text="Handled twenty-one calls per day.")

    result, _ = generate_translation("contact-position", "២១ ការហៅ", translator=provider)

    assert result.result_type == "ai"


def test_a_changed_number_is_not_hidden_inside_a_bigger_one() -> None:
    provider = FakeTranslator(text="Supervised 15 staff.")

    result, message = generate_translation("contact-position", "ក្រុម ៥ នាក់", translator=provider)

    assert result.result_type == "unavailable"
    assert "5" in message


def test_a_year_does_not_satisfy_a_two_year_duration() -> None:
    provider = FakeTranslator(text="Worked in 2020 at a hotel.")

    result, _ = generate_translation("experience:x", "ធ្វើការ ២ ឆ្នាំ", translator=provider)

    assert result.result_type == "unavailable"


def test_thousands_separator_is_treated_as_the_same_number() -> None:
    provider = FakeTranslator(text="Managed a budget of 1,000 USD.")

    result, _ = generate_translation("contact-position", "ថវិកា ១០០០ ដុល្លារ", translator=provider)

    assert result.result_type == "ai"


def test_leading_zero_in_a_date_is_not_a_false_rejection() -> None:
    provider = FakeTranslator(text="Started on 5 May 2019.")

    result, _ = generate_translation(
        "contact-position", "ចាប់ផ្តើម ០៥/២០១៩", translator=provider
    )

    assert result.result_type == "ai"


def test_a_scaled_word_does_not_satisfy_a_bare_number() -> None:
    provider = FakeTranslator(text="Managed five hundred staff.")

    result, message = generate_translation("contact-position", "ក្រុម ៥ នាក់", translator=provider)

    assert result.result_type == "unavailable"
    assert "5" in message


def test_a_scaled_word_matches_the_scaled_number() -> None:
    provider = FakeTranslator(text="Managed five hundred staff.")

    result, _ = generate_translation("contact-position", "ក្រុម ៥០០ នាក់", translator=provider)

    assert result.result_type == "ai"


def test_an_absurdly_long_number_cannot_crash_the_guard() -> None:
    huge = "1" * 5000

    ok, code = validate_english(f"Worked {huge} shifts", "ក" * 700, "contact-position")

    # No exception, and a source without numbers is not blocked by provider noise.
    assert ok is True
    assert code == ""


def test_malformed_comma_is_not_merged_into_a_different_number() -> None:
    provider = FakeTranslator(text="Total 1000 items.")

    result, _ = generate_translation("contact-position", "សរុប ១,០០", translator=provider)

    assert result.result_type == "unavailable"


def test_names_are_romanised_when_the_provider_answers() -> None:
    provider = FakeTranslator(text="Sokha Chan")

    result, message = generate_translation("contact-name", "សុខា ចាន់", translator=provider)

    assert result.result_type == "ai"
    assert result.english_result == "Sokha Chan"
    assert provider.calls[0][0] == "contact-name"
    assert "needs-review" in message


def test_provider_failure_is_reported_not_raised() -> None:
    provider = FakeTranslator(code="provider_unreachable")

    result, message = generate_translation("experience:x", HOTEL_KHMER, translator=provider)

    assert result.result_type == "unavailable"
    assert "could not be reached" in message


def test_auth_error_says_so_without_leaking_the_key() -> None:
    provider = FakeTranslator(code="provider_http_401")

    result, message = generate_translation("experience:x", HOTEL_KHMER, translator=provider)

    assert result.result_type == "unavailable"
    assert "API key" in message
    assert "sk-" not in message


def test_offline_mode_still_serves_a_documented_sample() -> None:
    class Disabled:
        name = "none"

        def translate(self, field_key: str, source: str, mode: str) -> ProviderResult:
            return ProviderResult(ok=False, code="provider_disabled", provider="none")

    result, message = generate_translation(
        "experience:x", HOTEL_KHMER, translator=Disabled(), allow_sample=True
    )

    assert result.result_type == "prototype"
    assert "not a real translation" in message


def test_offline_sample_is_not_returned_without_opt_in() -> None:
    class Disabled:
        name = "none"

        def translate(self, field_key: str, source: str, mode: str) -> ProviderResult:
            return ProviderResult(ok=False, code="provider_disabled", provider="none")

    result, message = generate_translation("experience:x", HOTEL_KHMER, translator=Disabled())

    # A failed provider call must never silently write a sample over English the
    # volunteer may already have typed for this field.
    assert result.result_type == "unavailable"
    assert "Nothing was generated" in message


def test_offline_mode_without_a_sample_generates_nothing() -> None:
    class Disabled:
        name = "none"

        def translate(self, field_key: str, source: str, mode: str) -> ProviderResult:
            return ProviderResult(ok=False, code="provider_disabled", provider="none")

    result, message = generate_translation("experience:x", UNMATCHED_KHMER, translator=Disabled())

    assert result.result_type == "unavailable"
    assert "Nothing was generated" in message


def test_source_over_the_limit_is_refused_before_any_call() -> None:
    provider = FakeTranslator(text="whatever")
    huge = "ក" * 4001

    result, message = generate_translation("experience:x", huge, translator=provider)

    assert result.result_type == "unavailable"
    assert provider.calls == []
    assert "too long" in message


@pytest.mark.parametrize(
    ("text", "code"),
    [
        ("", "empty_result"),
        ("**Professional** summary", "markdown_in_result"),
        ("....", "not_english"),
        ("Sokha 123", "name_not_a_name"),
    ],
)
def test_guard_rejects_known_failure_modes(text: str, code: str) -> None:
    field = "contact-name" if code.startswith("name_") else "contact-position"
    ok, guard_code = validate_english(text, "អត្ថបទ", field)

    assert ok is False
    assert guard_code == code


def _configured(*, ai_base_url: str = "https://api.deepseek.com/v1") -> Settings:
    return replace(
        settings,
        ai_provider="deepseek",
        ai_api_key="sk-live-test",
        ai_model="deepseek-chat",
        ai_base_url=ai_base_url,
    )


def test_a_schemeless_base_url_degrades_to_inert_instead_of_raising() -> None:
    configured = _configured(ai_base_url="api.deepseek.com/v1")

    translator = build_translator(configured)
    status = translator_status(configured)

    assert translator.name == "none"
    assert status["configured"] is False
    assert status["detail"] == "provider_bad_base_url"


def test_a_base_url_with_tracking_query_is_rejected_as_misconfigured() -> None:
    configured = _configured(
        ai_base_url="https://api.groq.com/openai/v1?utm_source=chatgpt.com"
    )

    translator = build_translator(configured)
    status = translator_status(configured)

    assert translator.name == "none"
    assert status["configured"] is False
    assert status["detail"] == "provider_bad_base_url"


def test_a_broken_endpoint_returns_a_code_instead_of_raising() -> None:
    translator = OpenAICompatTranslator(
        name="deepseek",
        base_url="api.deepseek.com/v1",
        api_key="sk-live-test",
        model="deepseek-chat",
        timeout=1,
    )

    result = translator.translate("contact-position", "អត្ថបទ", "Professional")

    assert result.ok is False
    assert result.code == "provider_unreachable"
    assert "sk-live-test" not in result.code


def test_provider_retries_one_temporary_503(monkeypatch) -> None:
    translator = OpenAICompatTranslator(
        name="gemini",
        base_url="https://generativelanguage.googleapis.com/v1beta/openai/",
        api_key="test-key",
        model="gemini-3.8-flash",
        timeout=3,
    )
    calls = 0

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return None

        def read(self) -> bytes:
            content = json.dumps({"english": "Sok Dara"})
            return json.dumps({"choices": [{"message": {"content": content}}]}).encode()

    def fake_open(_request, timeout):
        nonlocal calls
        calls += 1
        if calls == 1:
            body = json.dumps({"error": {"code": 503, "status": "UNAVAILABLE"}}).encode()
            raise urllib.error.HTTPError(
                translator.endpoint,
                503,
                "Service Unavailable",
                {},
                io.BytesIO(body),
            )
        return FakeResponse()

    monkeypatch.setattr(provider_module._OPENER, "open", fake_open)
    content, code = translator._post([{"role": "user", "content": "test"}])

    assert code == ""
    assert json.loads(content)["english"] == "Sok Dara"
    assert calls == 2


def test_groq_gpt_oss_uses_supported_request_shape(monkeypatch) -> None:
    translator = OpenAICompatTranslator(
        name="groq",
        base_url="https://api.groq.com/openai/v1",
        api_key="test-key",
        model="openai/gpt-oss-120b",
    )
    seen: dict[str, object] = {}

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return None

        def read(self) -> bytes:
            return json.dumps(
                {"choices": [{"message": {"content": json.dumps({"english": "OK"})}}]}
            ).encode()

    def fake_open(request, timeout):
        seen.update(json.loads(request.data.decode()))
        return FakeResponse()

    monkeypatch.setattr(provider_module._OPENER, "open", fake_open)
    content, code = translator._post(
        [
            {"role": "system", "content": "Return JSON only."},
            {"role": "user", "content": "Translate this."},
        ],
        max_tokens=123,
    )

    assert code == ""
    assert json.loads(content)["english"] == "OK"
    assert seen["max_completion_tokens"] == 123
    assert "max_tokens" not in seen
    assert seen["reasoning_effort"] == "low"
    assert seen["include_reasoning"] is False
    assert seen["messages"] == [{"role": "user", "content": "Return JSON only.\n\nTranslate this."}]


def test_status_never_contains_the_api_key() -> None:
    configured = _configured()

    payload = json.dumps(translator_status(configured))

    assert "sk-live-test" not in payload
    assert "api_key" not in payload


def test_opencode_go_sends_its_client_and_stable_session_headers(monkeypatch) -> None:
    configured = replace(
        _configured(),
        ai_provider="opencode-go",
        ai_base_url="https://opencode.ai/inference/go/openai/v1",
        ai_model="glm-5.3-flash",
    )
    translator = build_translator(configured)
    assert isinstance(translator, OpenAICompatTranslator)
    seen: dict[str, str] = {}

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return None

        def read(self) -> bytes:
            content = json.dumps({"english": "Production assistant"})
            return json.dumps({"choices": [{"message": {"content": content}}]}).encode()

    def fake_open(request, timeout):
        seen.update({key.lower(): value for key, value in request.header_items()})
        return FakeResponse()

    monkeypatch.setattr(provider_module._OPENER, "open", fake_open)
    content, code = translator._post([{"role": "user", "content": "test"}])

    assert code == ""
    assert json.loads(content)["english"] == "Production assistant"
    assert seen["user-agent"].lower() == "khmercv/1.0"
    assert seen["x-opencode-session"].startswith("ses_")


class _ChatCompletionsHandler(http.server.BaseHTTPRequestHandler):
    """A stand-in for any OpenAI-compatible endpoint. No network, no key needed."""

    def do_POST(self) -> None:
        length = int(self.headers.get("content-length", "0"))
        body = json.loads(self.rfile.read(length))
        self.assert_model_seen = body.get("model")
        english = json.dumps({"english": "Worked as a guard for two years.", "notes": "", "refused": False})
        envelope = json.dumps({"choices": [{"message": {"content": english}}]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(envelope)))
        self.end_headers()
        self.wfile.write(envelope)

    def log_message(self, format: str, *args: object) -> None:
        return


def test_openai_compatible_round_trip_is_parsed_and_guarded() -> None:
    server = http.server.HTTPServer(("127.0.0.1", 0), _ChatCompletionsHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        translator = OpenAICompatTranslator(
            name="local",
            base_url=f"http://127.0.0.1:{server.server_port}/v1",
            api_key="sk-live-test",
            model="test-model",
            timeout=5,
        )
        result, message = generate_translation(
            "experience:x", HOTEL_KHMER, translator=translator
        )
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)

    assert result.result_type == "ai", message
    assert result.english_result == "Worked as a guard for two years."
    assert result.is_demo_output is False


def test_a_slow_provider_is_reported_as_a_timeout_not_an_outage(monkeypatch) -> None:
    """A volunteer sent to check their connection cannot fix a slow model."""
    translator = OpenAICompatTranslator(
        name="deepseek",
        base_url="https://api.deepseek.com/v1",
        api_key="sk-live-test",
        model="deepseek-chat",
        timeout=1,
    )

    def too_slow(*_args, **_kwargs):
        raise TimeoutError("timed out")

    monkeypatch.setattr(provider_module._OPENER, "open", too_slow)

    result = translator.translate("contact-position", "អត្ថបទ", "Professional")

    assert result.ok is False
    assert result.code == "provider_timeout"


def test_the_row_budget_is_sent_as_max_tokens(monkeypatch) -> None:
    """An uncapped reasoning model outlives the 45s provider / 60s function limit."""
    seen: list[dict] = []
    translator = OpenAICompatTranslator(
        name="deepseek",
        base_url="https://api.deepseek.com/v1",
        api_key="sk-live-test",
        model="deepseek-chat",
        timeout=5,
        max_tokens=2048,
    )

    def fake_post(_self, _messages, *, timeout=None, max_tokens=None):
        seen.append({"timeout": timeout, "max_tokens": max_tokens})
        return '{"english": "Production assistant"}', ""

    monkeypatch.setattr(OpenAICompatTranslator, "_post", fake_post)

    translator.complete_json("system", "user")
    translator.translate("contact-position", "អត្ថបទ", "Professional")

    assert seen[0]["max_tokens"] == 2048
    assert seen[1]["max_tokens"] == 900


def test_outgoing_provider_request_headers_and_url_and_key_strip(monkeypatch) -> None:
    captured_req = []

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return None

        def read(self) -> bytes:
            content = json.dumps({"choices": [{"message": {"content": "ok"}}]})
            return content.encode()

    def fake_open(request, timeout):
        captured_req.append(request)
        return FakeResponse()

    monkeypatch.setattr(provider_module._OPENER, "open", fake_open)

    translator = OpenAICompatTranslator(
        name="groq",
        base_url="https://api.groq.com/openai/v1///",
        api_key='  \n"gsk-secret-key"\n  ',
        model="openai/gpt-oss-120b",
        timeout=10,
    )

    assert translator.endpoint == "https://api.groq.com/openai/v1/chat/completions"
    assert translator.api_key == "gsk-secret-key"

    translator._post([{"role": "user", "content": "hello"}])

    assert len(captured_req) == 1
    req = captured_req[0]
    assert req.full_url == "https://api.groq.com/openai/v1/chat/completions"
    headers = {k.lower(): v for k, v in req.header_items()}
    assert headers["user-agent"] == "KhmerCV/1.0"
    assert headers["accept"] == "application/json"
    assert headers["content-type"] == "application/json"
    assert headers["authorization"] == "Bearer gsk-secret-key"


def test_provider_http_error_handling_logs_and_returns_status_and_body_without_secret(
    monkeypatch, caplog
) -> None:
    import logging
    import io

    api_key = "gsk-super-secret"
    body_text = "Access denied by Cloudflare (error 1020)"

    class FakeHTTPError(urllib.error.HTTPError):
        def __init__(self):
            super().__init__(
                "https://api.groq.com/openai/v1/chat/completions",
                403,
                "Forbidden",
                {},
                io.BytesIO(f"{body_text} secret={api_key}".encode("utf-8")),
            )

    def fake_open_err(request, timeout):
        raise FakeHTTPError()

    monkeypatch.setattr(provider_module._OPENER, "open", fake_open_err)

    translator = OpenAICompatTranslator(
        name="groq",
        base_url="https://api.groq.com/openai/v1",
        api_key=api_key,
        model="openai/gpt-oss-120b",
        timeout=10,
    )

    with caplog.at_level(logging.ERROR):
        content, code = translator._post([{"role": "user", "content": "hello"}])

    assert content == ""
    assert code.startswith("provider_http_403-")
    assert body_text in code
    assert api_key not in code
    assert "[REDACTED]" in code

    # Verify log output
    log_text = caplog.text
    assert "403" in log_text
    assert body_text in log_text
    assert api_key not in log_text
    assert "Authorization" not in log_text

    # Verify message_for in import_cv and translation
    from app.import_cv import message_for as import_msg_for
    from app.translation import _message_for as trans_msg_for

    msg1 = import_msg_for(code)
    assert "403" in msg1
    assert body_text in msg1
    assert api_key not in msg1

    msg2 = trans_msg_for(code)
    assert "403" in msg2
    assert body_text in msg2
    assert api_key not in msg2

