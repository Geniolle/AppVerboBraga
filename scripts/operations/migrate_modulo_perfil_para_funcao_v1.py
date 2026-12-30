"""Move o Modulo do perfil de autorizacao para a funcao administrativa (ver docs/specs/perfil-modulo-v1.md).

Para cada funcao sem Modulo que usa perfis com Modulo gravado, copia o Modulo para a funcao.
Se os perfis da funcao tem Modulos diferentes, a funcao nao muda e aparece no relatorio.
Com --apply, remove o Modulo dos perfis. Sem --apply, so mostra o que mudaria.

Correr dentro do contentor web: docker compose exec web python scripts/operations/migrate_modulo_perfil_para_funcao_v1.py
"""

from __future__ import annotations

import argparse

from sqlalchemy import select

from appgenesis.admin_subprocesses.repositories.auth_profile_entity_store import (
    load_entity_auth_profile_store_v1,
    save_entity_auth_profile_store_v1,
)
from appgenesis.admin_subprocesses.repositories.auth_profile_repository import (
    AUTH_PROFILE_MENU_KEY,
    AUTH_PROFILE_MODULE_KEY,
    AUTH_PROFILE_TECHNICAL_KEY,
)
from appgenesis.admin_subprocesses.repositories.functions_repository import (
    ALL_PROFILES_VALUE,
    FUNCTIONS_MENU_CONFIG_KEY,
    FUNCTIONS_MENU_KEY,
)
from appgenesis.db.session import SessionLocal
from appgenesis.models import Entity
from appgenesis.services.entity_menu_data import get_entity_menu_data, set_entity_menu_data
from appgenesis.services.profile import (
    build_menu_process_records_storage_key,
    parse_member_profile_fields,
    parse_menu_process_records,
    serialize_member_profile_fields,
    serialize_menu_process_records,
)


def _modulos_dos_perfis(records: list[dict]) -> dict[str, str]:
    """Chave do perfil -> Modulo gravado (so perfis que tem Modulo)."""
    modules: dict[str, str] = {}
    for record in records:
        values = record.get("values") if isinstance(record.get("values"), dict) else {}
        module_key = str(values.get(AUTH_PROFILE_MODULE_KEY) or "").strip().lower()
        profile_key = str(values.get(AUTH_PROFILE_TECHNICAL_KEY) or "").strip().lower()
        if module_key and profile_key:
            modules[profile_key] = module_key
    return modules


def migrar_entidade_v1(session, entity_id: int, *, apply: bool) -> list[str]:
    relatorio: list[str] = []
    store = load_entity_auth_profile_store_v1(session, entity_id)
    fields = parse_member_profile_fields(store.profile_custom_fields)
    storage_key = build_menu_process_records_storage_key(AUTH_PROFILE_MENU_KEY)
    records = parse_menu_process_records(fields.get(storage_key))
    modulos = _modulos_dos_perfis(records)
    if not modulos:
        return relatorio

    funcoes = get_entity_menu_data(session, entity_id, FUNCTIONS_MENU_KEY, FUNCTIONS_MENU_CONFIG_KEY, []) or []
    funcoes_mudam = False
    for funcao in funcoes:
        if not isinstance(funcao, dict) or str(funcao.get("module_key") or "").strip() or funcao.get("inherited"):
            continue
        perfis = [str(p).strip().lower() for p in funcao.get("authorization_profiles") or []]
        if ALL_PROFILES_VALUE in perfis:
            relatorio.append(f"entidade {entity_id} funcao {funcao.get('key')}: 'todos os perfis' com Modulo, revisar a mao")
            continue
        candidatos = {modulos[p] for p in perfis if p in modulos}
        if not candidatos:
            continue
        if len(candidatos) > 1:
            relatorio.append(f"entidade {entity_id} funcao {funcao.get('key')}: perfis com Modulos diferentes {sorted(candidatos)}, revisar a mao")
            continue
        funcao["module_key"] = candidatos.pop()
        funcoes_mudam = True
        relatorio.append(f"entidade {entity_id} funcao {funcao.get('key')}: module_key = {funcao['module_key']}")

    for record in records:
        values = record.get("values") if isinstance(record.get("values"), dict) else {}
        if values.pop(AUTH_PROFILE_MODULE_KEY, None) is not None:
            record["values"] = values
            relatorio.append(f"entidade {entity_id} perfil {values.get(AUTH_PROFILE_TECHNICAL_KEY)}: __modulo removido")

    if apply:
        if funcoes_mudam:
            set_entity_menu_data(session, entity_id, FUNCTIONS_MENU_KEY, FUNCTIONS_MENU_CONFIG_KEY, funcoes)
        serialized = serialize_menu_process_records(records)
        if serialized:
            fields[storage_key] = serialized
        else:
            fields.pop(storage_key, None)
        store.profile_custom_fields = serialize_member_profile_fields(fields)
        save_entity_auth_profile_store_v1(session, store)
    return relatorio


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--apply", action="store_true", help="grava as alteracoes (sem isto, so mostra)")
    args = parser.parse_args()
    with SessionLocal() as session:
        entity_ids = [row[0] for row in session.execute(select(Entity.id)).all()]
        total: list[str] = []
        for entity_id in sorted(entity_ids):
            total.extend(migrar_entidade_v1(session, int(entity_id), apply=args.apply))
        if args.apply:
            session.commit()
        for linha in total or ["Nada a migrar."]:
            print(linha)
        print("APLICADO" if args.apply else "SIMULACAO (sem --apply nada foi gravado)")


if __name__ == "__main__":
    main()
