"""Memoria de leituras repetidas, limitada a um pedido (Adam e pagina principal).

Ativa so dentro de `request_cache()`. Fora dele, `@memo` chama a funcao diretamente: as
outras paginas nao mudam de comportamento.

Regras:
- A memoria vive so no pedido. Nunca passa de um pedido para outro, por isso uma permissao
  retirada deixa de valer no pedido seguinte.
- A chave inclui a sessao da base de dados e os argumentos.
- Cada resultado e copiado ao guardar e ao devolver, para que quem chama nao altere a memoria.
- `bypass_request_cache()` desliga a memoria num bloco: usa-se nas escritas e nas verificacoes
  feitas depois de um bloqueio, para ler sempre o estado real.
"""

from __future__ import annotations

import json
from contextlib import contextmanager
from contextvars import ContextVar
from copy import deepcopy
from functools import wraps
from typing import Any, Callable, Iterator, TypeVar

T = TypeVar("T")

# None = memoria desligada. Um dicionario = pedido com memoria ativa.
_STORE: ContextVar[dict[Any, Any] | None] = ContextVar("request_cache_v1", default=None)


@contextmanager
def request_cache() -> Iterator[None]:
    """Abre a memoria de um pedido. Repoe o estado anterior no fim, mesmo com erro."""
    token = _STORE.set({})
    try:
        yield
    finally:
        _STORE.reset(token)


@contextmanager
def ensure_request_cache() -> Iterator[None]:
    """Usa a memoria do pedido ou, se nao houver, abre uma so para este bloco. Para leituras sem bloqueios."""
    if _STORE.get() is not None:
        yield
        return
    with request_cache():
        yield


def cached_request(fn: Callable[..., T]) -> Callable[..., T]:
    """Decorador de uma rota: a memoria vale do principio ao fim do pedido."""

    @wraps(fn)
    def wrapper(*args: Any, **kwargs: Any) -> T:
        with request_cache():
            return fn(*args, **kwargs)

    return wrapper


@contextmanager
def bypass_request_cache() -> Iterator[None]:
    """Desliga a memoria neste bloco (escritas e verificacoes depois de bloqueio)."""
    token = _STORE.set(None)
    try:
        yield
    finally:
        _STORE.reset(token)


def _session_key(args: tuple[Any, ...], kwargs: dict[str, Any]) -> Any:
    # A propria sessao (nao id()): assim fica referenciada durante o pedido e o id nao se reutiliza.
    for value in (*args, *kwargs.values()):
        if hasattr(value, "execute") and hasattr(value, "get_bind"):
            return value
    return None


def _args_key(args: tuple[Any, ...], kwargs: dict[str, Any]) -> str:
    def clean(value: Any) -> Any:
        if hasattr(value, "execute") and hasattr(value, "get_bind"):
            return "<session>"
        return value

    payload = {
        "args": [clean(value) for value in args],
        "kwargs": {key: clean(value) for key, value in sorted(kwargs.items())},
    }
    return json.dumps(payload, sort_keys=True, default=repr, ensure_ascii=False)


def memo(name: str) -> Callable[[Callable[..., T]], Callable[..., T]]:
    """Decorador: memoriza o resultado por (sessao, argumentos) durante um pedido."""

    def decorator(fn: Callable[..., T]) -> Callable[..., T]:
        @wraps(fn)
        def wrapper(*args: Any, **kwargs: Any) -> T:
            store = _STORE.get()
            if store is None:
                return fn(*args, **kwargs)
            key = (name, _session_key(args, kwargs), _args_key(args, kwargs))
            if key in store:
                return deepcopy(store[key])
            result = fn(*args, **kwargs)
            store[key] = deepcopy(result)
            return result

        return wrapper

    return decorator


__all__ = [
    "bypass_request_cache", "cached_request", "clear_request_cache", "ensure_request_cache", "memo", "request_cache",
]


def clear_request_cache() -> None:
    """Esvazia a memoria do pedido (ex.: depois de bloquear a entidade, as leituras anteriores podem estar velhas)."""
    store = _STORE.get()
    if store is not None:
        store.clear()
