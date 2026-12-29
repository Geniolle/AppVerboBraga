"""Modulos Cantina e Tesouraria: linhas em app_modules (sem entitlement, inativos por entidade).

Idempotente (ON CONFLICT DO NOTHING). Ativacao por entidade fica em entity_module_entitlements,
gerida no formulario Editar entidade (grupo Processos adicionais).

Revision ID: modulos_cantina_tes01
Revises: livraria09
"""

from __future__ import annotations

from alembic import op

revision = "modulos_cantina_tes01"
down_revision = "livraria09"
branch_labels = None
depends_on = None

# ###################################################################################
# (1) MODULOS A CRIAR
# ###################################################################################

NOVOS_MODULOS = [
    ("cantina", "Cantina", "Modulo pago: cantina da entidade.", "cantina", "[C]", 310),
    (
        "tesouraria",
        "Tesouraria",
        "Modulo pago para importacao de extrato bancario, movimentos, conciliacao e relatorios financeiros.",
        "tesouraria",
        "[T]",
        300,
    ),
]


# ###################################################################################
# (2) INSERT IDEMPOTENTE
# ###################################################################################

def upgrade() -> None:
    for module_key, module_name, description, menu_group, icon, display_order in NOVOS_MODULOS:
        op.execute(
            f"""
            INSERT INTO app_modules
                (module_key, module_name, description, menu_group, icon,
                 display_order, is_core, is_active, created_at, updated_at)
            VALUES
                ('{module_key}', '{module_name}', '{description}', '{menu_group}', '{icon}',
                 {display_order}, false, true, now(), now())
            ON CONFLICT (module_key) DO NOTHING
            """
        )


# ###################################################################################
# (3) DOWNGRADE: remove so as linhas criadas aqui, sem entitlements
# ###################################################################################

def downgrade() -> None:
    op.execute(
        """
        DELETE FROM app_modules m
        WHERE m.module_key IN ('cantina', 'tesouraria')
          AND NOT EXISTS (
              SELECT 1 FROM entity_module_entitlements e WHERE e.module_key = m.module_key
          )
        """
    )
