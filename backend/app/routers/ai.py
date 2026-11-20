"""AI provider status (roadmap Step 3).

Reports configuration health only: no key material, no model call. A volunteer
or an admin can confirm which provider is meant to answer before trusting a
"nothing was generated" message.
"""

from __future__ import annotations

from fastapi import APIRouter

from ..ai.provider import translator_status
from ..config import settings

router = APIRouter(prefix="/api/ai", tags=["ai"])


@router.get("/status")
def ai_status() -> dict[str, object]:
    return translator_status(settings)
