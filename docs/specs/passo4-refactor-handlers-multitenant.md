# Passo 4: refactor dos handlers para (entidade, utilizador)

Estado: inventário e plano. Código ainda não alterado neste passo.

Base: [modelo-dados-multi-tenant.md](modelo-dados-multi-tenant.md), seccoes 4 a 6 e 9.

## 1. Tamanho do trabalho

- 53 ficheiros em `appgenesis/` usam `Member`, `User`, `MemberEntity` ou `login_email` (~300 ocorrências).
- 5 ficheiros de teste usam os mesmos modelos.
- Tabelas globais a substituir: `members` -> `entity_members`, `users` -> `entity_users`, `member_entities` -> presença em `entity_members`.

Maiores concentrações: `services/page.py` (45), `repositories/user_repository.py` (44), `services/profile.py` (35), `domains/auth/use_cases.py` (32), `use_cases/users/create_user.py` (17), `services/session.py` (14), `services/permissions.py` (13), `services/auth.py` (13).

## 2. Porque não é um PR só

- A sessão (`services/session.py`) é a espinha: todo handler depende de `current_user` global. Mudar a sessão para `(entity_id, entity_user_id)` altera todos os handlers de uma vez.
- Dados: `members` e `users` têm dados reais em produção. Sem migração de dados (fase 2 do modelo), trocar as leituras para `entity_members` deixa a app vazia.
- Testes: 5 ficheiros e a suíte inteira precisam de fixtures com entidade.

## 3. Fatias propostas (um PR por fatia, cada uma com testes verdes)

**Fatia A: sessão carrega entidade (sem mudar dados).**
- `session` guarda `entity_id` e `entity_user_id`, validados contra `entity_users` ativo e entidade ativa a cada pedido.
- `get_current_user` devolve `(entity_id, user)`; compatibilidade: `entity_id` ainda resolvido a partir de `member_entities` ativo.
- Ficheiros: `services/session.py`, `services/auth.py`, `web/dependencies.py`, `services/user_entity_scope.py`.

**Fatia B: leituras de `users` filtradas por entidade.**
- `repositories/user_repository.py`, `services/access_filter.py`, `services/permissions.py`.
- Toda consulta recebe `entity_id`. Sem consultas sem filtro.

**Fatia C: utilizadores e convites.**
- `use_cases/users/*`, `routes/users/*`, `routes/auth/invite_handlers.py`, `domains/auth/repositories.py`.

**Fatia D: pessoas (`members` -> `entity_members`).**
- `services/profile.py`, `services/page.py`, `routes/profile/*`, `domains/meu_perfil/*`, `admin_subprocesses/*`.
- Depende da migração de dados (fase 2 do modelo) para ter dados em `entity_members`.

**Fatia E: login e registo.**
- `domains/auth/use_cases.py` e `routes/auth/session_handlers.py` ligados a `entity_login.py` (já feito), com escolha de entidade e definição de senha.
- Depende de A e C.

**Fatia F: remover modelos globais.**
- Só depois de A-E e de a fase 5 do modelo (limpeza). Remover `members`, `users` ou torná-los só leitura.

## 3.1 Correção de dependência (verificado no código)

- A sessão (`services/session.py`) guarda `user_id` (global, `users.id`) e `entity_id`. A fatia A só pode trocar `user_id` por `entity_user_id` se o login já gravar `entity_user_id`.
- Logo A e E são acopladas: sem login por entidade, a sessão nova não tem de onde vir.
- Sem backfill de `entity_users` a partir de `users` + `member_entities`, nenhum utilizador atual consegue entrar após a troca.

Ordem real: backfill (dados) -> E + A em conjunto (login e sessão) -> B -> C -> D -> F.

## 3.2 Pontos que exigem decisão antes de avançar

1. Backfill de produção: criar `entity_users` e `entity_members` a partir dos dados atuais. Isto altera a BD de produção. Precisa de aprovação explícita e backup antes.
2. Primeiro acesso: como cada utilizador define a senha na sua entidade (e-mail com token de uso único). Confirmar se o envio de e-mail está configurado em produção.
3. Go-live: confirmar se a troca de sessão pode ser feita em produção sem período de dupla leitura (sem utilizadores reais dependentes).

## 4. Ordem e riscos

- A antes de tudo. Sem sessão com entidade, as outras fatias não têm onde buscar o contexto.
- Cada fatia: suíte completa verde antes de subir, e teste de isolamento para a fatia (utilizador da entidade A não vê dados da B).
- Produção: nenhuma fatia altera dados. Migração de dados fica na fase 2 do modelo, com backup.
- Entrega: uma branch por fatia, PR para revisão. A branch `feat/multitenant-fase0` fica como base.

## 5. Decisão pedida

Aprovar a fatia A como próximo passo. Ela altera o contrato da sessão e precisa de revisão antes das outras.

## 6. Desenho E+A (para a próxima sessão, na branch)

Estado: não implementado. Base de dados de produção já tem `entity_users` (97) e `entity_members` (97) com ids por entidade.

Pontos verificados no código:
- `services/session.py` e `services/auth.py`: `get_current_user` e a sessão usam `user_id` global (`users.id`). Há 77 usos de `current_user["id"]` / `get_session_user_id(`. Trocar o significado de `user_id` para `entity_user_id` alteraria todos em silêncio. Por isso a ponte mantém `user_id` legado e acrescenta `entity_user_id` e `entity_id`.
- Ponte legada: não há coluna com o id antigo. Mapear `entity_users` -> `users` pelo `login_email` (único globalmente em `users`). Limite conhecido: um e-mail com duas entidades deixa de ser único no mapeamento; registar como dívida até à fase F.
- Senha: `entity_users.password_hash` é NULL para todos. O login por entidade (`authenticate_entity_login`) só funciona depois do fluxo de definição de senha por entidade.
- Fluxo de senha: reutilizar `build_password_reset_token` / `parse_password_reset_token` / `send_password_reset_email` (`services/auth.py`), com payload que inclua `entity_id` e `entity_user_id`, e fingerprint sobre `entity_users.password_hash`. Rotas em `routes/auth/password_reset_handlers.py`.
- Login: `domains/auth/use_cases.py::execute_login`, modo normal: se `authenticate_entity_login` devolver 1 utilizador, criar sessão; se devolver várias entidades, mostrar escolha; sem resultado, erro genérico. Modo admin fica como está até decisão.

Critério de aceite: testes de login por entidade, de escolha de entidade, de fluxo de senha e de sessão com `entity_user_id`; suíte completa verde; nenhum deploy.

## 7. Estado da implementação E+A (branch feat/multitenant-fase0, sem commit)

Implementado:
- `services/auth.py`: token de redefinição com `eid`/`eu` (opcional); helpers `build_entity_login_choice_token` / `parse_entity_login_choice_token` (TTL 10 min).
- `domains/auth/entity_login.py`: `has_entity_credentials`, `active_entity_users_for_email`, `resolve_legacy_user_for_entity_user` (ponte por e-mail + vínculo ativo).
- `domains/auth/use_cases.py`: `execute_login` (modo login) usa `entity_users` quando o e-mail tem credenciais por entidade; `LoginChoiceRequired`; `execute_entity_login_choice`; redefinição de senha por entidade (pedido, resolução e confirmação).
- `routes/auth/session_handlers.py`: `POST /login` mostra escolha; `POST /login/choose-entity`; sessão grava `entity_user_id`.
- `templates/login_entity_choice.html`.
- Testes: `tests/test_entity_login_flow_v1.py` (8). Suíte completa: 774 passed; 15 erros são `selenium` (já existiam).

Lacunas antes de deploy (bloqueiam go-live):
1. Criação de utilizador (fatia C) ainda não cria `entity_users`: utilizador novo cai no caminho legado.
2. `entity_user_id` da sessão ainda não é validado a cada pedido (fatia A). Hoje só é gravado.
3. Handlers continuam a usar `users.id` (`user_id`). Fatias B e D pendentes.
4. Modo admin continua no caminho legado.
5. Rotas de redefinição por entidade: só o caminho de dados e de token foi testado. Não há teste de rota nem de e-mail real.

## 8. Fatia C (branch feat/multitenant-fase0, sem commit)

Implementado:
- `services/entity_scoped_sync.py`: `sync_entity_scoped_account` e `next_entity_id` (sequencia por entidade com lock).
- `services/user_member.py::ensure_user_for_member`: chama o espelho no fim (ponto único de criação/atualização da conta legada, usado por `create_user` e `upsert_user_by_email`). Senha só é gravada se passada explicitamente; por omissão fica NULL.
- Testes: `tests/test_entity_scoped_sync_v1.py` (6). Fixtures de `test_auth_services.py` e `test_create_user_use_case.py` passam a criar as tabelas novas.
- Suíte: 780 passed; 15 erros `selenium` (pré-existentes).

Lacunas:
1. Alterações de estado feitas fora de `ensure_user_for_member` (ex.: eliminar, bloquear, editar utilizador em `routes/users/*`) ainda não espelham em `entity_users`.
2. Pessoa é ligada por e-mail. Se o e-mail mudar na entidade, a ligação legada e a entidade ficam dessincronizadas.
3. Sem migração de dados nova: produção já tem a fatia de backfill.

## 9. Fatia B (branch feat/multitenant-fase0, sem commit)

Implementado:
- `repositories/entity_scoped_reads.py`: `get_entity_user`, `get_entity_user_by_email`, `list_entity_users`, `count_entity_users` (sempre com `entity_id`) e `get_user_scoped`.
- `get_user_scoped` substitui `get_user_by_id` em `routes/users/delete_handler.py`, `resend_handler.py` e `update_handler.py`. Antes, um administrador podia pedir por id um utilizador de outra entidade (leitura por id global). Agora só vê utilizadores com vínculo ativo à entidade selecionada na sessão. Sem entidade selecionada: não encontra (falha fechada). O gestor do tenant mantém a regra atual de gestão de contas.
- Testes: `tests/test_entity_scoped_reads_v1.py` (7).
- Suíte: 787 passed; 15 erros `selenium` (pré-existentes).

Lacunas:
1. `find_other_user_id_by_email` (update_handler) e `upsert_user_by_email` ainda procuram e-mail globalmente em `users`. Só saem quando `users` deixar de ser a fonte (fatia F).
2. `list_active_users_in_entity` e as leituras de `access_filter` já filtram por vínculo (`member_entities`), mas ainda devolvem ids legados.

## 10. Fatia D (parcial, branch feat/multitenant-fase0, sem commit)

Implementado:
- Coluna `entity_members.legacy_member_id` (ponte para `members.id`), com `UNIQUE (entity_id, legacy_member_id)`. Uma pessoa legada ligada a N entidades gera N linhas.
- Migração `migrations/versions/mtfase0_02_entity_members_legacy_link.py` (aditiva, idempotente). Ainda não aplicada em produção.
- `sync_entity_scoped_account` grava `legacy_member_id` (procura primeiro pelo id legado, depois pelo e-mail).
- Leituras: `get_entity_member_for_legacy(session, entity_id, legacy_member_id)` e `get_entity_member_for_entity_user`.
- Testes: ligação por entidade e isolamento da leitura. Suíte: 788 passed; 15 erros `selenium` (pré-existentes).

Não feito (bloqueia o resto da fatia D):
1. Rewire de leituras/escritas de pessoa em `services/profile.py` (35 ocorrências), `services/page.py` (45), `routes/profile/*` (~30), `domains/meu_perfil/*`, `admin_subprocesses/*`. Passam a ler `entity_members` pela entidade da sessão. Cada um altera o que o utilizador vê em "Meus dados" e nas listas: precisa de revisão visual.
2. Dados de produção: aplicar migração 0002 e preencher `legacy_member_id` nas 97 linhas existentes, pelo e-mail dentro de cada entidade. Precisa de aprovação e backup novo antes.
3. `members.profile_custom_fields` continua a guardar `process_records__app_reporte` (fase 2 do modelo, AppReporte).

### 10.1 Aplicação em produção (2026-12-03)
- Backup: `~/backups/appgenesis-prod-pre-mtfase0-02-20261203-104712.sql.gz` (gzip válido).
- Coluna `legacy_member_id` + `UNIQUE (entity_id, legacy_member_id)` aplicadas numa transação.
- Preenchimento pelo e-mail dentro de cada entidade: 97 linhas, todas ligadas (entidade 1: 94; entidade 2: 3). Nenhuma nula. Ligações = `member_entities` ativas.
- `alembic_version` mantido em `owneradmin01` (mesmo motivo da fatia de backfill: o arranque do contentor executa `alembic upgrade head`).

### 10.2 Espelho de dados pessoais por entidade (branch, sem produção)
- Migração `mtfase0_03_entity_members_personal_columns.py`: adiciona 33 colunas pessoais a `entity_members` (espelho de `members`, excluindo id, email, created/updated e `profile_custom_fields`, que já existe). Aditiva, idempotente, sem cópia de dados. Não aplicada em produção.
- Modelo `EntityMember` com as mesmas colunas.
- `sync_entity_scoped_account` copia os campos pessoais na criação e na atualização (`PERSONAL_FIELDS`).
- Teste: `test_personal_fields_are_copied_per_entity`. Suíte: 789 passed; 15 erros `selenium` (pré-existentes).

Ainda não feito na fatia D (reescrita das leituras):
1. Backfill das 33 colunas em produção (com backup), para as 97 linhas existentes.
2. `services/profile.py::get_user_personal_data` e escritas de "Meus dados" continuam a ler `members`. Passam a ler `entity_members` pela entidade da sessão (`session['entity_id']`) e pelo `legacy_member_id`, ou a entidade do `entity_user_id`.
3. `services/page.py`, `routes/profile/*`, `domains/meu_perfil/*`, `admin_subprocesses/*`: mesmo tratamento. Revisão visual de "Meus dados" e das listas antes de deploy.

### 10.3 Aplicação da migração 0003 em produção (2026-12-03)
- Backup: `~/backups/appgenesis-prod-pre-mtfase0-03-20261203-112133.sql.gz`.
- 33 colunas pessoais adicionadas a `entity_members` e preenchidas a partir de `members` pelo `legacy_member_id`, numa transação. Linhas atualizadas: 97.
- Validação: 0 divergências em nome, telefone, cidade, data de nascimento, estado civil e formação. Contagens por entidade: entidade 1 (94), entidade 2 (3).
- `alembic_version` mantido em `owneradmin01`.

### 10.4 Reescrita de "Meus dados": estado (branch, não concluída)

Feito:
- `sync_entity_scoped_account` copia `profile_custom_fields` (texto JSON de `members`) para `entity_members.profile_custom_fields` (JSONB). Teste novo.

Feito (leitura e escrita juntas, na branch):
1. Leitura: `services/profile.py::get_user_personal_data` sobrepõe os dados pessoais da entidade (`_overlay_entity_personal_row`, `entity_members` pelo `legacy_member_id`, entidade = sessão ou primeira ativa). Sem linha da entidade: mantém dados legados.
2. Escrita: `routes/profile/handlers/personal.py` grava em `members` (transição) e chama `mirror_member_to_entity` só na entidade resolvida (`resolve_profile_entity_id`). Email de login atualizado em `entity_users` dessa entidade. Outras entidades não mudam (regra 5).
3. Testes: `tests/test_entity_personal_data_v1.py` (3). Suite de entidade e auth: 73 passam.

Pendente:
- Unicidade de email no "Meus dados" continua global (checagem legada em `users`/`members`, que são únicos globais). Relaxar para por entidade exige tirar a unicidade global de `members`/`users` (fase F).
- Escrita usa os dados legados como fonte para os campos que o formulário não envia (morada, género, formação): podem ficar desatualizados entre entidades. Aceitável na transição.
- Produção: backfill de `profile_custom_fields` (o backfill da 0003 copiou `'{}'`). Precisa de backup e aprovação.
- Revisão visual de "Meus dados" antes de deploy.
