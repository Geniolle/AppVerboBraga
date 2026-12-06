import json
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient

from appgenesis.app import create_app
from appgenesis.routes import landing


def test_api_eventos_agenda_omite_datas_passadas(tmp_path, monkeypatch):
    hoje = datetime.now(ZoneInfo("Europe/Lisbon")).date()
    ontem = (hoje - timedelta(days=1)).isoformat()
    amanha = (hoje + timedelta(days=1)).isoformat()
    ficheiro = tmp_path / "eventos.json"
    ficheiro.write_text(json.dumps({"atualizado_em": "x", "eventos": [
        {"data": ontem, "TÍTULO DA AGENDA": "passado"},
        {"data": amanha, "TÍTULO DA AGENDA": "futuro"},
    ]}), encoding="utf-8")
    monkeypatch.setenv("AGENDA_OUTPUT_FILE", str(ficheiro))
    monkeypatch.setitem(landing._cache, "mtime", None)

    client = TestClient(create_app())
    titulos = [e["TÍTULO DA AGENDA"] for e in client.get("/api/eventos-agenda").json()["eventos"]]

    assert titulos == ["futuro"]
