"""One switch for every text a person sees: MARKETFORGE_LANGUAGE.

The interface exists in English and Russian. Reports of the agent can be in any language, so any other value
gives English screens and reports in that language.
"""

from __future__ import annotations

import os

DEFAULT = "English"


def language() -> str:
    return (os.getenv("MARKETFORGE_LANGUAGE") or "").strip() or DEFAULT


def say(english: str, russian: str) -> str:
    """Pick the text for the current language. Call it when the text is shown, not when a module is imported."""
    return russian if language().lower().startswith(("рус", "ru")) else english
