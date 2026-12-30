"""Addresses on the web, read the same by `jess`, which keeps them, and by `secrets`, which calls them."""

import httpx2

_HTTPS_PORT = 443


def https_address(text: str) -> tuple[httpx2.URL, str]:
    """
    The address as it will be called, and its host as an allowed one is written: a port only when it isn't HTTPS's own.

    ValueError: it isn't HTTPS, has no host, or holds a name or a password.
    """
    try:
        url = httpx2.URL(text)
    except httpx2.InvalidURL as error:
        raise ValueError(str(error)) from None
    if url.scheme != "https" or not url.host or url.userinfo:
        msg = "Not an HTTPS address"
        raise ValueError(msg)
    return url, url.host if url.port in (None, _HTTPS_PORT) else f"{url.host}:{url.port}"
