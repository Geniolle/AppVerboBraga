from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]


def _texto(caminho):
    return (RAIZ / caminho).read_text(encoding="utf-8")


def test_landing_tem_eventos_umami_nos_ctas():
    landing = _texto("templates/landing.html")
    for evento in (
        "cta-planeia-visita",
        "como-chegar-cartao",
        "como-chegar-botao",
        "youtube-canal",
        "youtube-video",
        "instagram-post",
        "depto-saber-mais",
    ):
        assert f'data-umami-event="{evento}"' in landing, evento


def test_departamento_tem_evento_umami_nas_acoes():
    depto = _texto("templates/departamento.html")
    assert depto.count('data-umami-event="depto-acao"') == 2
    assert 'data-umami-event-acao="{{ acao.texto }}"' in depto
