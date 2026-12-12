from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urlparse

from marketforge.domain import SourceError


def validate_public_http_url(url: str, *, resolve: bool = True) -> str:
    parsed = urlparse(url)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        raise SourceError("Разрешены только публичные HTTPS URL без userinfo")
    if parsed.port not in (None, 443):
        raise SourceError("Нестандартный порт запрещён")
    host = parsed.hostname.rstrip(".").lower()
    if host in {"localhost", "localhost.localdomain"} or host.endswith(".localhost") or host.endswith(".local"):
        raise SourceError("Локальные адреса запрещены")
    try:
        literal = ipaddress.ip_address(host)
        if not literal.is_global:
            raise SourceError("Непубличный IP запрещён")
    except ValueError:
        if resolve:
            try:
                addresses = {item[4][0] for item in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)}
            except OSError as exc:
                raise SourceError(f"Не удалось проверить DNS-адрес источника: {exc}") from exc
            if not addresses or any(not ipaddress.ip_address(address).is_global for address in addresses):
                raise SourceError("Источник разрешается в непубличный IP; запрос заблокирован")
    return url
