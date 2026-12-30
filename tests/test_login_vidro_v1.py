"""O login em vidro sobre o universo. docs/ui-style-guide.md"""

from pathlib import Path

CSS = Path("static/css/login.css").read_text(encoding="utf-8")


def _block(selector):
    return CSS.split(selector + " {", 1)[1].split("}", 1)[0]


def test_fundo_existe_e_e_leve():
    assert 'url("/static/img/login-universo.webp")' in _block("body::before")
    assert Path("static/img/login-universo.webp").stat().st_size < 250_000


def test_cartao_em_vidro_e_opaco_para_quem_pede_menos_transparencia():
    assert "backdrop-filter: blur(" in _block(".card")
    assert "prefers-reduced-transparency: reduce" in CSS


def test_login_sem_textos_de_exemplo():
    login = Path("templates/login.html").read_text(encoding="utf-8")
    assert "auth.login.email_placeholder" not in login and "auth.login.password_placeholder" not in login
    assert "placeholder" not in Path("templates/password_reset_request.html").read_text(encoding="utf-8")


def test_convite_usa_o_mesmo_visual():
    html = Path("templates/user_invite_accept.html").read_text(encoding="utf-8")
    assert html.index("/static/css/login.css") < html.index("/static/css/user_invite_accept.css")
    assert "#ffffff" not in Path("static/css/user_invite_accept.css").read_text(encoding="utf-8")


def test_campos_de_nova_palavra_passe_nao_mostram_o_olho_nativo():
    # Edge (Chromium) mostra o seu proprio olho, que ::-ms-reveal nao esconde; autocomplete="new-password" evita-o.
    checks = {
        "templates/user_invite_accept.html": ("invite_password", "invite_confirm_password"),
        "templates/login.html": ("password", "confirm_password"),
        "templates/password_reset_confirm.html": ("password", "confirm_password"),
    }
    for name, fields in checks.items():
        html = Path(name).read_text(encoding="utf-8")
        for field in fields:
            # So o campo de criar palavra-passe (com minlength); o login do administrador usa outro id e fica como esta.
            tag = next(part.split(">", 1)[0] for part in html.split(f'id="{field}"')[1:] if "minlength" in part.split(">", 1)[0])
            assert 'autocomplete="new-password"' in tag, (name, field)
