# Regra global: quem entra no sistema comeca sempre em Home.
import re
from pathlib import Path

AUTH = Path(__file__).resolve().parents[1] / "appgenesis"


def test_entrada_no_sistema_abre_sempre_em_home():
    sources = [
        path.read_text(encoding="utf-8")
        for folder in ("routes/auth", "domains/auth")
        for path in (AUTH / folder).glob("*.py")
    ]
    menus = [menu for source in sources for menu in re.findall(r"menu=[\"']?(\w+)", source)]
    assert menus and set(menus) == {"home"}
