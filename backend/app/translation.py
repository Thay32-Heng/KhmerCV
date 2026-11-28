"""Local translation foundation.

There is no AI provider. A result is returned only when the volunteer's exact
Khmer text matches one of the documented prototype samples in this file. Every
result stays "Needs review" until a volunteer approves that exact binding.

Candidate names are deliberately excluded: the volunteer must confirm the
English spelling, so no sample is ever produced for ``contact-name``.
"""

from __future__ import annotations

import re
from functools import lru_cache

from .ai.guards import MAX_SOURCE_CHARS, validate_english
from .ai.provider import Translator, build_translator
from .config import settings
from .schemas import CVOut, TranslationWrite
from .util import clean

UNAVAILABLE_MESSAGE = (
    "Nothing was generated for this text. Write the English yourself, or keep the Khmer "
    "text and review it with the candidate."
)

NAME_NOT_TRANSLATED_MESSAGE = (
    "Candidate names are never translated automatically. Type the English spelling the "
    "candidate confirms, then approve it."
)

ACTIVE_MODES = ("Translate Only", "Professional", "Detailed")

_EDGE_PUNCTUATION = re.compile(r"[។.!]+$")
_SPACES = re.compile(r"\s+")


def normalize_source(value: str) -> str:
    return _EDGE_PUNCTUATION.sub("", _SPACES.sub(" ", (value or "").strip()))


_EXPERIENCE_SAMPLES = [
    {
        "matches": ["ធ្វើសន្តិសុខនៅសណ្ឋាគារ ២ឆ្នាំ មើលឡាន និងការពារភ្ញៀវ"],
        "translate": "Worked in hotel security for two years, monitored vehicles, and protected guests.",
        "professional": (
            "Worked as a hotel security guard for two years.\n"
            "Monitored vehicles and helped protect hotel guests."
        ),
        "detailed": (
            "Worked as a hotel security guard for two years.\n"
            "Monitored vehicles at the hotel.\n"
            "Helped protect hotel guests."
        ),
    },
    {
        "matches": [
            "ធ្វើការជាជំនួយការសេវាអតិថិជននៅមជ្ឈមណ្ឌលគាំទ្រទន្លេ។ ទទួលសំណួររបស់ភ្ញៀវ "
            "កត់ត្រាព័ត៌មាន និងបញ្ជូនសំណើទៅក្រុមការងារ"
        ],
        "translate": (
            "Worked as a customer service assistant, responded to customer questions, "
            "recorded information, and forwarded requests to the team."
        ),
        "professional": (
            "Responded to customer questions.\n"
            "Recorded customer information.\n"
            "Forwarded requests to the appropriate team."
        ),
        "detailed": (
            "Responded to customer questions.\n"
            "Recorded customer information.\n"
            "Forwarded customer requests to the appropriate team."
        ),
    },
    {
        "matches": [
            "ធ្វើការជាជំនួយការរដ្ឋបាលនៅក្រុមហ៊ុនគំរូមេគង្គ។ រៀបចំឯកសារ កំណត់ពេលប្រជុំ "
            "និងជួយការងារការិយាល័យប្រចាំថ្ងៃ"
        ],
        "translate": (
            "Worked as an administrative assistant, organized documents, scheduled meetings, "
            "and supported daily office work."
        ),
        "professional": (
            "Organized office documents.\n"
            "Scheduled meetings.\n"
            "Supported daily office administration."
        ),
        "detailed": (
            "Organized office documents.\n"
            "Scheduled meetings.\n"
            "Supported daily office administration."
        ),
    },
]

_CONTACT_SAMPLES: dict[str, list[dict[str, object]]] = {
    "contact-position": [
        {"matches": ["ជំនួយការសេវាអតិថិជន"], "result": "Customer Service Assistant"},
        {"matches": ["ជំនួយការរដ្ឋបាល"], "result": "Administrative Assistant"},
    ],
    "contact-address": [
        {
            "matches": ["អាសយដ្ឋានគំរូ រាជធានីភ្នំពេញ"],
            "result": "Fictional address, Phnom Penh",
        }
    ],
}


def resolve_source(cv: CVOut, field_key: str) -> str | None:
    """The exact Khmer snapshot a field key is bound to, or None if unknown."""
    if field_key == "contact-name":
        return clean(cv.name_km)
    if field_key == "contact-position":
        return clean(cv.position_km)
    if field_key == "contact-address":
        return clean(cv.address_km)
    if field_key == "contact-profile":
        return clean(cv.profile_km)
    if field_key.startswith("experience:"):
        experience_id = field_key.split(":", 1)[1]
        for experience in cv.experiences:
            if experience.id == experience_id:
                return clean(experience.description_km)
    return None


def prototype_sample(field_key: str, source: str, mode: str = "Professional") -> TranslationWrite:
    """Return a clearly-labelled prototype result, or an honest 'unavailable'."""
    if field_key == "contact-name":
        return TranslationWrite(
            source_snapshot="",
            english_result="",
            result_type="unavailable",
            is_demo_output=False,
        )

    normalized = normalize_source(source)
    if not normalized:
        return TranslationWrite(
            source_snapshot="",
            english_result="",
            result_type="unavailable",
            is_demo_output=False,
        )

    if field_key in _CONTACT_SAMPLES:
        for sample in _CONTACT_SAMPLES[field_key]:
            if normalized in sample["matches"]:  # type: ignore[operator]
                return TranslationWrite(
                    source_snapshot=source,
                    english_result=str(sample["result"]),
                    result_type="prototype",
                    is_demo_output=True,
                )
        return TranslationWrite(
            source_snapshot="",
            english_result="",
            result_type="unavailable",
            is_demo_output=False,
        )

    if field_key.startswith("experience:"):
        for sample in _EXPERIENCE_SAMPLES:
            if normalized in sample["matches"]:  # type: ignore[operator]
                selected = mode if mode in ACTIVE_MODES else "Professional"
                key = {
                    "Translate Only": "translate",
                    "Detailed": "detailed",
                }.get(selected, "professional")
                return TranslationWrite(
                    source_snapshot=source,
                    english_result=str(sample[key]),
                    result_type="prototype",
                    is_demo_output=True,
                )
        return TranslationWrite(
            source_snapshot="",
            english_result="",
            result_type="unavailable",
            is_demo_output=False,
        )

    return TranslationWrite(
        source_snapshot="",
        english_result="",
        result_type="unavailable",
        is_demo_output=False,
    )


# --------------------------------------------------------------------------
# Step 3: provider-backed generation
# --------------------------------------------------------------------------

AI_PROVIDER_MESSAGES = {
    "provider_disabled": (
        "No AI provider is configured on this deployment. Nothing was generated — write "
        "the English yourself, or ask an administrator to finish the AI settings."
    ),
    "provider_not_configured": (
        "An AI provider is named but its API key or model is missing. Nothing was "
        "generated. Finish KHMERCV_AI_* in the environment, or write the English yourself."
    ),
    "provider_unknown": (
        "KHMERCV_AI_PROVIDER is not a supported provider. Nothing was generated."
    ),
    "provider_bad_base_url": (
        "KHMERCV_AI_BASE_URL must be an HTTP(S) base URL without query parameters "
        "or a fragment. Nothing was generated."
    ),
    "provider_unreachable": (
        "The AI provider could not be reached. Nothing was generated, and the Khmer "
        "text was not changed. Try again later."
    ),
    "provider_timeout": (
        "The AI provider did not answer in time. Nothing was generated, and no text "
        "was changed. Try again, or shorten the text if it is very long."
    ),
    "auth_error": (
        "The AI provider rejected the API key. Nothing was generated."
    ),
    "provider_retired": (
        "The AI provider has retired this endpoint — it answered that the gateway was "
        "removed. Nothing was generated. An administrator must point "
        "KHMERCV_AI_BASE_URL at the provider's current address."
    ),
    "provider_key_required": (
        "The AI provider now requires its own proxy key and rejected ours. Nothing was "
        "generated. An administrator must update KHMERCV_AI_API_KEY."
    ),
    "provider_refused": (
        "The AI provider refused this text as too unclear to translate safely. "
        "Write the English yourself and review it with the candidate."
    ),
    "malformed_response": (
        "The AI provider returned a response that did not match the required format. "
        "Nothing was generated."
    ),
    "empty_result": "The AI provider returned no English text. Nothing was generated.",
    "khmer_left_in_result": (
        "The generated result still contained Khmer text, so it was rejected. "
        "Nothing was saved. Write the English yourself."
    ),
    "markdown_in_result": (
        "The generated result contained formatting characters, so it was rejected. "
        "Nothing was saved."
    ),
    "not_english": "The generated result was not English, so it was rejected. Nothing was saved.",
    "name_not_a_name": (
        "The generated name did not look like a name (digits, formatting, or too "
        "many words), so it was rejected. Type the spelling yourself."
    ),
    "result_too_long": (
        "The generated result was much longer than the source, so it was rejected "
        "as a possible fabrication. Nothing was saved."
    ),
    "source_too_long": (
        "This Khmer text is too long to send to a provider in one request. "
        "Split the duty list or write the English yourself."
    ),
    "name_never_translated": NAME_NOT_TRANSLATED_MESSAGE,
}


@lru_cache(maxsize=1)
def default_translator() -> Translator:
    """The provider named by the environment, or the inert one."""
    return build_translator(settings)


def _message_for(code: str) -> str:
    if code.startswith("numbers_missing"):
        numbers = code.partition(":")[2].replace(",", ", ")
        return (
            f"The generated result dropped or changed the number(s) {numbers}, so it was "
            "rejected. Nothing was saved. Write the English yourself and check the dates."
        )
    if code.startswith("provider_http_401"):
        detail = ""
        for sep in ("-", ":"):
            if sep in code:
                detail = code.split(sep, 1)[1].strip()
                break
        detail_msg = f" ({detail})" if detail else ""
        return (
            f"The AI provider returned HTTP 401{detail_msg}. Its API key was not accepted. "
            "Check that the key belongs to the selected provider, then restart the backend."
        )
    if code.startswith("provider_http_403"):
        detail = ""
        for sep in ("-", ":"):
            if sep in code:
                detail = code.split(sep, 1)[1].strip()
                break
        detail_msg = f" ({detail})" if detail else ""
        return (
            f"The AI provider returned HTTP 403{detail_msg}. The provider denied access. "
            "Check whether the key is active and whether your Groq organization allows "
            "this model."
        )
    if code.startswith("provider_http_"):
        raw = code.removeprefix("provider_http_")
        status = raw
        detail = ""
        for sep in ("-", ":"):
            if sep in raw:
                status, detail = raw.split(sep, 1)
                detail = detail.strip()
                break
        detail_msg = f" ({detail})" if detail else ""
        if status == "400":
            return (
                f"The AI provider rejected the request (HTTP 400{detail_msg}). Check the "
                "configured Gemini model and retry; nothing was generated."
            )
        if status == "503":
            return (
                f"The AI provider is temporarily unavailable (HTTP 503{detail_msg}). "
                "The request was retried once; this is a provider capacity issue, "
                "not a problem with the CV text. Try again shortly."
            )
        return (
            f"The AI provider returned HTTP {status}{detail_msg}. Nothing was generated. "
            "Try again later, or write the English yourself."
        )
    return AI_PROVIDER_MESSAGES.get(code, AI_PROVIDER_MESSAGES["provider_unreachable"])


def _unavailable_message(code: str) -> str:
    return _message_for(code)


def message_for(code: str) -> str:
    """Public wrapper: the same wording the wizard shows, for status endpoints."""
    return _message_for(code)


def generate_translation(
    field_key: str,
    source: str,
    mode: str = "Professional",
    translator: Translator | None = None,
    allow_sample: bool = False,
) -> tuple[TranslationWrite, str]:
    """Generate English for one exact Khmer snapshot.

    Returns ``(result, message)``. When anything is off — no provider, provider
    failure, or a failed guard — the result is ``unavailable`` and the message
    says so; a partial or suspicious result is never returned.

    ``allow_sample`` is the only way the offline prototype sample can be returned
    from here. It is opt-in so a failed provider call can never quietly replace a
    volunteer's own English with a sample.

    The candidate's name is the one place a personal name may be generated: it is
    romanised, and the volunteer still has to confirm the spelling.
    """
    normalized = normalize_source(source)
    if not normalized:
        return (
            TranslationWrite(result_type="unavailable", is_demo_output=False),
            "Enter the Khmer text first. Nothing was generated.",
        )
    if len(source) > MAX_SOURCE_CHARS:
        return (
            TranslationWrite(result_type="unavailable", is_demo_output=False),
            _message_for("source_too_long"),
        )

    chosen = mode if mode in ACTIVE_MODES else "Professional"
    provider = translator if translator is not None else default_translator()
    outcome = provider.translate(field_key, source, chosen)

    if not outcome.ok:
        if allow_sample and outcome.code in {"provider_disabled", "provider_not_configured"}:
            # Explicit opt-in only: a matched sample is still better than an empty
            # box, and it is labelled as a sample. Never triggered implicitly.
            sample = prototype_sample(field_key, source, chosen)
            if sample.result_type == "prototype" and sample.english_result.strip():
                return (
                    sample,
                    (
                        "No AI provider is configured. A documented prototype sample was "
                        "matched to this exact Khmer text; it is not a real translation and "
                        "needs review."
                    ),
                )
        return (
            TranslationWrite(result_type="unavailable", is_demo_output=False),
            _unavailable_message(outcome.code),
        )

    ok, guard_code = validate_english(outcome.text, source, field_key)
    if not ok:
        return (
            TranslationWrite(result_type="unavailable", is_demo_output=False),
            _unavailable_message(guard_code),
        )

    return (
        TranslationWrite(
            source_snapshot=source,
            english_result=outcome.text,
            result_type="ai",
            is_demo_output=False,
        ),
        (
            "Generated English for this exact Khmer text. It stays needs-review until a "
            "volunteer approves it."
        ),
    )

