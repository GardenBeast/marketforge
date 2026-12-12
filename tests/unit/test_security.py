import pytest

from marketforge.domain import SourceError
from marketforge.sources.security import validate_public_http_url


def test_rejects_local_and_private_destinations():
    for url in ["https://localhost/admin", "https://127.0.0.1/", "http://example.com", "https://example.com:8443"]:
        with pytest.raises(SourceError):
            validate_public_http_url(url, resolve=False)


def test_rejects_userinfo_urls():
    with pytest.raises(SourceError):
        validate_public_http_url("https://user:pass@example.com", resolve=False)
