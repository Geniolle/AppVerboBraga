import json

import pytest
from jinja2 import Environment, FileSystemLoader

from appgenesis.modules.treasury import view
from appgenesis.modules.treasury.report import build

HEADER = "DATA MOV.,TIPO,IMPORTÂNCIA,STATUS,ID_INTERNO,PLANO DE CONTA\n"


def example(folder, extra=""):
    (folder / "CONTAORDEM.csv").write_text(
        HEADER + "01/11/2026,ENTRADA,10000,VALIDADO,A,Receitas\n"
        "02/11/2026,SAÍDA,500,VALIDADO,B,Renda\n" + extra, encoding="utf8"
    )
    (folder / "compromissos.csv").write_text(
        "mes,plano,previsto,vencimento\n2026-11,Renda,2000,2026-11-30\n"
    )
    (folder / "posicao.csv").write_text(
        "mes,saldo_final,reservas,outros_compromissos,media_essencial,recorrente\n"
        "2026-11,20000,3000,500,5000,9000\n"
    )
    return build(folder, "")


def test_partial(tmp_path):
    r = example(tmp_path)
    assert r["costs"][0][4] == 1500
    assert r["costs"][0][5].startswith("Parcial")
    assert r["available"] == 15000
    assert r["autonomy"] == "3,0"
    assert r["coverage"] == "450,00%"
    assert r["eur"](r["totals"][2][-1]) == "9 500,00 €"


def test_pending(tmp_path):
    r = example(tmp_path, "03/11/2026,SAIDA,10500,PENDENTE,C,<script>\n")
    assert r["volume"] == "50,00%" and r["quantity"] == "66,67%"
    assert r["available"] is None
    tpl = Environment(loader=FileSystemLoader("templates"), autoescape=True).get_template("treasury_report.html")
    assert "&lt;script&gt;" in tpl.render(r=r)


def test_missing_extract(tmp_path):
    r = example(tmp_path, "03/11/2026,MVV,0,VALIDADO,B,Renda\n")
    assert r["totals"][2][-1] is None
    assert len(r["pending"]) == 2
    assert r["costs"][0][3] == 0
    with pytest.raises(ValueError):
        build(tmp_path, "2024-01")


def test_access(tmp_path, monkeypatch):
    monkeypatch.setattr(view, "ROOT", tmp_path)
    monkeypatch.setattr(view, "resolve_entity_number_v1", lambda session, entity: entity)
    monkeypatch.setattr(view, "resolve_module_access", lambda *args: view.ModuleAccessGranted(module_key="tesouraria"))
    user = {"login_email": "a@example.invalid", "id": 13}

    def check(entity=20, account=user, denied=False):
        return view.allowed(None, entity, account, {"administrativo"}, {"administrativo": ["exibir"] if denied else []})

    assert not check()
    (tmp_path / "acesso.json").write_text(json.dumps(dict(user_id=13, email=user["login_email"], entity_number=20)))
    assert check()
    assert not check(21)
    assert not check(account=dict(user, id=15))
    assert not check(account=dict(user, login_email="b@example.invalid"))
    assert not check(denied=True)
    monkeypatch.setattr(view, "resolve_module_access", lambda *args: None)
    assert not check()
