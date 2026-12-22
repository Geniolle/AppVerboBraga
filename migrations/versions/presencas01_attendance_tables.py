"""Presencas por reconhecimento facial: tabelas e member_entities.track_attendance.

Aditiva e idempotente.

Revision ID: presencas01
Revises: agenda_mensagens01
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import context, op

revision = "presencas01"
down_revision = "agenda_mensagens01"
branch_labels = None
depends_on = None

_ID = sa.BigInteger().with_variant(sa.Integer(), "sqlite")


def _has_column(table_name: str, column_name: str) -> bool:
    if context.is_offline_mode():
        return False
    columns = sa.inspect(op.get_bind()).get_columns(table_name)
    return any(column["name"] == column_name for column in columns)


def _has_table(table_name: str) -> bool:
    if context.is_offline_mode():
        return False
    return table_name in sa.inspect(op.get_bind()).get_table_names()


def _pk() -> sa.Column:
    return sa.Column("id", _ID, primary_key=True, autoincrement=True)


def _entity() -> sa.Column:
    return sa.Column("entity_id", sa.Integer(), sa.ForeignKey("entities.id"), nullable=False, index=True)


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


def _ts(name: str, nullable: bool = False, default_now: bool = False) -> sa.Column:
    return sa.Column(
        name, sa.DateTime(timezone=True), nullable=nullable,
        server_default=sa.func.now() if default_now else None,
    )


def upgrade() -> None:
    if not _has_table("attendance_settings"):
        op.create_table(
            "attendance_settings",
            sa.Column("entity_id", sa.Integer(), sa.ForeignKey("entities.id"), primary_key=True),
            sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.text("false")),
            sa.Column("absence_streak_threshold", sa.Integer(), nullable=False, server_default=sa.text("2")),
            sa.Column("alert_member_ids", sa.Text(), nullable=False, server_default=sa.text("'[]'")),
            sa.Column("consent_term_text", sa.Text(), nullable=False, server_default=sa.text("''")),
            sa.Column("consent_term_version", sa.Integer(), nullable=False, server_default=sa.text("0")),
        )
    if not _has_table("attendance_services"):
        op.create_table(
            "attendance_services",
            _pk(), _entity(),
            sa.Column("name", sa.String(120), nullable=False),
            sa.Column("weekday", sa.Integer(), nullable=True),
            sa.Column("service_date", sa.Date(), nullable=True),
            sa.Column("start_time", sa.Time(), nullable=False),
            sa.Column("end_time", sa.Time(), nullable=False),
            sa.Column("capture_start", sa.Time(), nullable=False),
            sa.Column("capture_end", sa.Time(), nullable=False),
            sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
            sa.CheckConstraint("(weekday IS NULL) <> (service_date IS NULL)", name="ck_attendance_services_weekday_xor_date"),
        )
    if not _has_table("attendance_occurrences"):
        op.create_table(
            "attendance_occurrences",
            _pk(), _entity(),
            sa.Column("service_id", _ID, sa.ForeignKey("attendance_services.id"), nullable=False),
            sa.Column("occurrence_date", sa.Date(), nullable=False),
            _ts("capture_start_at"), _ts("capture_end_at"), _ts("ends_at"),
            sa.Column("status", sa.String(20), nullable=False, server_default=sa.text("'aberto'")),
            _ts("review_completed_at", nullable=True),
            _ts("alert_sent_at", nullable=True),
            sa.UniqueConstraint("service_id", "occurrence_date", name="uq_attendance_occurrences_service_date"),
            sa.CheckConstraint(_in("status", ("aberto", "em_revisao", "concluido")), name="ck_attendance_occurrences_status"),
        )
    if not _has_table("attendance_records"):
        op.create_table(
            "attendance_records",
            _pk(), _entity(),
            sa.Column("occurrence_id", _ID, sa.ForeignKey("attendance_occurrences.id"), nullable=False),
            sa.Column("member_id", sa.Integer(), sa.ForeignKey("members.id"), nullable=False),
            _ts("detected_at", default_now=True),
            sa.Column("source", sa.String(20), nullable=False),
            sa.Column("score", sa.Float(), nullable=True),
            sa.UniqueConstraint("occurrence_id", "member_id", name="uq_attendance_records_occurrence_member"),
            sa.CheckConstraint(_in("source", ("facial", "associacao")), name="ck_attendance_records_source"),
        )
    if not _has_table("face_consents"):
        op.create_table(
            "face_consents",
            _pk(), _entity(),
            sa.Column("member_id", sa.Integer(), sa.ForeignKey("members.id"), nullable=False),
            sa.Column("term_version", sa.Integer(), nullable=False),
            sa.Column("source", sa.String(20), nullable=False),
            _ts("granted_at", default_now=True),
            sa.Column("granted_by_user_id", sa.Integer(), nullable=True),
            _ts("revoked_at", nullable=True),
            sa.CheckConstraint(_in("source", ("self", "admin")), name="ck_face_consents_source"),
        )
    if not _has_table("face_embeddings"):
        op.create_table(
            "face_embeddings",
            _pk(), _entity(),
            sa.Column("member_id", sa.Integer(), sa.ForeignKey("members.id"), nullable=False),
            sa.Column("vector_encrypted", sa.LargeBinary(), nullable=False),
            sa.Column("model_version", sa.String(60), nullable=False),
            sa.Column("source", sa.String(20), nullable=False),
            _ts("created_at", default_now=True),
            sa.CheckConstraint(_in("source", ("cadastro", "associacao")), name="ck_face_embeddings_source"),
        )
    if not _has_table("open_faces"):
        op.create_table(
            "open_faces",
            _pk(), _entity(),
            sa.Column("occurrence_id", _ID, sa.ForeignKey("attendance_occurrences.id"), nullable=False),
            sa.Column("crop_encrypted", sa.LargeBinary(), nullable=True),
            sa.Column("vector_encrypted", sa.LargeBinary(), nullable=True),
            sa.Column("capture_count", sa.Integer(), nullable=False, server_default=sa.text("1")),
            _ts("first_seen_at", default_now=True),
            _ts("last_seen_at", default_now=True),
            sa.Column("status", sa.String(20), nullable=False, server_default=sa.text("'aberto'")),
            _ts("expires_at"),
            sa.Column("resolved_member_id", sa.Integer(), sa.ForeignKey("members.id"), nullable=True),
            sa.Column("resolved_by_user_id", sa.Integer(), nullable=True),
            sa.CheckConstraint(_in("status", ("aberto", "associado", "ignorado")), name="ck_open_faces_status"),
        )
    if not _has_table("attendance_devices"):
        op.create_table(
            "attendance_devices",
            _pk(), _entity(),
            sa.Column("name", sa.String(120), nullable=False),
            sa.Column("token_hash", sa.String(64), nullable=False, unique=True),
            _ts("last_seen_at", nullable=True),
            sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        )
    if not _has_column("member_entities", "track_attendance"):
        op.add_column(
            "member_entities",
            sa.Column("track_attendance", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        )


def downgrade() -> None:
    if _has_column("member_entities", "track_attendance"):
        with op.batch_alter_table("member_entities") as batch:
            batch.drop_column("track_attendance")
    for table in (
        "attendance_devices", "open_faces", "face_embeddings", "face_consents",
        "attendance_records", "attendance_occurrences", "attendance_services", "attendance_settings",
    ):
        if _has_table(table):
            op.drop_table(table)
