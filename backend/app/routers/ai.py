"""AI provider status (roadmap Step 3).

Reports configuration health, and with ``?probe=1`` one tiny live call. No key
material is ever returned. A volunteer or an admin can confirm which provider is
meant to answer before trusting a "nothing was generated" message — and tell a
retired endpoint from a broken app.
"""

from __future__ import annotations

from fastapi import APIRouter

from ..ai.provider import probe_provider, translator_status
from ..config import settings
from ..translation import message_for

router = APIRouter(prefix="/api/ai", tags=["ai"])


@router.get("/status")
def ai_status(probe: bool = False) -> dict[str, object]:
    if not probe:
        return translator_status(settings)
    result = probe_provider(settings)
    code = str(result.get("code") or "")
    if code:
        result["message"] = message_for(code)
    return result
