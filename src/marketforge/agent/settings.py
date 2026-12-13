"""Agent configuration: provider, budgets. Secrets come from the environment only."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from marketforge.agent.providers import connect
from marketforge.domain import AgentUnavailable
from marketforge.language import DEFAULT, language, say

SKILL_PATH = Path(__file__).with_name("skill") / "SKILL.md"
# Chat templates of many local models (Qwen among them) reject a system message after the first turn,
# and Pydantic AI sends retry feedback as one unless the profile says otherwise.
COMPATIBLE_PROFILE = {"supports_inline_system_prompts": False, "openai_chat_supports_multiple_system_messages": False}


def load_skill() -> str:
    text = SKILL_PATH.read_text(encoding="utf-8")
    return text.split("---", 2)[2].strip() if text.startswith("---") else text


def _int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        raise AgentUnavailable(say(f"{name} must be a whole number", f"{name} должно быть целым числом")) from None
    if value < 1:
        raise AgentUnavailable(say(f"{name} must be greater than zero", f"{name} должно быть больше нуля"))
    return value


@dataclass(frozen=True)
class AgentSettings:
    model: str | None = None            # "provider:model", see providers.PROVIDERS
    base_url: str | None = None         # any OpenAI-compatible endpoint
    api_key: str | None = field(default=None, repr=False)
    language: str = DEFAULT
    max_llm_requests: int = 20
    max_tool_calls: int = 40
    max_total_tokens: int = 300_000
    max_searches: int = 5
    max_pages: int = 8
    timeout_seconds: int = 300
    scan_retries: int = 2
    retry_delay_seconds: float = 5.0

    @classmethod
    def from_env(cls) -> "AgentSettings":
        return cls(
            model=os.getenv("MARKETFORGE_MODEL") or None,
            base_url=os.getenv("MARKETFORGE_BASE_URL") or None,
            api_key=os.getenv("MARKETFORGE_API_KEY") or None,
            language=language(),
            max_llm_requests=_int("MARKETFORGE_MAX_LLM_REQUESTS", cls.max_llm_requests),
            max_tool_calls=_int("MARKETFORGE_MAX_TOOL_CALLS", cls.max_tool_calls),
            max_total_tokens=_int("MARKETFORGE_MAX_TOKENS", cls.max_total_tokens),
            max_searches=_int("MARKETFORGE_MAX_SEARCHES", cls.max_searches),
            max_pages=_int("MARKETFORGE_MAX_PAGES", cls.max_pages),
            timeout_seconds=_int("MARKETFORGE_TIMEOUT", cls.timeout_seconds),
        )


def build_model(settings: AgentSettings):
    """Return a Pydantic AI model or raise AgentUnavailable. Never falls back to anything."""
    connection = connect(settings.model, settings.base_url, settings.api_key)
    api, key = connection.provider.api, connection.key
    if api == "anthropic":
        from pydantic_ai.models.anthropic import AnthropicModel
        from pydantic_ai.providers.anthropic import AnthropicProvider

        return AnthropicModel(connection.model, provider=AnthropicProvider(api_key=key))
    if api == "google":
        from pydantic_ai.models.google import GoogleModel
        from pydantic_ai.providers.google import GoogleProvider

        return GoogleModel(connection.model, provider=GoogleProvider(api_key=key))
    from pydantic_ai.models.openai import OpenAIChatModel
    from pydantic_ai.providers.openai import OpenAIProvider

    # An explicit URL also stops the SDK from picking up OPENAI_BASE_URL together with this key.
    provider = OpenAIProvider(base_url=connection.url, api_key=key or "not-needed")
    if connection.provider.id == "openai":
        return OpenAIChatModel(connection.model, provider=provider)
    return OpenAIChatModel(connection.model, provider=provider, profile=COMPATIBLE_PROFILE)
