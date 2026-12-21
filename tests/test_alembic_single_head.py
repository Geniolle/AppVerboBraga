"""Garante um unico head Alembic: duas sessoes a criar migrations em paralelo geram dois heads."""

from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def test_alembic_tem_um_unico_head():
    cfg = Config(str(PROJECT_ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(PROJECT_ROOT / "migrations"))
    heads = ScriptDirectory.from_config(cfg).get_heads()
    assert len(heads) == 1, (
        f"Alembic tem {len(heads)} heads: {heads}. "
        "Criar merge migration (alembic merge) ou corrigir o down_revision."
    )
