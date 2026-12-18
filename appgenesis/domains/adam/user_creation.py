"""Criação de conta pendente por meio do caso de uso de utilizadores."""
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from appgenesis.models import Entity, Member, MemberEntity, User, EntityUser, EntityMember
from appgenesis.use_cases.users import execute_create_user, normalize_create_user_input_v1
from .diagnostics import result


def normalized(ctx, params):
    return normalize_create_user_input_v1(full_name=params["name"], primary_phone=params["phone"],
                                        email=params["email"], entity_id=str(ctx.entity_id),
                                        invite_delivery="link", system_profile="default")


def prepare_user(session, ctx, params):
    payload = normalized(ctx, params)
    if payload.errors:
        return result("Dados de utilizador inválidos.", [{"validation": item} for item in payload.errors],
                      "REFERENCIA_INVALIDA")
    existing = session.execute(select(User.id).join(MemberEntity, MemberEntity.member_id == User.member_id)
                               .where(MemberEntity.entity_id == ctx.entity_id,
                                      func.lower(User.login_email) == payload.clean_email)).first()
    if existing:
        return result("Já existe uma conta nesta entidade.", state="SEM_ALTERACAO")
    existing_member = session.execute(select(Member.id).join(MemberEntity, MemberEntity.member_id == Member.id)
                                      .where(MemberEntity.entity_id == ctx.entity_id,
                                             func.lower(Member.email) == payload.clean_email)).first()
    if existing_member:
        return result("Existe um cadastro com estes dados. Utilize a ficha administrativa para confirmar a associação.", state="BLOQUEADO")
    entity = session.get(Entity, ctx.entity_id)
    return result("Será criada uma conta pendente de utilizador. O convite de ativação poderá ser gerado na ficha administrativa.",
                  [{"entity": entity.entity_number, "name":payload.clean_full_name,
                    "email":payload.clean_email, "phone":payload.clean_primary_phone, "status":"pending"}],
                  "AGUARDANDO_CONFIRMACAO", payload=params, fingerprint={"entity":entity.entity_number, "status":"new"})


def execute_user(session, ctx, params):
    if ctx.request is None or ctx.actor is None:
        return result("Sessão de execução indisponível.", state="BLOQUEADO")
    try:
        with session.begin_nested() as transaction:
            outcome = execute_create_user(session=session, request=ctx.request, actor_user=ctx.actor,
                                          selected_entity_id=ctx.entity_id, payload=normalized(ctx, params),
                                          pending_only=True)
            if outcome.kind != "created_pending":
                transaction.rollback()
                return result("O caso de uso oficial não criou uma nova conta.", state="BLOQUEADO")
            row = session.execute(
                select(EntityUser.id, EntityUser.account_status)
                .join(EntityMember, (EntityMember.entity_id == EntityUser.entity_id) &
                      (EntityMember.id == EntityUser.member_id))
                .join(User, User.member_id == EntityMember.legacy_member_id)
                .where(EntityUser.entity_id == ctx.entity_id, User.id == outcome.created_user_id)
            ).one_or_none()
            if row is None or row.account_status != "pending":
                transaction.rollback()
                return result("Não foi possível verificar a nova conta.", state="ERRO")
    except (IntegrityError, ValueError):
        return result("A conta não foi criada. Verifique os dados através da administração.", state="BLOQUEADO")
    return result("Conta pendente criada e verificada. Gere o convite na ficha de utilizador quando pretender ativá-la.",
                  [{"user":row.id, "status":row.account_status}], "CONCLUIDO")
