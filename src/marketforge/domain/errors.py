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
