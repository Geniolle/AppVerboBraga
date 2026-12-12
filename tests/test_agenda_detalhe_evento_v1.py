import importlib.util
from datetime import date
from pathlib import Path

from fastapi.testclient import TestClient

from appgenesis.app import create_app

RAIZ = Path(__file__).resolve().parents[1]


def _carregar_script():
    spec = importlib.util.spec_from_file_location("eventos_do_mes", RAIZ / "scripts" / "agenda" / "eventos_do_mes.py")
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


def test_evento_publico_inclui_titulo_e_detalhes():
    script = _carregar_script()
    assert "TÍTULO DA AGENDA" in script.CAMPOS_PUBLICOS
    assert "DETALHES DO AGENDAMENTO" in script.CAMPOS_PUBLICOS
    assert "MORADA" not in script.CAMPOS_PUBLICOS


def test_filtrar_eventos_devolve_detalhes_do_agendamento():
    script = _carregar_script()
    cabecalho = ["ID_TABLE", "TIPO DE AGENDAMENTO", "TÍTULO DA AGENDA", "ORGANIZADOR", "DATA DO AGENDAMENTO",
                 "HORA DE INÍCIO", "HORA DE FIM", "LOCALIZAÇÃO", "MORADA", "DETALHES DO AGENDAMENTO", "ID_DA_IMAGEM"]
    linha = ["1", "EVENTO", "Culto", "D. X", "20/12/2026", "19:00:00", "21:00:00", "Salão", "Rua Secreta 1",
             "Trazer bíblia", ""]
    eventos = script.filtrar_eventos_do_mes([cabecalho, linha], date(2026, 12, 10))
    assert eventos[0]["DETALHES DO AGENDAMENTO"] == "Trazer bíblia"
    assert eventos[0]["TÍTULO DA AGENDA"] == "Culto"
    assert "MORADA" not in eventos[0]


def test_landing_tem_dialogo_de_detalhe_do_evento():
    html = TestClient(create_app()).get("/").text
    assert 'id="evento-detalhe"' in html
    assert 'id="evento-detalhe-fechar"' in html


def test_cartao_tem_botao_saiba_mais():
    html = (RAIZ / "templates" / "landing.html").read_text(encoding="utf-8")
    assert "vb-evento-saiba-mais" in html
    assert "'Saiba mais'" in html
