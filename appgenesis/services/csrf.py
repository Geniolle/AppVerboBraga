from urllib.parse import urlsplit

from fastapi import Request
from fastapi.responses import JSONResponse


_SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
_DEFAULT_PORTS = {"http": 80, "https": 443}


def _origin(value: str, *, allow_path: bool = False) -> tuple[str, str, int] | None:
    if any(character.isspace() or ord(character) < 32 for character in value):
        return None
    try:
        url = urlsplit(value)
        if url.scheme not in _DEFAULT_PORTS or not url.hostname or url.username is not None:
            return None
        if not allow_path and (url.path or "?" in value or "#" in value):
            return None
        port = _DEFAULT_PORTS[url.scheme] if url.port is None else url.port
        return url.scheme, url.hostname, port
    except ValueError:
        return None


def _same_origin(request: Request) -> bool:
    fetch_site = request.headers.getlist("sec-fetch-site")
    if len(fetch_site) > 1 or any(site in {"cross-site", "same-site"} for site in fetch_site):
        return False

    target = _origin(str(request.base_url), allow_path=True)
    if target is None:
        return False

    origin = request.headers.getlist("origin")
    if origin:
        return len(origin) == 1 and _origin(origin[0]) == target

    referer = request.headers.getlist("referer")
    if referer:
        return len(referer) == 1 and _origin(referer[0], allow_path=True) == target

    return fetch_site == ["same-origin"]


async def csrf_middleware(request: Request, call_next):
    if request.method in _SAFE_METHODS:
        return await call_next(request)
    # This endpoint authenticates the raw body with the WhatsApp signature.
    if request.method == "POST" and request.url.path == "/webhooks/whatsapp":
        return await call_next(request)
    # O endpoint de entrega interna valida corpo, timestamp e HMAC antes de gravar.
    if request.method == "POST" and request.url.path == "/internal/transportes/receive-v1":
        return await call_next(request)
    # A API do app so aceita o token enviado no cabecalho, nunca o cookie: outro site nao o consegue usar.
    if request.url.path.startswith("/api/mobile/v1/"):
        return await call_next(request)
    if _same_origin(request):
        return await call_next(request)
    return JSONResponse(
        {"detail": "Não foi possível validar a origem do pedido. Abra novamente a página e tente de novo."},
        status_code=403,
        headers={"Cache-Control": "no-store"},
    )
