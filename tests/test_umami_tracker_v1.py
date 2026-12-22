from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
ID_SITE = "4a1a8626-6190-46a2-9ee1-786abd376df4"


def test_tracker_so_nas_paginas_publicas():
    tracker = (RAIZ / "templates/partials/umami_tracker.html").read_text(encoding="utf-8")
    assert "https://stats.verbodavidabraga.pt/script.js" in tracker
    assert f'data-website-id="{ID_SITE}"' in tracker
    # So conta visitas do dominio de producao (staging nao entra nas estatisticas).
    assert 'data-domains="verbodavidabraga.pt,www.verbodavidabraga.pt"' in tracker
    for pagina in ("templates/landing.html", "templates/departamento.html"):
        assert '{% include "partials/umami_tracker.html" %}' in (RAIZ / pagina).read_text(encoding="utf-8")
    base = (RAIZ / "templates/base.html").read_text(encoding="utf-8")
    assert "umami" not in base.lower()
