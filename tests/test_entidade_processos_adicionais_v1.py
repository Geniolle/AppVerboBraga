from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from appgenesis.models import BookstoreBuyerEntity, BookstoreCashSession, Entity
from appgenesis.models.modules import AppModule, EntityModuleEntitlement
from appgenesis.services.entity_module_toggles import (
    list_entity_module_toggles_v1,
    save_entity_module_toggles_v1,
)

ROOT = Path(__file__).resolve().parents[1]


# ###################################################################################
# (1) BANCO DE TESTE (SQLite em memoria)
# ###################################################################################

def _db():
    engine = create_engine("sqlite://")
    for tabela in (Entity.__table__, AppModule.__table__, EntityModuleEntitlement.__table__,
                   BookstoreBuyerEntity.__table__, BookstoreCashSession.__table__):
        tabela.create(engine)
    session = Session(engine)
    session.add(Entity(id=10, entity_number=1001, name="Verbo Braga"))
    session.add_all([
        AppModule(module_key="livraria", module_name="Livraria", menu_group="livraria", display_order=400, is_core=False, is_active=True),
        AppModule(module_key="cantina", module_name="Cantina", menu_group="cantina", display_order=310, is_core=False, is_active=True),
        AppModule(module_key="tesouraria", module_name="Tesouraria", menu_group="tesouraria", display_order=300, is_core=False, is_active=True),
        AppModule(module_key="home", module_name="Home", menu_group="geral", display_order=10, is_core=True, is_active=True),
        AppModule(module_key="antigo", module_name="Antigo", menu_group="x", display_order=500, is_core=False, is_active=False),
    ])
    session.commit()
    return session


# ###################################################################################
# (2) LISTA: so modulos nao core e ativos, na ordem de display_order
# ###################################################################################

def test_lista_so_modulos_configuraveis_ativos_na_ordem():
    session = _db()
    chaves = [item["module_key"] for item in list_entity_module_toggles_v1(session, 10)]
    assert chaves == ["cantina", "livraria", "tesouraria"]
    assert all(item["active"] is False for item in list_entity_module_toggles_v1(session, 10))


# ###################################################################################
# (3) GRAVACAO: liga, desliga, ignora chaves desconhecidas e core
# ###################################################################################

def test_gravacao_liga_e_desliga_entitlements():
    session = _db()
    save_entity_module_toggles_v1(session, 10, {"cantina", "livraria", "home", "inexistente"}, user_id=None)
    session.commit()
    ativos = {item["module_key"]: item["active"] for item in list_entity_module_toggles_v1(session, 10)}
    assert ativos == {"tesouraria": False, "cantina": True, "livraria": True}
    assert session.query(EntityModuleEntitlement).filter_by(module_key="home").count() == 0

    save_entity_module_toggles_v1(session, 10, {"cantina"}, user_id=None)
    session.commit()
    estados = {e.module_key: e.status for e in session.query(EntityModuleEntitlement).all()}
    assert estados == {"cantina": "active", "livraria": "inactive"}


# ###################################################################################
# (4) FORMULARIO: grupo Processos adicionais com interruptores, sem hardcode de modulos
# ###################################################################################

def test_template_tem_grupo_processos_adicionais_com_interruptores():
    html = (ROOT / "templates" / "new_user.html").read_text(encoding="utf-8")
    inicio = html.index('id="edit-entity-card"')
    fim = html.index("</form>", inicio)
    form = html[inicio:fim]
    assert 'data-entity-group="processos_adicionais"' in form
    assert 'name="enabled_module_keys"' in form
    assert "Livraria" not in form and "Cantina" not in form and "Tesouraria" not in form
    assert form.index('data-entity-group="imagem"') < form.index('data-entity-group="processos_adicionais"')
    assert form.index('data-entity-group="processos_adicionais"') < form.index('<div class="form-action-row">')


def test_religar_limpa_a_expiracao_e_guardar_sem_mudar_nao_toca_no_estado():
    session = _db()
    ontem = datetime.now(timezone.utc) - timedelta(days=1)
    session.add_all([
        EntityModuleEntitlement(entity_id=10, module_key="livraria", status="active", expires_at=ontem),
        EntityModuleEntitlement(entity_id=10, module_key="cantina", status="suspended"),
    ])
    session.commit()
    assert not any(item["active"] for item in list_entity_module_toggles_v1(session, 10))
    save_entity_module_toggles_v1(session, 10, {"livraria"}, user_id=None)
    session.commit()
    estados = {e.module_key: (e.status, e.expires_at) for e in session.query(EntityModuleEntitlement).all()}
    assert estados == {"livraria": ("active", None), "cantina": ("suspended", None)}
