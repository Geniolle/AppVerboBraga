"""Ler uma pagina de um site indicado por uma pessoa, sem dar acesso a rede interna do servidor.

O endereco vem de fora, por isso so se fala https com um servidor publico. A ligacao abre para o IP que foi verificado:
resolver o nome outra vez deixaria o site trocar a resposta entre a verificacao e a ligacao.
"""

from __future__ import annotations

import http.client
import ipaddress
import re
import socket
import ssl
import threading
import time
import zlib
from collections.abc import Iterator
from urllib.parse import quote, urljoin, urlsplit

USER_AGENT = "AppGenesis-Livraria/1.0"
MAX_REDIRECTS = 3
STEP_SECONDS = 8.0
_HOST = re.compile(r"(?=.{4,253}\Z)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{0,61}[a-z0-9]")


class FetchError(ValueError):
    """O site nao respondeu, recusou ou tem um endereco que nao se abre. `status` so existe se houve resposta."""

    def __init__(self, message: str, status: int = 0) -> None:
        super().__init__(message)
        self.status = status


# ###################################################################################
# (1) ENDERECO
# ###################################################################################
def split_url(url: str) -> tuple[str, str]:
    """(servidor, caminho) de um endereco https sem utilizador nem porta propria."""
    try:
        parts = urlsplit(url)
        host = (parts.hostname or "").encode("idna").decode("ascii").lower()
        port = parts.port
    except ValueError as error:  # inclui UnicodeError
        raise FetchError("Endereço inválido.") from error
    if parts.scheme != "https" or parts.username is not None or port not in (None, 443) or not _HOST.fullmatch(host):
        raise FetchError("Endereço inválido.")
    path = quote(parts.path or "/", safe="/%:@!$&'()*+,;=~-._")
    return host, f"{path}?{quote(parts.query, safe='/%:@!$&()*+,;=~-._?')}" if parts.query else path


def _next_url(url: str, location: str) -> str:
    try:
        return urljoin(url, location)
    except ValueError as error:
        raise FetchError("Endereço inválido.") from error


def _public_address(host: str) -> str:
    """O IPv4 do servidor. Recusa se algum dos enderecos nao for publico."""
    try:
        found = {item[4][0] for item in socket.getaddrinfo(host, 443, socket.AF_INET, socket.SOCK_STREAM)}
    except OSError as error:
        raise FetchError("O site não foi encontrado.") from error
    addresses = [ipaddress.ip_address(item) for item in found]
    if not addresses or any(not item.is_global or item.is_multicast for item in addresses):
        raise FetchError("Este endereço não é de um site público.")
    return str(addresses[0])


# ###################################################################################
# (2) LIGACAO
# ###################################################################################
class _PinnedConnection(http.client.HTTPSConnection):
    """Liga ao IP verificado e valida o certificado pelo nome do site."""

    def __init__(self, host: str, address: str, timeout: float) -> None:
        self._tls = ssl.create_default_context()
        super().__init__(host, 443, timeout=timeout, context=self._tls)
        self._address = address

    def connect(self) -> None:
        raw = socket.create_connection((self._address, 443), self.timeout)
        # O aperto de mao fica para depois de self.sock existir: assim o limite de tempo tambem o corta.
        self.sock = self._tls.wrap_socket(raw, server_hostname=self.host, do_handshake_on_connect=False)
        self.sock.do_handshake()

    def abort(self) -> None:
        try:
            if self.sock is not None:
                self.sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass  # ja estava fechada


def _read(response: http.client.HTTPResponse, max_bytes: int, deadline: float) -> bytes:
    """Le aos poucos e ve o relogio em cada parte: com "Connection: close" o abort ja nao alcanca a ligacao."""
    content = b"".join(_parts(response, max_bytes, deadline))
    if content[:2] != b"\x1f\x8b":
        return content
    # Comprimido, no transporte ou no ficheiro: descomprime ate ao mesmo limite.
    unzip = zlib.decompressobj(31)
    plain = unzip.decompress(content, max_bytes + 1)
    if len(plain) > max_bytes:
        raise FetchError("A resposta do site é demasiado grande.")
    return plain


def _parts(response: http.client.HTTPResponse, max_bytes: int, deadline: float) -> Iterator[bytes]:
    size = 0
    while part := response.read1(65536):
        size += len(part)
        if size > max_bytes:
            raise FetchError("A resposta do site é demasiado grande.")
        if time.monotonic() >= deadline:
            raise FetchError("O site demorou demasiado a responder.")
        yield part


def fetch(url: str, *, max_bytes: int, deadline: float) -> tuple[bytes, str]:
    """(conteudo, endereco final). `deadline` e um instante de time.monotonic()."""
    for _ in range(MAX_REDIRECTS + 1):
        host, path = split_url(url)
        address = _public_address(host)
        left = deadline - time.monotonic()
        if left <= 0:
            raise FetchError("O site demorou demasiado a responder.")
        connection = _PinnedConnection(host, address, min(left, STEP_SECONDS))
        # O limite da ligacao vale por leitura; este vale para o pedido inteiro.
        watchdog = threading.Timer(left, connection.abort)
        watchdog.daemon = True
        watchdog.start()
        try:
            connection.request("GET", path, headers={"User-Agent": USER_AGENT, "Accept-Encoding": "identity"})
            response = connection.getresponse()
            if response.status in (301, 302, 303, 307, 308):
                url = _next_url(url, response.headers.get("Location", ""))
                continue
            if response.status != 200:
                raise FetchError(f"O site respondeu com o erro {response.status}.", response.status)
            content = _read(response, max_bytes, deadline)
            # Cortada a meio pelo limite de tempo, a leitura acaba sem erro e com o conteudo incompleto.
            if time.monotonic() >= deadline:
                raise FetchError("O site demorou demasiado a responder.")
            return content, url
        except (OSError, http.client.HTTPException, zlib.error) as error:
            raise FetchError("O site não respondeu.") from error
        finally:
            watchdog.cancel()
            connection.close()
    raise FetchError("O site redireciona demasiadas vezes.")


__all__ = ["USER_AGENT", "FetchError", "fetch", "split_url"]
