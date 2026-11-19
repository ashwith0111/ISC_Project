from fastapi import Request


def client_ip(request: Request | None) -> str | None:
    if request is None or request.client is None:
        return None
    return request.client.host


def is_tls(request: Request) -> bool:
    """True only if this request actually arrived over TLS (or via a TLS-terminating proxy)."""
    if request.url.scheme == "https":
        return True
    return request.headers.get("x-forwarded-proto", "").lower() == "https"
