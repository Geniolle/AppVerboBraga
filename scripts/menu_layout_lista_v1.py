"""Passa um menu de registos existente para o layout de lista. Sem --gravar, mostra o que faria e não grava.

  python -m scripts.menu_layout_lista_v1 --menu escala_de_trabalho --entidade 1 [--gravar]

--entidade é o id interno. Só para menus criados antes de o layout de lista ser o padrão.
Um menu com layout já definido não é alterado. Não toca em registos, campos nem perfis.
Os registos novos ficam partilhados pela entidade: antes de gravar, confirmar a Condição dos perfis do menu.
"""

from __future__ import annotations

import argparse
import json
import uuid

from sqlalchemy import text

from appgenesis.db.session import SessionLocal
from appgenesis.dynamic_process_layout import apply_default_list_layout
from appgenesis.menu_settings import SIDEBAR_MENU_KEYS


def convert_menu_to_list(session, menu_key: str, entity_id: int) -> dict:
    """Grava o layout de lista no menu (sem commit) e devolve a configuração nova."""
    if menu_key in SIDEBAR_MENU_KEYS:
        raise SystemExit("PARADO: é um menu do sistema, com ecrã próprio.")
    params = {"menu": menu_key, "entity": entity_id}
    raw = session.execute(
        text("SELECT menu_config FROM sidebar_menu_settings "
             "WHERE menu_key = :menu AND entity_id = :entity AND NOT COALESCE(is_deleted, false)"),
        params,
    ).scalar()
    if raw is None:
        raise SystemExit("PARADO: a entidade não tem esse menu.")
    before = json.loads(raw)
    after = apply_default_list_layout(before)
    if after == before:
        raise SystemExit("PARADO: o menu já tem o layout definido.")
    after = {**after, "sidebar_global_refresh_version": str(uuid.uuid4())}
    done = session.execute(
        text("UPDATE sidebar_menu_settings SET menu_config = :config WHERE menu_key = :menu AND entity_id = :entity"),
        {**params, "config": json.dumps(after, ensure_ascii=False)},
    ).rowcount
    if done != 1:
        raise SystemExit(f"PARADO: a gravação atingiu {done} linhas.")
    return after


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--menu", required=True)
    parser.add_argument("--entidade", type=int, required=True)
    parser.add_argument("--gravar", action="store_true")
    args = parser.parse_args()
    with SessionLocal() as session:
        config = convert_menu_to_list(session, args.menu.strip().lower(), args.entidade)
        print("process_list_config:", json.dumps(config["process_list_config"], ensure_ascii=False))
        if args.gravar:
            session.commit()
            print("GRAVADO")
        else:
            session.rollback()
            print("SEM GRAVAR")


if __name__ == "__main__":
    main()
