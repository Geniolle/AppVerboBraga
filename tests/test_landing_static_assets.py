import re
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]


def test_ficheiros_static_referenciados_na_landing_existem():
    """Evita 404 em produção: cada /static/... referido no template tem de existir no repo."""
    html = (RAIZ / "templates" / "landing.html").read_text(encoding="utf-8")
    referencias = set(re.findall(r'/static/[^"\'\s<>)?#]+', html))
    assert referencias, "nenhuma referência /static encontrada; regex desatualizada?"
    em_falta = sorted(r for r in referencias if not (RAIZ / r.lstrip("/")).is_file())
    assert em_falta == []
