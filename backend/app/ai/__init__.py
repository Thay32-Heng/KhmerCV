"""Provider seam for Khmer-to-English CV translation (roadmap Step 3).

The default is deliberately inert: with ``KHMERCV_AI_PROVIDER`` unset, no
network call is made, no key is required, and ``app.translation.prototype_sample``
keeps serving the documented offline samples exactly as before.

The seam is one method wide (``Translator.translate``) so a provider can be
swapped or faked in tests without touching routes or storage.
"""

from __future__ import annotations

from .guards import validate_english
from .prompts import MASTER_RULES, build_user_prompt
from .provider import (
    NoopTranslator,
    OpenAICompatTranslator,
    ProviderResult,
    Translator,
    build_translator,
    translator_status,
)

__all__ = [
    "MASTER_RULES",
    "NoopTranslator",
    "OpenAICompatTranslator",
    "ProviderResult",
    "Translator",
    "build_translator",
    "build_user_prompt",
    "translator_status",
    "validate_english",
]
