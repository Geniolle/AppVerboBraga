"""Espelho multi-tenant (fatia C): cada vinculo ativo pessoa-entidade gera linhas por entidade.

Chamado por ensure_user_for_member (ponto unico de criacao/atualizacao de conta legada).
- entity_members: uma linha por (entidade, pessoa). Ligacao a pessoa legada feita pelo e-mail.
- entity_users: login por (entidade, e-mail). Senha so e gravada quando passada explicitamente;
  por omissao fica NULL (primeiro acesso por redefinicao de senha da entidade).
- Ids sequenciais por entidade via entity_sequences (lock de linha).
- Nunca apaga linhas: vinculo inativo so marca is_active = False.
"""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from appgenesis.models import Member, MemberEntity, User
from appgenesis.models.entity_scoped import EntityDepartmentMembership, EntityMember, EntitySequence, EntityUser
from appgenesis.models.enums import MemberEntityStatus


PERSONAL_FIELDS = (
    "gender", "birth_date", "country", "secondary_phone", "address", "city", "freguesia",
    "postal_code", "whatsapp_verification_status", "whatsapp_notice_opt_in",
    "whatsapp_last_check_at", "whatsapp_last_error", "whatsapp_last_wa_id",
    "whatsapp_last_message_id", "training_discipulado_verbo_vida", "training_ebvv",
    "training_rhema", "training_escola_ministerial", "training_escola_missoes",
    "training_outros", "marital_status", "baptism_date", "photo_url", "notes",
    "spouse_name", "children", "household", "profession", "identification_document",
    "tax_number", "member_status", "is_collaborator", "first_collaboration_date",
)


def _copy_personal_fields(entity_member: EntityMember, member: Member) -> None:
    """Copia as colunas pessoais basicas de members para a pessoa desta entidade (fatia D).

    profile_custom_fields (Meus dados, processos do utilizador) NAO e copiado: vive so em
    entity_members, por entidade. A linha global members pode ter dados de outra entidade.
    """
    for field_name in PERSONAL_FIELDS:
        setattr(entity_member, field_name, getattr(member, field_name))
    if entity_member.profile_custom_fields is None:
        entity_member.profile_custom_fields = {}


def next_entity_id(session: Session, entity_id: int, table_name: str) -> int:
    sequence = session.execute(
        select(EntitySequence)
        .where(EntitySequence.entity_id == entity_id, EntitySequence.table_name == table_name)
        .with_for_update()
    ).scalar_one_or_none()
    if sequence is None:
        if table_name == "entity_users":
            max_query = select(func.max(EntityUser.id)).where(EntityUser.entity_id == entity_id)
        elif table_name == "entity_department_memberships":
            max_query = select(func.max(EntityDepartmentMembership.id)).where(
                EntityDepartmentMembership.entity_id == entity_id
            )
        else:
            max_query = select(func.max(EntityMember.id)).where(EntityMember.entity_id == entity_id)
        current_max = session.scalar(max_query)
        sequence = EntitySequence(entity_id=entity_id, table_name=table_name, last_value=int(current_max or 0))
        session.add(sequence)
        session.flush()
    sequence.last_value = int(sequence.last_value) + 1
    session.flush()
    return int(sequence.last_value)


def sync_entity_scoped_account(
    session: Session,
    member: Member,
    user: User,
    password_hash: str | None = None,
) -> None:
    clean_email = str(user.login_email or "").strip().lower()
    links = session.scalars(select(MemberEntity).where(MemberEntity.member_id == int(member.id))).all()

    for link in links:
        entity_id = int(link.entity_id)
        is_active_link = link.status == MemberEntityStatus.ACTIVE.value

        entity_member = session.scalar(
            select(EntityMember).where(
                EntityMember.entity_id == entity_id,
                EntityMember.legacy_member_id == int(member.id),
                EntityMember.deleted_at.is_(None),
            )
        )
        if entity_member is None:
            entity_member = session.scalar(
                select(EntityMember).where(
                    EntityMember.entity_id == entity_id,
                    func.lower(EntityMember.email) == clean_email,
                    EntityMember.deleted_at.is_(None),
                )
            )
            if entity_member is not None and entity_member.legacy_member_id not in (None, int(member.id)):
                raise ValueError("Email ja associado a outra pessoa nesta entidade.")
        if entity_member is None:
            if not is_active_link:
                continue
            entity_member = EntityMember(
                entity_id=entity_id,
                id=next_entity_id(session, entity_id, "entity_members"),
                legacy_member_id=int(member.id),
                full_name=str(member.full_name or ""),
                email=clean_email,
                primary_phone=member.primary_phone,
            )
            _copy_personal_fields(entity_member, member)
            session.add(entity_member)
            session.flush()
        else:
            entity_member.legacy_member_id = int(member.id)
            entity_member.full_name = str(member.full_name or entity_member.full_name or "")
            entity_member.primary_phone = member.primary_phone
            _copy_personal_fields(entity_member, member)

        entity_user = session.scalar(
            select(EntityUser).where(
                EntityUser.entity_id == entity_id,
                EntityUser.login_email == clean_email,
            )
        )
        if entity_user is None:
            if not is_active_link:
                continue
            entity_user = EntityUser(
                entity_id=entity_id,
                id=next_entity_id(session, entity_id, "entity_users"),
                member_id=int(entity_member.id),
                login_email=clean_email,
                password_hash=password_hash,
                account_status=user.account_status,
                is_active=is_active_link and user.account_status == "active",
            )
            session.add(entity_user)
        else:
            if int(entity_user.member_id) != int(entity_member.id):
                raise ValueError("Email ja associado a outra pessoa nesta entidade.")
            entity_user.account_status = user.account_status
            entity_user.is_active = is_active_link and user.account_status == "active"
            if password_hash is not None:
                entity_user.password_hash = password_hash
    session.flush()


def mirror_account_status(session: Session, user: User) -> dict[int, EntityUser]:
    """Leva o estado da conta global ao login de cada entidade da pessoa. Devolve esses logins por entidade.

    O login so le entity_users: sem isto, a conta fica ativa na global e nao entra. Nao toca em senhas.
    """
    session.flush()
    rows = session.execute(
        select(EntityUser, MemberEntity.status)
        .join(
            EntityMember,
            (EntityMember.entity_id == EntityUser.entity_id) & (EntityMember.id == EntityUser.member_id),
        )
        .join(
            MemberEntity,
            (MemberEntity.entity_id == EntityUser.entity_id)
            & (MemberEntity.member_id == EntityMember.legacy_member_id),
        )
        .where(EntityMember.legacy_member_id == int(user.member_id), EntityMember.deleted_at.is_(None))
    ).all()
    active_links = {int(row.entity_id) for row, link in rows if link == MemberEntityStatus.ACTIVE.value}
    accounts = {int(row.entity_id): row for row, _link in rows}
    for entity_id, entity_user in accounts.items():
        entity_user.account_status = user.account_status
        entity_user.is_active = entity_id in active_links and user.account_status == "active"
    session.flush()
    return accounts


def activate_entity_account(session: Session, member: Member, user: User, entity_id: int) -> None:
    """A pessoa definiu a senha nesta entidade: o login dela passa a valer. Nas outras, a senha nao muda."""
    entity_user = mirror_account_status(session, user).get(int(entity_id))
    if entity_user is None:
        sync_entity_scoped_account(session, member, user)
        entity_user = mirror_account_status(session, user).get(int(entity_id))
    if entity_user is None:
        raise ValueError("Conta sem login nesta entidade.")
    entity_user.password_hash = user.password_hash
    person = session.get(EntityMember, (int(entity_id), int(entity_user.member_id)))
    person.full_name = str(member.full_name or person.full_name or "")
    person.primary_phone, person.country = member.primary_phone, member.country
    session.flush()


def resolve_profile_entity_id(session: Session, legacy_member_id: int, selected_entity_id: int | None) -> int | None:
    """Entidade cujos dados pessoais se leem/gravam: a selecionada na sessao, senao a primeira ativa."""
    if selected_entity_id is not None:
        return int(selected_entity_id)
    return session.scalar(
        select(MemberEntity.entity_id)
        .where(
            MemberEntity.member_id == int(legacy_member_id),
            MemberEntity.status == MemberEntityStatus.ACTIVE.value,
        )
        .order_by(MemberEntity.id.asc())
        .limit(1)
    )


def mirror_member_to_entity(
    session: Session,
    member: Member,
    entity_id: int,
    old_login_email: str,
    new_login_email: str,
) -> EntityMember:
    """Dupla escrita de "Meus dados" (transicao): grava SO na pessoa desta entidade.

    Outras entidades do mesmo utilizador mantem os seus proprios dados (regra 5).
    """
    entity_member = session.scalar(
        select(EntityMember).where(
            EntityMember.entity_id == int(entity_id),
            EntityMember.legacy_member_id == int(member.id),
        )
    )
    if entity_member is None:
        entity_member = EntityMember(
            entity_id=int(entity_id),
            id=next_entity_id(session, int(entity_id), "entity_members"),
            legacy_member_id=int(member.id),
            profile_custom_fields={},
        )
        session.add(entity_member)

    entity_member.full_name = str(member.full_name or "")
    entity_member.primary_phone = member.primary_phone
    entity_member.email = str(member.email or "").strip().lower()
    _copy_personal_fields(entity_member, member)
    session.flush()

    clean_old = str(old_login_email or "").strip().lower()
    clean_new = str(new_login_email or "").strip().lower()
    entity_user = session.scalar(
        select(EntityUser).where(
            EntityUser.entity_id == int(entity_id),
            EntityUser.login_email == (clean_old or clean_new),
        )
    )
    if entity_user is not None and clean_new:
        entity_user.login_email = clean_new
    session.flush()
    return entity_member


def get_or_create_profile_entity_member(
    session: Session,
    member: Member,
    selected_entity_id: int | None,
) -> EntityMember | None:
    """Pessoa na entidade da sessao: fonte unica dos dados de Meus dados e dos processos do utilizador.

    Sem linha na entidade, cria-a com os campos vazios (nunca traz dados da linha global members).
    Sem entidade (pessoa sem vinculo), devolve None.
    """
    entity_id = resolve_profile_entity_id(session, int(member.id), selected_entity_id)
    if entity_id is None:
        return None
    entity_member = session.scalar(
        select(EntityMember).where(
            EntityMember.entity_id == int(entity_id),
            EntityMember.legacy_member_id == int(member.id),
        )
    )
    if entity_member is None:
        entity_member = EntityMember(
            entity_id=int(entity_id),
            id=next_entity_id(session, int(entity_id), "entity_members"),
            legacy_member_id=int(member.id),
            full_name=str(member.full_name or ""),
            email=str(member.email or "").strip().lower() or None,
            primary_phone=member.primary_phone,
            profile_custom_fields={},
        )
        _copy_personal_fields(entity_member, member)
        session.add(entity_member)
        session.flush()
    return entity_member
