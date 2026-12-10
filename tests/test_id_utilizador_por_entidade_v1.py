"""ID do utilizador mostrado = ID na entidade (entity_users.id), repete-se entre entidades."""

from __future__ import annotations

from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from appgenesis.models import Base, Entity
from appgenesis.models.entity_scoped import EntityMember, EntityUser
from appgenesis.services.session import get_entity_user_number

ROOT = Path(__file__).resolve().parents[1]


def test_entity_user_number_is_per_entity():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add_all([Entity(id=1, name="E1"), Entity(id=2, name="E2")])
        db.add_all([
            EntityMember(entity_id=1, id=40, full_name="P"),
            EntityMember(entity_id=2, id=2, full_name="P"),
        ])
        db.flush()
        db.add_all([
            EntityUser(entity_id=1, id=40, member_id=40, login_email="pessoa@x.pt"),
            EntityUser(entity_id=2, id=2, member_id=2, login_email="pessoa@x.pt"),
        ])
        db.commit()

        assert get_entity_user_number(db, 1, "Pessoa@x.pt") == 40
        assert get_entity_user_number(db, 2, "pessoa@x.pt") == 2
        assert get_entity_user_number(db, 2, "outra@x.pt") is None
        assert get_entity_user_number(db, None, "pessoa@x.pt") is None


def test_screens_show_entity_user_id_not_global_id():
    avatar = (ROOT / "templates/partials/app_shell/user_avatar_v1.html").read_text(encoding="utf-8")
    assert "ID {{ current_user.entity_user_id }}" in avatar
    assert "current_user.id" not in avatar
    template = (ROOT / "templates/new_user.html").read_text(encoding="utf-8")
    assert "<td>{{ row.entity_user_id or '-' }}</td>" in template
    assert "docs/specs/id-utilizador-por-entidade-v1.md" in (ROOT / "AGENTS.md").read_text(encoding="utf-8")
