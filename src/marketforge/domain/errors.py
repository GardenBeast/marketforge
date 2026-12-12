class MarketForgeError(Exception):
    """Expected, user-facing MarketForge failure."""


class InvalidInput(MarketForgeError):
    pass


class NotFound(MarketForgeError):
    pass


class NoData(MarketForgeError):
    pass


class SourceError(MarketForgeError):
    pass


class AgentUnavailable(MarketForgeError):
    """The LLM agent could not run. Callers must report this, never replace it with template text."""
