"""Procurar um livro no site de um fornecedor: titulo, ISBN e capa. docs/specs/livraria-pos-v1.md

A lista de produtos vem do sitemap que a loja publica; a pesquisa do proprio site costuma estar vedada a robos.
So se le o que o robots.txt permite. Nada aqui toca na base de dados nem grava.
"""

from __future__ import annotations

import json
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from difflib import SequenceMatcher, get_close_matches
from html import unescape
from html.parser import HTMLParser
from typing import Any, Iterator
from urllib.parse import unquote, urljoin, urlsplit
from urllib.robotparser import RobotFileParser

from defusedxml import DefusedXmlException
from defusedxml.ElementTree import ParseError, fromstring

from appgenesis.modules.bookstore.catalog import CatalogError, normalize_isbn, sort_key
from appgenesis.modules.bookstore.web_fetch import USER_AGENT, FetchError, fetch, split_url

MAX_RESULTS = 5
SEARCH_SECONDS = 25.0
SITEMAP_BYTES = 12 * 1024 * 1024
PAGE_BYTES = 3 * 1024 * 1024
MAX_SITEMAPS = 6
MAX_PAGES = 20_000
CACHE_SECONDS = 3600
CACHE_SITES = 10
MIN_SCORE = 0.35
NO_LIST = "Este site não publica a lista de produtos, por isso não dá para procurar nele."
_SMALL_WORDS = frozenset("a as o os e de da das do dos em no na nos nas um uma para por com the of and to in".split())
_ISBN_LABEL = re.compile(
    r"ISBN(?:[\s\-]*1[03]\b)?\D{0,20}?"
    r"(97[89](?:[\s\-\u2010-\u2015]?\d){10}|\d(?:[\s\-\u2010-\u2015]?\d){8}[\s\-\u2010-\u2015]?[\dX])(?!\d)", re.I)


class SearchError(ValueError):
    """A pesquisa nao se fez. A mensagem e para mostrar a pessoa."""


@dataclass(frozen=True)
class Page:
    url: str
    image: str = ""


@dataclass(frozen=True)
class Found:
    title: str
    url: str
    image: str
    isbns: tuple[str, ...]  # mais do que um: a pessoa confirma no livro


@dataclass(frozen=True)
class _Site:
    pages: tuple[Page, ...]
    robots: RobotFileParser
    read_at: float


_cache: dict[str, _Site] = {}
_busy = threading.BoundedSemaphore(3)


# ###################################################################################
# (1) LISTA DE PRODUTOS DO SITE
# ###################################################################################
def _site_name(url: str) -> str:
    return split_url(url)[0].removeprefix("www.")


def _robots(origin: str, deadline: float) -> RobotFileParser:
    rules = RobotFileParser()
    try:
        content, _ = fetch(f"{origin}/robots.txt", max_bytes=512 * 1024, deadline=deadline)
    except FetchError as error:
        if error.status in (404, 410):
            rules.parse([])  # sem regras, tudo e permitido
            return rules
        if error.status in (401, 403):
            raise SearchError("Este site não permite pesquisas automáticas.") from error
        raise
    rules.parse(content.decode("utf-8", "replace").splitlines())
    return rules


def _local(tag: Any) -> str:
    return str(tag).rsplit("}", 1)[-1]


def _secure(url: str) -> str:
    clean = url.strip()
    return f"https://{clean[7:]}" if clean.lower().startswith("http://") else clean


def _read_sitemap(content: bytes) -> tuple[list[str], list[Page]]:
    """(outros sitemaps, paginas)."""
    try:
        root = fromstring(content)
    except (ParseError, DefusedXmlException, ValueError) as error:
        raise SearchError(NO_LIST) from error
    maps, pages = [], []
    for node in root:
        address = image = ""
        for child in node.iter():
            if _local(child.tag) != "loc" or not child.text:
                continue
            if child in node:
                address = address or _secure(child.text)
            else:
                image = image or _secure(child.text)  # image:image/image:loc
        if address and _local(node.tag) == "sitemap":
            maps.append(address)
        elif address and len(pages) < MAX_PAGES:
            pages.append(Page(address, image))
    return maps, pages


def _products_first(url: str) -> bool:
    return not re.search(r"produ|livro|book|shop", urlsplit(url).path, re.I)


def _load_site(origin: str, deadline: float) -> _Site:
    robots = _robots(origin, deadline)
    host = _site_name(origin)
    waiting = [_secure(url) for url in robots.site_maps() or ()] or [f"{origin}/sitemap.xml"]
    pages: dict[str, Page] = {}
    seen: set[str] = set()
    failure: Exception | None = None
    while waiting and len(seen) < MAX_SITEMAPS and len(pages) < MAX_PAGES:
        url = waiting.pop(0)
        if url in seen or not robots.can_fetch(USER_AGENT, url):
            continue
        seen.add(url)
        try:
            maps, found = _read_sitemap(fetch(url, max_bytes=SITEMAP_BYTES, deadline=deadline)[0])
        except (FetchError, SearchError) as error:
            failure = error
            continue
        waiting = sorted([*waiting, *maps], key=_products_first)
        for page in found:
            try:
                same_site = _site_name(page.url) == host
            except FetchError:
                continue
            if same_site and _slug(page.url):
                pages.setdefault(page.url, page)
    if not pages:
        if isinstance(failure, FetchError) and not failure.status:
            raise failure
        raise SearchError(NO_LIST) from failure
    return _Site(tuple(pages.values()), robots, time.monotonic())


def _site(origin: str, deadline: float) -> _Site:
    site = _cache.get(origin)
    if site is None or time.monotonic() - site.read_at > CACHE_SECONDS:
        site = _load_site(origin, deadline)
        while len(_cache) >= CACHE_SITES:
            _cache.pop(next(iter(_cache)), None)
        _cache[origin] = site
    return site


# ###################################################################################
# (2) ESCOLHER AS PAGINAS PELO TITULO
# ###################################################################################
def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", sort_key(text))


def _slug(url: str) -> str:
    parts = [part for part in urlsplit(url).path.split("/") if part]
    return " ".join(_words(unquote(re.sub(r"\.html?$", "", parts[-1])))) if parts else ""


def rank(title: str, pages: tuple[Page, ...]) -> list[Page]:
    """As paginas com o nome mais parecido. O titulo do catalogo pode ter gralhas ou palavras a menos."""
    words = _words(title)
    text = " ".join(words)
    wanted = set(words) - _SMALL_WORDS or set(words)
    if not wanted:
        return []
    scored = []
    for page in pages:
        slug = _slug(page.url)
        tokens = set(slug.split()) - _SMALL_WORDS or set(slug.split())
        common = len(wanted & tokens)
        if common:
            overlap = 2 * common / (len(wanted) + len(tokens))
            score = 0.7 * overlap + 0.3 * SequenceMatcher(None, text, slug, autojunk=False).ratio()
            if score >= MIN_SCORE:
                scored.append((score, page))
    if scored:
        return [page for _, page in sorted(scored, key=lambda item: (-item[0], item[1].url))[:MAX_RESULTS]]
    by_slug = {_slug(page.url): page for page in pages}
    return [by_slug[slug] for slug in get_close_matches(text, list(by_slug), n=MAX_RESULTS, cutoff=0.75)]


# ###################################################################################
# (3) LER A PAGINA DO LIVRO
# ###################################################################################
class _PageParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.meta: dict[str, str] = {}
        self.data: list[str] = []
        self.text: list[str] = []
        self._inside = ""

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = {key: value or "" for key, value in attrs}
        if tag == "meta":
            self.meta.setdefault(values.get("property") or values.get("name", ""), values.get("content", ""))
        elif tag in ("script", "style"):
            self._inside = tag
            if values.get("type", "").strip().lower() == "application/ld+json":
                self._inside = "data"
                self.data.append("")

    def handle_endtag(self, tag: str) -> None:
        if tag in ("script", "style"):
            self._inside = ""

    def handle_data(self, data: str) -> None:
        if self._inside == "data":
            self.data[-1] += data
        elif not self._inside:
            self.text.append(data)


def _nodes(value: Any, depth: int = 0) -> Iterator[dict[str, Any]]:
    if depth > 6:
        return
    if isinstance(value, dict):
        yield value
        value = list(value.values())
    if isinstance(value, list):
        for item in value:
            yield from _nodes(item, depth + 1)


def _is_product(node: dict[str, Any]) -> bool:
    kinds = node.get("@type")
    return bool({"Product", "Book"} & {str(kind) for kind in (kinds if isinstance(kinds, list) else [kinds])})


def _address(url: Any) -> str:
    parts = urlsplit(url) if isinstance(url, str) else urlsplit("")
    return unquote(parts.path).rstrip("/").lower()


def _own_product(blocks: list[str], url: str) -> dict[str, Any]:
    """O produto desta pagina. As lojas juntam os relacionados, que tem outro endereco e outro ISBN."""
    products = []
    for block in blocks:
        try:
            products += [node for node in _nodes(json.loads(block, strict=False)) if _is_product(node)]
        except (ValueError, RecursionError):
            continue  # um bloco mal escrito nao impede ler os outros
    unnamed = []
    for product in products:
        page, offers = product.get("mainEntityOfPage"), product.get("offers")
        addresses = [
            product.get("@id"), product.get("url"), page.get("@id") if isinstance(page, dict) else page,
            offers.get("url") if isinstance(offers, dict) else None,
        ]
        known = {_address(item) for item in addresses} - {""}
        if _address(url) in known:
            return product
        if not known:
            unnamed.append(product)
    return unnamed[0] if len(unnamed) == 1 and len(products) == 1 else {}


def _isbn(value: Any) -> str:
    try:
        return normalize_isbn(str(value)) or ""
    except CatalogError:
        return ""


def _isbns(product: dict[str, Any], description: str, text: str) -> tuple[str, ...]:
    found = [
        _isbn(product.get(key)) for key in ("isbn", "gtin13", "gtin", "sku", "mpn")
        # Um codigo interno de 10 digitos pode parecer um ISBN antigo: so conta no campo ISBN.
        if key == "isbn" or re.fullmatch(r"\s*97[89][\d\-\s]{10,14}", str(product.get(key) or ""))
    ]
    found += [_isbn(match) for match in _ISBN_LABEL.findall(description)]
    if not any(found):
        found = [_isbn(match) for match in _ISBN_LABEL.findall(text)]
    return tuple(dict.fromkeys(code for code in found if code))


def _first_image(value: Any) -> str:
    while isinstance(value, (list, dict)) and value:
        value = value[0] if isinstance(value, list) else value.get("url") or value.get("contentUrl")
    return value if isinstance(value, str) else ""


def _clean(value: Any) -> str:
    return " ".join(unescape(str(value or "")).split())


def read_page(html: str, page: Page) -> Found | None:
    """O livro desta pagina, ou None se nao for a pagina de um produto."""
    parser = _PageParser()
    parser.feed(html)
    product = _own_product(parser.data, page.url)
    if not product and "product" not in parser.meta.get("og:type", "").lower():
        return None
    title = _clean(product.get("name")) or _clean(parser.meta.get("og:title"))
    if not title:
        return None
    description = " ".join(
        re.sub(r"<[^>]*>", " ", _clean(item))
        for item in (product.get("description"), parser.meta.get("og:description"), parser.meta.get("description"))
    )
    image = page.image or _first_image(product.get("image")) or parser.meta.get("og:image", "")
    return Found(
        title[:255], page.url, _secure(urljoin(page.url, image)) if image else "",
        _isbns(product, description, " ".join(" ".join(parser.text).split())),
    )


# ###################################################################################
# (4) PESQUISA
# ###################################################################################
def search(website: str, title: str) -> tuple[list[Found], bool]:
    """Ate cinco livros do site, do mais parecido para o menos, e se alguma pagina ficou por ler."""
    if not _words(title):
        raise SearchError("Escreva primeiro o título.")
    if not _busy.acquire(blocking=False):
        raise SearchError("Há outras pesquisas a decorrer. Tente dentro de momentos.")
    try:
        deadline = time.monotonic() + SEARCH_SECONDS
        site = _site(website, deadline)
        chosen = [page for page in rank(title, site.pages) if site.robots.can_fetch(USER_AGENT, page.url)]
        failures: list[FetchError] = []

        def read(page: Page) -> Found | None:
            try:
                content, final = fetch(page.url, max_bytes=PAGE_BYTES, deadline=deadline)
                if _site_name(final) != _site_name(website):
                    return None
            except FetchError as error:
                failures.append(error)
                return None
            try:
                return read_page(content.decode("utf-8", "replace"), replace(page, url=final))
            except ValueError:
                return None  # um endereco mal escrito dentro da pagina: os outros livros continuam

        with ThreadPoolExecutor(max_workers=3) as pool:
            found = [item for item in pool.map(read, chosen) if item is not None]
        if not found and failures:
            raise failures[0]
        return found, bool(failures)
    except FetchError as error:
        raise SearchError(str(error)) from error
    finally:
        _busy.release()


__all__ = ["Found", "Page", "SearchError", "rank", "read_page", "search"]
