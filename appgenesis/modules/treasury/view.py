"""Acesso individual ao piloto dentro do painel administrativo."""
import csv
import json
from decimal import DecimalException
from pathlib import Path

from appgenesis.domains.modules.permissions import ModuleAccessGranted, resolve_module_access
from appgenesis.services.sidebar_section_ownership import resolve_entity_number_v1
from .report import build

ROOT = Path("/run/tesouraria")


def allowed(session, entity_id, user, visible, missing):
    if not entity_id or "administrativo" not in visible or "exibir" in missing.get("administrativo", ["exibir"]):
        return False
    try:
        config = json.loads((ROOT / "acesso.json").read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return False
    if not isinstance(config, dict) or not user.get("login_email") or not user.get("id"):
        return False
    return (
        user["id"] == config.get("user_id")
        and user["login_email"].strip().casefold() == str(config.get("email", "")).strip().casefold()
        and config.get("entity_number") is not None
        and resolve_entity_number_v1(session, entity_id) == config["entity_number"]
        and isinstance(resolve_module_access(session, entity_id, "tesouraria"), ModuleAccessGranted)
    )


def load(month):
    try:
        return build(ROOT, month), None
    except FileNotFoundError:
        return None, "A exportação da CONTAORDEM ainda não está disponível."
    except (OSError, ValueError, DecimalException, csv.Error, AttributeError, TypeError):
        return None, "Não foi possível validar o período ou as origens. Confirme a exportação."
