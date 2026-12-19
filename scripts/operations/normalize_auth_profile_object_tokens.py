"""Remove legacy per-record authorization suffixes from entity auth profiles.

Run inside the web container. Defaults to a dry run; pass --apply to persist.
"""

from __future__ import annotations

import argparse

from sqlalchemy import String, cast, select

from appgenesis.admin_subprocesses.repositories.auth_profile_entity_store import (
    load_entity_auth_profile_store_v1,
    save_entity_auth_profile_store_v1,
)
from appgenesis.admin_subprocesses.repositories.auth_profile_repository import (
    AUTH_PROFILE_MENU_KEY,
    AUTH_PROFILE_OBJETO_KEY,
    normalize_auth_profile_object_tokens_v1,
)
from appgenesis.models import Entity
from appgenesis.services.profile import (
    build_menu_process_records_storage_key,
    parse_member_profile_fields,
    parse_menu_process_records,
    serialize_member_profile_fields,
    serialize_menu_process_records,
)
from appgenesis.db.session import SessionLocal


def normalize_entity_profiles_v1(session, entity_id: int, *, apply: bool) -> tuple[int, int]:
    store = load_entity_auth_profile_store_v1(session, entity_id)
    fields = parse_member_profile_fields(store.profile_custom_fields)
    storage_key = build_menu_process_records_storage_key(AUTH_PROFILE_MENU_KEY)
    records = parse_menu_process_records(fields.get(storage_key))
    changed_profiles = changed_tokens = 0
    for record in records:
        values = record.get("values") if isinstance(record.get("values"), dict) else {}
        raw = values.get(AUTH_PROFILE_OBJETO_KEY)
        clean = normalize_auth_profile_object_tokens_v1(raw)
        if clean == str(raw or "").strip().lower():
            continue
        old_tokens = [token.strip() for token in str(raw or "").split(",") if token.strip()]
        new_tokens = [token.strip() for token in clean.split(",") if token.strip()]
        legacy_count = sum(token.endswith((":c", ":p")) for token in old_tokens)
        changed_tokens += legacy_count + max(0, len(old_tokens) - len(new_tokens) - legacy_count)
        values[AUTH_PROFILE_OBJETO_KEY] = clean
        record["values"] = values
        changed_profiles += 1
    if apply and changed_profiles:
        serialized = serialize_menu_process_records(records)
        if serialized:
            fields[storage_key] = serialized
        else:
            fields.pop(storage_key, None)
        store.profile_custom_fields = serialize_member_profile_fields(fields)
        save_entity_auth_profile_store_v1(session, store)
    return changed_profiles, changed_tokens


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--entity-number", help="Limit to one entity number")
    parser.add_argument("--apply", action="store_true", help="Persist changes; otherwise only report counts")
    args = parser.parse_args()
    with SessionLocal() as session:
        query = select(Entity.id, Entity.entity_number).order_by(Entity.id)
        if args.entity_number:
            query = query.where(cast(Entity.entity_number, String) == str(args.entity_number))
        entities = session.execute(query).all()
        totals = [0, 0]
        for entity_id, entity_number in entities:
            changed = normalize_entity_profiles_v1(session, entity_id, apply=args.apply)
            if changed[0]:
                print(f"entity={entity_number} profiles={changed[0]} legacy_tokens={changed[1]}")
                totals[0] += changed[0]
                totals[1] += changed[1]
        if args.apply:
            session.commit()
        print(f"mode={'apply' if args.apply else 'dry-run'} entities={len(entities)} profiles={totals[0]} legacy_tokens={totals[1]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
