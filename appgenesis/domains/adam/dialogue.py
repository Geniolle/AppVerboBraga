"""Estado da conversa do Adam por utilizador e entidade (E4, plano §8.3).

Guarda a capacidade em curso, os parametros ja dados, o campo em falta e o ultimo objeto falado,
durante 10 minutos. Chave: (entity_id, user_id), para nunca misturar entidades nem utilizadores.

Limite: vive na memoria do processo. Reinicio ou varios workers perdem o estado; a conversa
recomeca. Persistir exige tabela com migration Alembic (ainda nao criada).
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable

TTL_SECONDS = 600

_LOCK = threading.Lock()
_STATE: dict[tuple[int, int], "DialogueState"] = {}
# Última consulta respondida, para perceber "E a Agenda?". Só guarda a capacidade e os nomes usados.
_RECENT: dict[tuple[int, int], "DialogueState"] = {}


@dataclass
class DialogueState:
    capability: str
    params: dict[str, Any] = field(default_factory=dict)
    missing: list[str] = field(default_factory=list)
    last_object: str | None = None
    expires_at: float = 0.0


def _key(entity_id: int, user_id: int) -> tuple[int, int]:
    return (int(entity_id), int(user_id))


def get(entity_id: int, user_id: int, clock: Callable[[], float] = time.monotonic) -> DialogueState | None:
    """Devolve o estado ativo ou None. Estado expirado e apagado na leitura."""
    key = _key(entity_id, user_id)
    with _LOCK:
        state = _STATE.get(key)
        if state is None:
            return None
        if clock() >= state.expires_at:
            del _STATE[key]
            return None
        return state


def put(entity_id: int, user_id: int, state: DialogueState, clock: Callable[[], float] = time.monotonic) -> None:
    """Guarda o estado, renova o prazo de 10 minutos e apaga os expirados. Nunca fica historico."""
    now = clock()
    state.expires_at = now + TTL_SECONDS
    with _LOCK:
        for key in [key for key, item in _STATE.items() if now >= item.expires_at]:
            del _STATE[key]
        _STATE[_key(entity_id, user_id)] = state


def clear(entity_id: int, user_id: int) -> None:
    """Esquece o pedido em curso e o assunto anterior."""
    with _LOCK:
        _STATE.pop(_key(entity_id, user_id), None)
        _RECENT.pop(_key(entity_id, user_id), None)


def remember(entity_id: int, user_id: int, capability: str, params: dict[str, Any],
             clock: Callable[[], float] = time.monotonic) -> None:
    """Guarda o assunto da última consulta, com o mesmo prazo do pedido em curso."""
    now = clock()
    with _LOCK:
        for key in [key for key, item in _RECENT.items() if now >= item.expires_at]:
            del _RECENT[key]
        _RECENT[_key(entity_id, user_id)] = DialogueState(capability, dict(params), expires_at=now + TTL_SECONDS)


def recall(entity_id: int, user_id: int, clock: Callable[[], float] = time.monotonic) -> DialogueState | None:
    with _LOCK:
        state = _RECENT.get(_key(entity_id, user_id))
        return state if state is not None and clock() < state.expires_at else None
