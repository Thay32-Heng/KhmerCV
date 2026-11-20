"""One-off translation for fields that have no Khmer/English pair.

Education and short-course lines are single-language columns: a volunteer types
Khmer into the same box the CV prints, so the English has to replace it in place.
This route translates one string and returns it — it never writes a CV. The
frontend keeps the Khmer original as the binding snapshot and the save path
persists it, so "Show original" survives a reload.

Everything else (guards, provider choice, messages) is the same seam the field
translations use, including the rule that a suspicious result is refused rather
than returned.
"""

from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel, Field

from ..ai.guards import KHMER, MAX_SOURCE_CHARS
from ..translation import AI_PROVIDER_MESSAGES, generate_translation
from ..util import clean

router = APIRouter(prefix="/api", tags=["translation"])

# The keys `app.ai.prompts` knows how to describe to the model.
KINDS = (
    "education-institution",
    "education-field",
    "education-description",
    "certificate-name",
    "certificate-organization",
)
DEFAULT_KIND = "education-description"


class TranslateRequest(BaseModel):
    text: str = Field(default="", max_length=MAX_SOURCE_CHARS * 2)
    kind: str = DEFAULT_KIND
    mode: str = "Professional"


@router.post("/translate")
def translate_text(payload: TranslateRequest) -> dict:
    """Translate one Khmer string to English. Never touches a stored CV."""
    kind = payload.kind if payload.kind in KINDS else DEFAULT_KIND
    source = clean(payload.text)
    if not source:
        return {
            "available": False,
            "english": "",
            "message": "Enter the Khmer text first. Nothing was generated.",
        }
    if len(source) > MAX_SOURCE_CHARS:
        return {
            "available": False,
            "english": "",
            "message": AI_PROVIDER_MESSAGES["source_too_long"],
        }
    if not KHMER.search(source):
        # The field is already English: a "translation" here could only invent.
        return {
            "available": False,
            "english": "",
            "message": (
                "This field has no Khmer text, so there is nothing to translate. "
                "Type the English yourself."
            ),
        }

    result, message = generate_translation(kind, source, payload.mode)
    if result.result_type == "unavailable" or not result.english_result.strip():
        return {"available": False, "english": "", "message": message}
    return {
        "available": True,
        "english": result.english_result.strip(),
        "message": message,
    }
