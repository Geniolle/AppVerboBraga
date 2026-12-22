"""Entrega direta autenticada e revisão administrativa de requests."""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "transport03"
down_revision = ("transport02", "userlang01")
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    for table, columns in {
        "transport_requests": {
            "destination_environment": sa.String(20),
            "delivery_id": sa.String(36),
            "delivery_status": sa.String(20),
            "delivery_error": sa.String(500),
        },
        "transport_imports": {"delivery_id": sa.String(36)},
    }.items():
        existing = {column["name"] for column in inspector.get_columns(table)}
        for name, column_type in columns.items():
            if name not in existing:
                op.add_column(table, sa.Column(name, column_type, nullable=True))
    for table, constraint in (
        ("transport_requests", "uq_transport_requests_delivery_id"),
        ("transport_imports", "uq_transport_imports_delivery_id"),
    ):
        uniques = {item["name"] for item in sa.inspect(bind).get_unique_constraints(table)}
        if constraint not in uniques:
            op.create_unique_constraint(constraint, table, ["delivery_id"])


def downgrade() -> None:
    op.drop_constraint("uq_transport_imports_delivery_id", "transport_imports", type_="unique")
    op.drop_column("transport_imports", "delivery_id")
    op.drop_constraint("uq_transport_requests_delivery_id", "transport_requests", type_="unique")
    for column in ("delivery_error", "delivery_status", "delivery_id", "destination_environment"):
        op.drop_column("transport_requests", column)
