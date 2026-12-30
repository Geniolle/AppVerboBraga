"""Eliminar utilizador (administrador inativo): a tabela user_profiles foi removida (systemtype01)."""

from sqlalchemy import inspect

from appgenesis.models import Entity, User
from test_scoped_users_isolation_v1 import _add_user, _session


def test_eliminar_utilizador_inativo_sem_tabela_de_perfis():
    session = _session()
    entity = Entity(entity_number=1000, name="Owner", is_active=True, profile_scope="owner")
    session.add(entity)
    session.flush()
    _add_user(session, [entity.id], "admin.inativo@x.test", system_type="legado")
    user = session.query(User).filter_by(login_email="admin.inativo@x.test").one()
    user.account_status = "inactive"
    session.commit()

    session.delete(user)
    session.flush()
    session.commit()

    assert session.query(User).filter_by(login_email="admin.inativo@x.test").count() == 0
    assert "user_profiles" not in inspect(session.get_bind()).get_table_names()


def test_modelo_nao_mapeia_tabelas_removidas():
    import appgenesis.models as models

    assert not hasattr(models, "UserProfile")
    assert not hasattr(models, "Profile")
    assert not hasattr(User, "profiles")
