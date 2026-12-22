from pathlib import Path

from appgenesis.services.process_settings.additional_field_service import (
    OCCUPATION_VALUES_V1,
    _normalize_occupation_v1,
)

ROOT = Path(__file__).resolve().parents[1]


def test_multiply_is_valid_occupation_and_default_is_normal() -> None:
    assert "multiply" in OCCUPATION_VALUES_V1
    assert _normalize_occupation_v1({"occupation": "multiply"}) == "multiply"
    assert _normalize_occupation_v1({}) == "normal"


def test_layout_select_offers_multiplicar_after_padrao_options() -> None:
    html = (ROOT / "templates" / "new_user.html").read_text(encoding="utf-8")
    assert '<option value="multiply">Multiplicar</option>' in html
    assert '<option value="normal">Padrão</option>' in html
