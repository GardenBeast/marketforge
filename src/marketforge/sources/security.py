from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urlparse

from marketforge.domain import SourceError
from marketforge.language import say


def validate_public_http_url(url: str, *, resolve: bool = True) -> str:
    parsed = urlparse(url)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        raise SourceError(say("Only public HTTPS URLs without user info are allowed", "Разрешены только публичные HTTPS URL без userinfo"))
    if parsed.port not in (None, 443):
        raise SourceError(say("A non-standard port is not allowed", "Нестандартный порт запрещён"))
    host = parsed.hostname.rstrip(".").lower()
    if host in {"localhost", "localhost.localdomain"} or host.endswith(".localhost") or host.endswith(".local"):
        raise SourceError(say("Local addresses are not allowed", "Локальные адреса запрещены"))
    try:
        literal = ipaddress.ip_address(host)
        if not literal.is_global:
            raise SourceError(say("A non-public IP is not allowed", "Непубличный IP запрещён"))
    except ValueError:
        if resolve:
            try:
                addresses = {item[4][0] for item in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)}
            except OSError as exc:
                raise SourceError(say("The DNS address of the source could not be checked", "Не удалось проверить DNS-адрес источника") + f": {exc}") from exc
            if not addresses or any(not ipaddress.ip_address(address).is_global for address in addresses):
                raise SourceError(say("The source resolves to a non-public IP; the request is blocked", "Источник разрешается в непубличный IP; запрос заблокирован"))
    return url
