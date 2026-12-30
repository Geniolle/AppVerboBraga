from __future__ import annotations

ALLOWED_USER_SYSTEM_TYPES = {"default", "owner", "super_user", "legado"}

def normalize_user_system_type_v1(value: str | None) -> str:
    clean = (value or "").strip().lower()
    return clean if clean in ALLOWED_USER_SYSTEM_TYPES else "default"


def get_user_system_type_label_v1(value: str | None, labels: dict[str, str]) -> str:
    # Rotulo vem da lista Perfis no sistema (labels = {valor interno: rotulo}). Sem rotulo, mostra o valor.
    clean_value = normalize_user_system_type_v1(value)
    return labels.get(clean_value, clean_value)


def is_owner_system_v1(value: str | None) -> bool:
    return normalize_user_system_type_v1(value) == "owner"


__all__ = [
    "ALLOWED_USER_SYSTEM_TYPES",
    "normalize_user_system_type_v1",
    "get_user_system_type_label_v1",
    "is_owner_system_v1",
]
