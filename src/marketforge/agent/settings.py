"""Agent configuration: provider, budgets. Secrets come from the environment only."""

from __future__ import annotations

import ipaddress
import os
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlparse

from marketforge.domain import AgentUnavailable

SKILL_PATH = Path(__file__).with_name("skill") / "SKILL.md"
OLLAMA_URL = "http://127.0.0.1:11434/v1"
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
        raise AgentUnavailable(f"{name} должно быть целым числом") from None
    if value < 1:
        raise AgentUnavailable(f"{name} должно быть больше нуля")
    return value


@dataclass(frozen=True)
class AgentSettings:
    model: str | None = None            # "anthropic:claude-sonnet-5-5", "openai:...", "google:...", "ollama:..."
    base_url: str | None = None         # any OpenAI-compatible endpoint
    api_key: str | None = field(default=None, repr=False)
    language: str = "русский"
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
            language=os.getenv("MARKETFORGE_LANGUAGE") or cls.language,
            max_llm_requests=_int("MARKETFORGE_MAX_LLM_REQUESTS", cls.max_llm_requests),
            max_tool_calls=_int("MARKETFORGE_MAX_TOOL_CALLS", cls.max_tool_calls),
            max_total_tokens=_int("MARKETFORGE_MAX_TOKENS", cls.max_total_tokens),
            max_searches=_int("MARKETFORGE_MAX_SEARCHES", cls.max_searches),
            max_pages=_int("MARKETFORGE_MAX_PAGES", cls.max_pages),
            timeout_seconds=_int("MARKETFORGE_TIMEOUT", cls.timeout_seconds),
        )


def _check_base_url(url: str) -> str:
    parsed = urlparse(url)
    host = parsed.hostname or ""
    loopback = host == "localhost"
    try:
        loopback = loopback or ipaddress.ip_address(host).is_loopback
    except ValueError:
        pass
    if not host or parsed.username or parsed.password or not (parsed.scheme == "https" or (parsed.scheme == "http" and loopback)):
        raise AgentUnavailable("Провайдер должен использовать HTTPS (HTTP разрешён только для localhost)")
    return url.rstrip("/")


def build_model(settings: AgentSettings):
    """Return a Pydantic AI model or raise AgentUnavailable. Never falls back to anything."""
    if not settings.model:
        raise AgentUnavailable("LLM не настроена: задай MARKETFORGE_MODEL, например anthropic:claude-sonnet-5-5 или ollama:<модель>")
    from pydantic_ai.exceptions import UserError
    from pydantic_ai.models import infer_model
    from pydantic_ai.models.openai import OpenAIChatModel
    from pydantic_ai.providers.openai import OpenAIProvider

    prefix, _, name = settings.model.partition(":")
    base_url, api_key = settings.base_url, settings.api_key
    if prefix == "ollama" and name:
        base_url, api_key = base_url or OLLAMA_URL, api_key or "ollama"
    elif base_url:
        name = name if prefix == "openai" and name else settings.model
    if base_url:
        if not api_key:
            raise AgentUnavailable("Для MARKETFORGE_BASE_URL нужен MARKETFORGE_API_KEY")
        return OpenAIChatModel(name, provider=OpenAIProvider(base_url=_check_base_url(base_url), api_key=api_key), profile=COMPATIBLE_PROFILE)
    if prefix == "openai" and api_key:
        return OpenAIChatModel(name, provider=OpenAIProvider(api_key=api_key))
    try:
        return infer_model(settings.model)
    except (UserError, ValueError, ImportError) as exc:
        # Type only: provider messages can echo configuration.
        raise AgentUnavailable(f"Провайдер {prefix} не настроен ({type(exc).__name__}): проверь имя модели и ключ в окружении") from None
