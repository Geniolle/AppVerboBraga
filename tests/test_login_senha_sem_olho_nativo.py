"""Edge mostra um segundo icone de olho nativo (::-ms-reveal) em campos de palavra-passe; esconde-o, o botao da app fica."""

from pathlib import Path

CSS = Path("static/css/login.css").read_text(encoding="utf-8")


def test_css_esconde_ms_reveal_nos_campos_de_senha():
    assert ".password-field input::-ms-reveal" in CSS
    block = CSS.split(".password-field input::-ms-reveal", 1)[1].split("}", 1)[0]
    assert "display: none" in block


def test_templates_de_senha_usam_password_field():
    for name in ("templates/login.html", "templates/user_invite_accept.html"):
        assert "password-field" in Path(name).read_text(encoding="utf-8")
