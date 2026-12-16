"""Texto de formato do logo (Dados da empresa) fica afastado da imagem: margin-top do hint >= 16px."""

import re
from pathlib import Path

CSS = Path("static/css/new_user/10_empresa_entity_layout.css").read_text(encoding="utf-8")


def test_hint_do_logo_tem_margem_superior_suficiente():
    block = CSS.split("#empresa-card .entity-logo-hint,", 1)[1].split("}", 1)[0]
    margin = int(re.search(r"margin-top:\s*(\d+)px", block).group(1))
    assert margin >= 16
