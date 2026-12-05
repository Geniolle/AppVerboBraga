from appgenesis.services.process_settings.additional_field_service import (
    normalize_menu_process_additional_fields,
)


def test_normalizador_completo_mantem_chaves_de_layout():
    raw = [
        {"key": "custom_responsavel", "label": "Responsável", "field_type": "text", "auto_fill": "utilizador_logado"},
        {"key": "custom_houve_algum_problema", "label": "Informar incidente na aula", "field_type": "flag", "keep_order": True},
        {"key": "custom_resolucao_do_incidente", "label": "Resolução do incidente", "field_type": "text", "state_after": True},
        {"key": "custom_n_da_entidade", "label": "Nº da entidade", "field_type": "number", "auto_fill": "entidade_logada"},
    ]
    out = {f["key"]: f for f in normalize_menu_process_additional_fields(raw)}
    assert out["custom_responsavel"]["auto_fill"] == "utilizador_logado"
    assert out["custom_houve_algum_problema"]["keep_order"] is True
    assert out["custom_resolucao_do_incidente"]["state_after"] is True
    assert out["custom_n_da_entidade"]["auto_fill"] == "entidade_logada"


def test_move_e_rebuild_usam_normalizador_completo():
    from pathlib import Path

    src = (Path(__file__).resolve().parents[1] / "appgenesis" / "services" / "process_settings" / "additional_field_service.py").read_text(encoding="utf-8")
    assert src.count("normalize_menu_process_additional_fields_v1(") == 1  # so a definicao
