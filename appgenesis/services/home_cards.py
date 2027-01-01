"""Cartoes do Home: uma so montagem para a pagina do site e para o app (docs/specs/home-lider-v1.md, api-app-v1.md)."""

from __future__ import annotations

from typing import Any

from appgenesis.modules.supplies.alerts import supplies_alert_blocks_v1
from appgenesis.services.leader_home import (
    build_leader_home_v1,
    dedupe_pending_blocks_v1,
    leaderless_scale_blocks_v1,
    refused_pending_blocks_v1,
)
from appgenesis.services.pending_records import (
    build_pending_blocks_v1, own_confirmed_blocks_v1, own_refused_blocks_v1, own_swap_waiting_blocks_v1,
)
from appgenesis.services.scale_absences import leader_absence_blocks, own_absence_blocks
from appgenesis.services.scale_swaps import swap_pending_blocks_v1


def build_home_blocks_v1(
    session: Any, *, entity_id: int | None, user_id: int | None, sidebar_menu_settings: list[dict[str, Any]],
    visible_menu_keys: Any, history_map: dict[str, list[dict[str, Any]]],
) -> dict[str, Any]:
    """{leader_home, pending_blocks (sino), home_pending_blocks (Home)}. history_map ja filtrado pelo perfil."""
    who = {"entity_id": entity_id, "user_id": user_id}
    menus = {"sidebar_menu_settings": sidebar_menu_settings, "visible_menu_keys": visible_menu_keys}
    pending_blocks = build_pending_blocks_v1(session, **who, **menus, history_map=history_map)
    leader_home = build_leader_home_v1(session, **who, **menus, history_map=history_map)
    # Trocas de escala: primeiro no sino, para se verem em qualquer pagina (lider: por fazer; colega: por aceitar).
    swap_blocks = swap_pending_blocks_v1(session, **who, **menus)
    # Ausencias em dias de escala: o lider decide; quem a pediu acompanha no Home e ja nao tem de responder a escala.
    absence_confirmed, absence_waiting, absent_scales = own_absence_blocks(
        session, **who, menu_settings=sidebar_menu_settings
    )
    pending_blocks = [
        {**block, "rows": [row for row in block["rows"] if not (block["own"] and row["record_id"] in absent_scales)]}
        for block in pending_blocks
    ]
    pending_blocks = [
        *leader_absence_blocks((leader_home or {}).get("absences") or []), *refused_pending_blocks_v1(leader_home),
        *absence_confirmed, *swap_blocks, *(block for block in pending_blocks if block["rows"]),
        # Avisos de modulos, no fim: nao sao registos de processos.
        *supplies_alert_blocks_v1(session, **who, **menus),
    ]
    # So no Home, sem contar no sino: as minhas escalas ja confirmadas e as escalas que nenhum lider acompanha.
    info_blocks = [
        *leaderless_scale_blocks_v1(session, **who, **menus),
        *own_confirmed_blocks_v1(**menus, history_map=history_map, skip=absent_scales),
    ]
    # Escala recusada por mim: à espera do líder, no Home (como a ausência em aberto).
    own_refused = own_refused_blocks_v1(**menus, history_map=history_map)
    # Pedido de troca meu, à espera de um colega: no Home, como a escala recusada.
    own_swap_waiting = own_swap_waiting_blocks_v1(**menus, history_map=history_map)
    return {
        "leader_home": leader_home,
        "pending_blocks": pending_blocks,
        "home_pending_blocks": dedupe_pending_blocks_v1(
            [*absence_waiting, *own_refused, *own_swap_waiting, *pending_blocks, *info_blocks], leader_home),
    }


__all__ = ["build_home_blocks_v1"]
