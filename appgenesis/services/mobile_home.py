"""Os cartoes do Home do site no app, pela mesma ordem. docs/specs/api-app-v1.md

Os dados e os filtros sao os da pagina (home_cards.py). Aqui so se da a forma: cartao > grupos > linhas > botoes, e o
app desenha sem conhecer os processos. "Abrir" so sai para registos que o app sabe mostrar a esta pessoa.
"""

from __future__ import annotations

from typing import Any

from appgenesis.menu_settings import get_sidebar_menu_settings
from appgenesis.models import User
from appgenesis.services.access_filter import resolve_menu_actions_v1
from appgenesis.services.home_cards import build_home_blocks_v1
from appgenesis.services.mobile_bell import build_bell
from appgenesis.services.mobile_bookstore import campaigns_view, points_view
from appgenesis.services.mobile_forms import _denied, _refused
from appgenesis.services.mobile_sessions import MobileActor
from appgenesis.services.permissions import get_user_entity_permissions
from appgenesis.services.mobile_views import _app_menu_settings, _is_record_menu, _key, _load
from appgenesis.services.request_cache import bypass_request_cache
from appgenesis.services.scale_absences import LEADER_TITLE
from appgenesis.services.scale_actions import ABSENCE_REQUIRED, apply_scale_absence_v1, apply_scale_swap_v1
from appgenesis.services.support_tickets import count_entity_unread, count_owner_unread

SWAP_ACTIONS = {"answer": "answer", "accept": "accept", "seen_swap": "seen"}
ABSENCE_ACTIONS = {"seen_absence": "seen"}
AMARELO, VERMELHO, VERDE = "amarelo", "vermelho", "verde"


def _join(*parts: Any) -> str:
    return " · ".join(str(part) for part in parts if part)


class _Shape:
    """app_menus: menus com registos ligados ao app, que esta pessoa ve."""

    def __init__(self, app_menus: set[str]) -> None:
        self.app_menus = app_menus

    def open(self, menu_key: str, record_id: str = "", allowed: bool = True) -> dict[str, str] | None:
        return {"menu": menu_key, "record": record_id} if allowed and menu_key in self.app_menus else None

    @staticmethod
    def row(text: str, detail: str = "", *, tag: tuple[str, str] | None = None, open: Any = None, **extra: Any) -> dict[str, Any]:
        return {
            "text": text, "detail": detail, "tag": {"label": tag[0], "tone": tag[1]} if tag else None, "open": open,
            "buttons": [], "places": [], **extra,
        }

    @staticmethod
    def button(action: str, menu_key: str, record_id: str, label: str, about: str, **extra: Any) -> dict[str, Any]:
        """about: a que linha pertence, para quem usa leitor de ecra."""
        return {"action": action, "menu": menu_key, "record": record_id, "label": label, "about": about,
                "answer": "", "soft": False, "confirm": None, **extra}

    @staticmethod
    def group(rows: list[dict[str, Any]], title: str = "", tone: str = "", empty: str = "") -> dict[str, Any]:
        return {"title": title, "tone": tone, "rows": rows, "empty": empty}

    @staticmethod
    def card(key: str, title: str, groups: list[dict[str, Any]], *, count: int | None = None, **extra: Any) -> dict[str, Any]:
        """menus: menus que o cartao ja resume, para o app nao os repetir por baixo."""
        return {"key": key, "title": title, "count": count, "note": "", "icon": "", "tag": None, "open": None, "menus": [],
                "groups": groups, **extra}

    # ###################################################################################
    # (1) BLOCOS DO LIDER
    # ###################################################################################
    def absences(self, absences: list[dict[str, Any]]) -> dict[str, Any]:
        # Uma linha por escala: abre-a para trocar a pessoa.
        rows = [
            self.row(_join(place["name"], f"ausente {place['period']}"), place["detail"],
                     open=self.open(place["menu_key"], place["record_id"], place["can_open"]))
            for absence in absences for place in absence["places"]
        ]
        return self.group(rows, LEADER_TITLE, AMARELO)

    def pending_cards(self, block: dict[str, Any], home: dict[str, Any]) -> list[dict[str, Any]]:
        # Um cartao por processo, como no site: nome do processo, contagem, pessoas e Abrir.
        if not block["rows"]:
            return [] if home["absences"] else [self.card(
                block["key"], block["title"], [self.group([], empty="Nada pendente da sua equipa.")])]
        cards = []
        for label in dict.fromkeys(row["label"] for row in block["rows"]):
            rows = [row for row in block["rows"] if row["label"] == label]
            openable = [row for row in rows if row["can_open"]]
            # Vermelho se alguma linha estiver sem pessoa; senao amarelo. So o icone muda de cor.
            tone = VERMELHO if any(row["tone"] == VERMELHO for row in rows) else AMARELO
            open_row = openable[0] if openable else None
            cards.append(self.card(
                f"{block['key']}-{label}", label,
                [self.group([
                    self.row(row["name"], _join(row.get("detail"), row["date"]),
                             open=self.open(row["menu_key"], row["record_id"], row["can_open"]))
                    for row in rows
                ])],
                count=len(rows), icon=rows[0].get("icon_key") or "", tone=tone,
                open=None if open_row is None else self.open(
                    open_row["menu_key"], open_row["record_id"] if len(openable) == 1 else ""),
            ))
        return cards

    def leader_block(self, block: dict[str, Any], home: dict[str, Any]) -> dict[str, Any]:
        key, title = block["key"], block["title"]
        if key == "trocas":
            # Cartão próprio, sempre amarelo: troca de escala, não assiduidade.
            rows = [
                self.row(_join(row["name"], row["department"]), "À espera de um colega",
                         tag=(row["date"], "amarelo"), open=self.open(row["menu_key"], row["record_id"], row["can_open"]))
                for row in block["rows"]
            ]
            return self.card(key, title, [self.group(rows)], count=len(rows), icon=block.get("icon_key") or "")
        if key == "equipa":
            missing = block["missing"]
            empty = "Todos preencheram a disponibilidade mensal." if block["total"] else "Ainda não há liderados."
            groups = [self.group(
                [self.row(person["name"], person["departments"]) for person in missing],
                "Disponibilidade por preencher", empty="" if missing else empty,
            )]
            # Subsecção "Aguardando confirmação" (antes um cartão à parte).
            if block.get("waiting") is not None:
                groups.append(self.group(
                    [self.row(_join(row["name"], row["department"]), row["dates"]) for row in block["waiting"]],
                    block["waiting_title"], empty="" if block["waiting"] else "Ninguém por confirmar.",
                ))
            return self.card(key, title, groups, count=block["total"], note=", ".join(home["departments"]),
                             icon=block.get("icon_key") or "")
        if key == "reunioes":
            return self.card(key, title, [self.group(
                [self.row(item["title"], _join(item["date"], item["time"], item["department"])) for item in block["events"]],
                "Reuniões", empty="Sem reuniões nos próximos 14 dias.",
            )], menus=["agenda"])
        away = block["absences"]
        return self.card(key, title, [
            self.group([self.row(_join(item["name"], item["departments"]), item["period"]) for item in away or []], "Ausências",
                       empty="Ausências não configuradas." if away is None else "Ninguém ausente nos próximos 14 dias."),
        ])

    def leader(self, home: dict[str, Any] | None) -> list[dict[str, Any]]:
        if not home:
            return []
        # Como no site (vermelho primeiro): processos com uma linha vermelha vêm antes das ausencias.
        # Os restantes processos ficam no lugar do bloco "Para resolver", depois os outros blocos.
        pending = {block["key"]: self.pending_cards(block, home) for block in home["blocks"] if block["key"] == "pendencias"}
        red = [card for cards_of_block in pending.values() for card in cards_of_block if card.get("tone") == VERMELHO]
        # Solicitações de troca no topo, como no site.
        # Vermelhos primeiro (regra global); depois as trocas, antes das ausências.
        cards = list(red)
        cards.extend(self.leader_block(block, home) for block in home["blocks"] if block["key"] == "trocas" and block["rows"])
        absences = home["absences"]
        if absences:
            places = [place for absence in absences for place in absence["places"]]
            openable = [place for place in places if place["can_open"]]
            open_place = openable[0] if openable else None
            cards.append(self.card(
                "ausencias", LEADER_TITLE, [{**self.absences(absences), "title": ""}], count=len(absences),
                icon=absences[0].get("icon_key") or "", tone=AMARELO,
                open=None if open_place is None else self.open(
                    open_place["menu_key"], open_place["record_id"] if len(openable) == 1 else ""),
            ))
        for block in home["blocks"]:
            if block["key"] == "pendencias":
                cards.extend(card for card in pending[block["key"]] if card.get("tone") != VERMELHO)
            elif block["key"] not in ("trocas", "presencas"):
                cards.append(self.leader_block(block, home))
        return cards

    # ###################################################################################
    # (2) UM CARTAO POR PROCESSO
    # ###################################################################################
    def process(self, block: dict[str, Any], index: int) -> dict[str, Any]:
        menu, rows = block["menu_key"], block["rows"]

        def about(row: dict[str, Any], limit: int | None = -1) -> str:
            return _join(*row["cells"][:limit])

        tag, menus, open_menu, count = ("Por resolver", AMARELO), [], None, len(rows)
        if block["own"]:
            tag, menus = ("Por confirmar", AMARELO), [menu]
            shaped = [
                self.row(row["about"], open=None if block["answers"] else self.open(menu, row["record_id"]), buttons=[
                    self.button(
                        "answer", menu, row["record_id"], answer["label"], row["about"], answer=answer["value"],
                        soft=not answer["confirms"], confirm=None if answer["confirms"] else {
                            "title": answer["value"], "message": f"{row['about']}: o líder terá de escolher outra pessoa.",
                        },
                    ) for answer in block["answers"]
                ]) for row in rows
            ]
        elif block.get("confirmed"):
            tag, menus = ("Confirmado", VERDE), [menu]
            shaped = [self.row(row["about"], "Troca solicitada" if row["swap_requested"] else "",
                               open=self.open(menu, row["record_id"])) for row in rows]
        elif block.get("leaderless"):
            tag, open_menu = ("Sem líder", AMARELO), self.open(menu)
            count = sum(row["refused"] + row["waiting"] for row in rows)
            shaped = [
                self.row(row["department"], _join(
                    row["refused"] and f"{row['refused']} {'recusada' if row['refused'] == 1 else 'recusadas'}",
                    row["waiting"] and f"{row['waiting']} por confirmar",
                )) for row in rows
            ]
        elif block.get("accepted"):
            tag = ("Novo", VERDE)
            shaped = [self.row(about(row), buttons=[self.button("seen_swap", menu, row["record_id"], "OK", about(row), soft=True)])
                      for row in rows]
        elif block.get("swap_waiting"):
            tag = ("Aguarda o colega", AMARELO)
            shaped = [self.row(about(row)) for row in rows]
        elif block.get("absence_waiting") or block.get("refused_waiting"):
            tag = ("Aguarda o líder", AMARELO)
            shaped = [self.row(about(row)) for row in rows]
        elif block.get("absence_confirmed"):
            tag = ("Novo", VERDE)
            shaped = [self.row(about(row), buttons=[self.button("seen_absence", menu, row["record_id"], "OK", about(row), soft=True)])
                      for row in rows]
        elif block.get("swap"):
            tag = ("Por responder", AMARELO)
            shaped = [
                self.row(about(row, 3), buttons=[self.button(
                    "accept", menu, row["record_id"], "Aceitar", about(row, 3), confirm={
                        "title": "Aceitar a troca",
                        "message": f"Fica com a escala de {row['cells'][0]} em {row['cells'][1]} ({row['cells'][2]}), já confirmada.",
                    },
                )]) for row in rows
            ]
        else:
            shaped = [
                self.row(about(row, 3), _join(*(cell for cell in row["cells"][3:] if cell != "-")),
                         open=self.open(menu, row["record_id"])) for row in rows
            ]
        return self.card(
            f"{menu}-{index}", block["label"], [self.group(shaped)], count=count, icon=block["icon_key"],
            tag={"label": tag[0], "tone": tag[1]}, open=open_menu, menus=menus,
        )


def _bookstore_cards(session: Any, actor: MobileActor) -> list[dict[str, Any]]:
    """Campanhas, pontos e vouchers da livraria. scan: a app mostra o leitor do check-in."""
    cards = []
    running = campaigns_view(session, actor.entity_id)
    if running:
        cards.append(_Shape.card("livraria-campanhas", "Campanhas da livraria", [_Shape.group([
            _Shape.row(row["title"], _join(row["offer"], row["message"], row["until"])) for row in running
        ])], icon="megaphone"))
    view = points_view(session, actor.entity_id, actor.entity_user_id)
    if view is None:
        return cards
    rows = [_Shape.row(view["balance"], view["missing"]), *(_Shape.row(*voucher) for voucher in view["vouchers"])]
    return [*cards, _Shape.card(
        "livraria-pontos", "Pontos da livraria", [_Shape.group(rows)], icon="book-open", note=view["earning"], scan=True)]


def bell_for(session: Any, actor: MobileActor, cards: list[dict[str, Any]]) -> dict[str, Any]:
    """Sino do app: a mesma conta do sino do site (pendências + novidades do suporte)."""
    permissions = get_user_entity_permissions(session, actor.user_id, actor.login_email, actor.entity_id)
    if permissions.get("can_manage_tenant_structure"):
        unread = count_owner_unread(session)
    else:
        unread = count_entity_unread(session, actor.entity_id) if actor.entity_id is not None else 0
    return build_bell(cards, unread)


def list_home_cards(session: Any, actor: MobileActor) -> list[dict[str, Any]]:
    processes = _load(session, actor, include_records=True)
    blocks = build_home_blocks_v1(
        session, entity_id=actor.entity_id, user_id=actor.user_id,
        sidebar_menu_settings=processes["menu_context"]["sidebar_menu_settings"],
        visible_menu_keys={_key(key) for key in processes["visible_sidebar_menu_keys"]},
        history_map=processes["process_maps"]["menu_process_history_map"],
    )
    shape = _Shape({_key(row.get("key")) for row in _app_menu_settings(processes) if _is_record_menu(row)})
    return [
        *shape.leader(blocks["leader_home"]),
        *(shape.process(block, index) for index, block in enumerate(blocks["home_pending_blocks"])),
        *_bookstore_cards(session, actor),
    ]


def run_home_action(
    session: Any, actor: MobileActor, *, action: str, menu_key: str, record_id: str, answer: str
) -> str:
    """Os botoes dos cartoes, com as mesmas permissoes e o mesmo servico do site. Devolve a mensagem."""
    clean_key = _key(menu_key)
    swap = action in SWAP_ACTIONS
    required = ("editar",) if swap else ABSENCE_REQUIRED[ABSENCE_ACTIONS[action]]
    who = {"entity_id": actor.entity_id, "user_id": actor.user_id, "menu_key": clean_key, "record_id": record_id}
    # Escrita: permissoes e regras leem-se agora, nao da memoria do pedido.
    with bypass_request_cache():
        user = session.get(User, actor.user_id)
        granted = resolve_menu_actions_v1(
            session, entity_id=actor.entity_id, user_system_type=getattr(user, "system_type", ""), menu_key=clean_key,
            user_id=actor.user_id,
        )
        if not any(item in granted for item in required):
            raise _denied()
        settings = get_sidebar_menu_settings(session, active_entity_id=actor.entity_id)
        if swap:
            config = next((row.get("menu_config") for row in settings if _key(row.get("key")) == clean_key), None)
            result = apply_scale_swap_v1(session, menu_config=config, action=SWAP_ACTIONS[action], answer=answer, **who)
        else:
            result = apply_scale_absence_v1(session, action=ABSENCE_ACTIONS[action], menu_settings=settings, **who)
    if "profile_error" in result:
        raise _refused(result["profile_error"])
    return result.get("profile_success", "")


__all__ = ["list_home_cards", "run_home_action"]
