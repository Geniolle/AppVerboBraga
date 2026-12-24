# Modelo de dados multi-tenant (entidade + utilizador)

Estado: proposta para aprovação. Nada implementado.

## 1. Regras de negócio (fonte: respostas do dono do produto)

1. Toda linha de dados de negócio pertence a **uma entidade** (`entity_id`) e é criada por **um utilizador da entidade** (`entity_user_id`).
2. Registos nunca são partilhados entre entidades.
3. Login é sempre por **entidade + e-mail**. Password é por entidade (pode ser igual ou diferente, mas é guardada separadamente).
4. Um e-mail presente em várias entidades: no login aparece a escolha de entidade, só com as entidades onde o utilizador está ativo.
5. Dados pessoais (nome, contactos, morada, etc.) são **por entidade**. Não há dados de pessoa partilhados entre entidades.
6. Acesso é definido por **perfil + funções** atribuídas no dado mestre. Sem função = sem acesso ao menu/seção/registo.
7. Não existe superadmin com acesso a dados de entidades. O *owner* só faz configurações globais disponíveis para as entidades, sem acesso a dados de negócio.
8. Histórico de alterações obrigatório.
9. Soft-delete agora; purga física planeada (política de retenção) para não sobrecarregar a base.
10. Volume alto e crescente. Estrutura desde já preparada para milhões de linhas por tabela.
11. Departamento existe; a visibilidade é dada pelas funções, não pelo departamento.
12. Não há troca de entidade sem novo login.

## 2. Estado atual (diagnóstico)

| Tabela | Problema para o modelo acima |
|---|---|
| `users` | Sem `entity_id`. `login_email` e `password_hash` são globais. Viola regras 3 e 4. |
| `members` | Dados pessoais globais. Viola regra 5. |
| `member_entities` | Liga pessoa a entidade (N:N). Correta, mas sem perfil por entidade. |
| `process_records` | Já tem `entity_id`, índice e unique por entidade. Não é usada pelo AppReporte. |
| `members.profile_custom_fields` | Guarda registos de processo como JSON dentro de texto. Sem `entity_id`. Viola regra 1. |
| `process_records.created_by_user_id` | Aponta para `users` global, não para o utilizador da entidade. |
| `process_view_authorization_rules` | Tem `entity_id`, mas filtra por `profile_name` em texto, não por função. |

Dados atuais (verificado em produção): membros 4 e 163 estão só na entidade **1 (Verbo Braga)**. Logo, os registos AppReporte deles devem pertencer à entidade 1. Confirmar antes de migrar.

## 3. Princípio de desenho: integridade por chave composta e numeração por entidade

**Numeração por entidade.** O `id` é sequencial dentro de cada entidade (1, 2, 3, …) e pode repetir-se entre entidades. A chave primária de cada tabela de negócio é `(entity_id, id)`.

- Sequência por entidade: tabela `entity_sequences (entity_id, table_name, last_value)`. Próximo id obtido com `UPDATE … SET last_value = last_value + 1 … RETURNING last_value` na mesma transação da inserção. Concorrência segura sem colisão.
- Consequência: nenhum acesso pode usar só `id`. Toda consulta por id inclui `entity_id`. Rotas e código que hoje usam `id` global precisam de revisão.

**Chave composta.** Toda tabela filha guarda `entity_id` e referencia o pai com `(entity_id, id)`. Assim o banco recusa, por construção, ligar um registo da entidade A a um utilizador ou função da entidade B.

Cada tabela pai tem `PRIMARY KEY (entity_id, id)` (ou `UNIQUE (entity_id, id)` quando a PK já é outra).

```sql
ALTER TABLE entity_users ADD CONSTRAINT uq_entity_users_ent_id UNIQUE (entity_id, id);

-- filha só aponta para utilizador da mesma entidade
ALTER TABLE process_records
  ADD CONSTRAINT fk_pr_created_by
  FOREIGN KEY (entity_id, created_by_entity_user_id)
  REFERENCES entity_users (entity_id, id);
```

## 4. Tabelas centrais

### 4.1 `entity_users` (novo) — identidade de login por entidade

Substitui o uso de `users` como login global.

| Coluna | Tipo | Notas |
|---|---|---|
| entity_id, id | PK composta; `id` sequencial por entidade | |
| entity_id | int NOT NULL FK entities | |
| member_id | int NOT NULL, FK composta `(entity_id, member_id)` -> `entity_members` | pessoa de origem |
| login_email | citext NOT NULL | normalizado em minúsculas |
| password_hash | text NULL | **sem migração de passwords.** NULL até o utilizador definir senha nova na entidade |
| account_status | varchar | active / inactive / locked |
| is_active | boolean NOT NULL | |
| last_login_at | timestamptz | |
| created_at, updated_at | timestamptz | |

Constraints:
- `UNIQUE (entity_id, login_email)`
- `UNIQUE (entity_id, member_id)`
- `UNIQUE (entity_id, id)`

Login: `WHERE login_email = :e AND entity_id = :ent` (índice unique). Para descobrir entidades de um e-mail: `WHERE login_email = :e AND is_active` (índice em `login_email`), usado só na tela de escolha de entidade.

### 4.2 `entity_members` (substitui `members`) — pessoa dentro da entidade

| Coluna | Notas |
|---|---|
| entity_id, id | PK composta; `id` sequencial por entidade |
| full_name, email, phones, address, birth_date, … | campos atuais de `members` |
| profile_custom_fields | JSONB (campos de perfil configuráveis) |
| created_at, updated_at, deleted_at | |

Cada entidade tem as suas próprias linhas de pessoa. A mesma pessoa em duas entidades são duas linhas independentes (regra 5). Não existe tabela global `members`.

`member_entities` deixa de ser necessária como ponte de identidade: a presença numa entidade é a própria linha de `entity_members`. Estado (`status`, datas de entrada/saída) fica nessa linha.

### 4.4 Funções e permissões

```
roles                       (entity_id, id)  UNIQUE; name UNIQUE (entity_id, name)
entity_user_roles           (entity_id, entity_user_id, role_id)  PK
                            FK (entity_id, entity_user_id) -> entity_users
                            FK (entity_id, role_id)        -> roles
role_permissions            (entity_id, role_id, resource_type, resource_key, action, scope)
```

- `resource_type`: `menu`, `section`, `process`, `record`.
- `action`: `view`, `create`, `update`, `delete`, `export`.
- `scope`: `own` (criado por mim ou sou responsável), `department`, `entity`.

Substitui a lógica por `profile_name` em `process_view_authorization_rules` (migrar as regras existentes para `role_permissions`).

Regra de decisão: utilizador vê um registo se existe permissão `action=view` com `resource_key` correspondente e `scope` que cobre o registo. Sem permissão = 404 (não revelar que existe).

### 4.5 `process_records` (revisão)

| Coluna | Tipo | Notas |
|---|---|---|
| id | bigint PK | |
| entity_id | int NOT NULL | |
| menu_key | varchar NOT NULL | |
| record_id | uuid NOT NULL | público, único por entidade |
| section_key | varchar | |
| state | varchar | |
| values | jsonb NOT NULL | campos dinâmicos |
| owner_entity_user_id | bigint | responsável |
| created_by_entity_user_id | bigint NOT NULL | |
| updated_by_entity_user_id | bigint | |
| created_at, updated_at | timestamptz NOT NULL | |
| deleted_at | timestamptz | soft-delete |
| deleted_by_entity_user_id | bigint | |
| version | int NOT NULL DEFAULT 1 | controlo de concorrência |

Constraints:
- `UNIQUE (entity_id, record_id)`
- `UNIQUE (entity_id, id)`
- FKs compostas para `entity_users` (created/updated/deleted/owner).
- FK composta para `menus`/`process` de configuração da mesma entidade.

Índices (por padrão de consulta, não por suspeita):

```sql
-- listagem por menu, mais recentes primeiro, só ativos
CREATE INDEX ix_pr_list ON process_records (entity_id, menu_key, created_at DESC, id)
  WHERE deleted_at IS NULL;

-- "meus registos" (scope own)
CREATE INDEX ix_pr_owner ON process_records (entity_id, owner_entity_user_id, created_at DESC)
  WHERE deleted_at IS NULL;

-- chave JSON filtrada com frequência (exemplo: sala)
CREATE INDEX ix_pr_sala ON process_records (entity_id, menu_key, ((values->>'custom_sala')))
  WHERE deleted_at IS NULL;
```

Campos JSON: índice só nas chaves usadas em filtro. Campo usado em relatório ou ordenação frequente vira coluna tipada.

### 4.6 `process_record_audit` (novo) — histórico

| Coluna | Notas |
|---|---|
| id | bigint PK |
| entity_id | obrigatório |
| record_id | uuid |
| action | create / update / delete / restore |
| actor_entity_user_id | quem |
| changed_at | timestamptz NOT NULL |
| before, after | jsonb (ou diff) |
| request_id | para rastrear pedido |

- Append-only: o role da aplicação só tem `INSERT` e `SELECT` nesta tabela (sem `UPDATE`/`DELETE`).
- Particionada por mês em `changed_at`. Retenção definida por política; partições antigas vão para arquivo.
- Gravada na mesma transação da alteração.

## 5. Isolamento na base (defesa em profundidade)

1. **Aplicação:** toda consulta inclui `entity_id` vindo da sessão, nunca do pedido.
2. **Row-Level Security** nas tabelas com `entity_id`:

```sql
ALTER TABLE process_records ENABLE ROW LEVEL SECURITY;
ALTER TABLE process_records FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON process_records
  USING (entity_id = current_setting('app.entity_id', true)::int)
  WITH CHECK (entity_id = current_setting('app.entity_id', true)::int);
```

3. Em cada transação da aplicação: `SET LOCAL app.entity_id = :entity_id;` (SET LOCAL, porque há pool de ligações).
4. Role da aplicação **sem** `BYPASSRLS` e sem ser owner das tabelas. Migrações usam outro role.
5. Owner (configurações globais) usa tabelas próprias (`platform_settings`) sem `entity_id` de dados de negócio. Sem rota que leia `process_records` fora de uma entidade.

## 6. Login e sessão

Fluxo:
1. Pedido com `login_email` + `password`.
2. Buscar `entity_users` ativos com esse e-mail (e entidade ativa).
3. 0 resultados → erro genérico (não revelar se e-mail existe).
4. 1 resultado → validar password nessa entidade, criar sessão.
5. >1 resultado → validar password **em cada candidata** antes de mostrar a lista, ou mostrar lista só após autenticação parcial. Não listar entidades a quem não provou o e-mail.
6. Sessão guarda `entity_id`, `entity_user_id`, `member_id`. Trocar de entidade = novo login (regra 12).
7. Limite de tentativas por `(entity_id, login_email)` e por IP.

Recomendado: passo 5 com password única por tentativa, para não enumerar entidades.

**Diretório de acesso:** `entities.login_directory`, único, em minúsculas (3 a 30 letras sem acento, números ou hífen). Todas as entidades têm um: define-se na ficha e, se a entidade ainda não tiver, é criado a partir do nome (`build_login_directory_v1`).
- Campo **Entidade** no login, opcional, com `@` fixo. Preenchido: só se valida a password dessa entidade. Vazio: fluxo acima.
- Diretório inexistente dá o mesmo "Credenciais inválidas". Na redefinição da palavra-passe, a mensagem é sempre a mesma e só essa entidade envia email.
- `GET /entrar/{diretorio}` guarda o diretório num cookie (1 ano) e abre o login já preenchido, com nome e logotipo da entidade. O nome só aparece por este link ou depois de entrar com o diretório.
- Entrar com o campo vazio apaga o diretório guardado.
- Código: `appgenesis/services/login_directory.py`.

## 7. Performance e volume

- Chaves `bigint` nas tabelas de crescimento (`process_records`, `process_record_audit`).
- Paginação por *keyset* `(created_at, id)`, nunca `OFFSET` em tabelas grandes.
- Índices parciais `WHERE deleted_at IS NULL` para o caminho quente.
- `pg_stat_statements` ativo; revisar consultas lentas por entidade.
- Pool de ligações (PgBouncer em modo transação, compatível com `SET LOCAL`).
- Quando uma tabela passar de um limiar (a definir com medição), particionar `process_records` por hash de `entity_id` (ex.: 16 partições). Tabelas de auditoria já particionadas por tempo.
- Contagens pesadas em tabela própria atualizada por job, não `COUNT(*)` na listagem.

## 8. Soft-delete e purga

- `deleted_at` + `deleted_by_entity_user_id`. Leituras normais excluem `deleted_at IS NOT NULL`.
- Purga futura: job que move registos apagados há mais de N anos para `process_records_archive` (mesma estrutura, particionada), depois remove. Política de retenção por tipo de dado, definida com o dono do produto.
- Auditoria não é purgada pela mesma regra; segue a sua própria retenção.

## 9. Plano de migração (fases)

Pré-requisito: `pg_dump` completo antes de cada fase, em `~/backups/`.

1. **Fase 0 (sem mudança de comportamento):** criar `entity_users`, `entity_members`, `entity_sequences`, `roles`, `entity_user_roles`, `role_permissions`, `process_record_audit`. Preencher a partir dos dados atuais.
   - `entity_users`: uma linha por (entidade, pessoa com acesso). **Sem cópia de passwords.** `password_hash` fica NULL.
   - Ativação: o utilizador pede definição de senha na entidade (fluxo de "primeiro acesso / esqueci a senha", com token de uso único e expiração). Login sem `password_hash` é recusado com mensagem para solicitar senha.
   - Renumeração pré-go-live: reatribuir `id` por entidade (1, 2, 3, …) em `entity_users`, `entity_members`, `process_records` e tabelas filhas, com mapa `id antigo -> id novo` por entidade, FKs atualizadas, tudo numa transação com backup antes.
2. **Fase 1 (dupla escrita):** a aplicação passa a gravar em tabelas novas e continua a ler das antigas.
3. **Fase 2 (AppReporte):** mover `process_records__app_reporte` de `members.profile_custom_fields` para `process_records`, com `entity_id = 1` para os membros 4 e 163. Script idempotente, com validação de contagem antes/depois.
4. **Fase 3 (leitura nova):** trocar leituras para as tabelas novas. Manter as antigas só para leitura.
5. **Fase 4 (RLS e roles):** ativar RLS, role sem `BYPASSRLS`, testes de isolamento.
6. **Fase 5 (limpeza):** remover chaves `process_records__*` de `profile_custom_fields` e colunas antigas, só depois de validação em produção.

Testes obrigatórios antes de cada fase em produção:
- Utilizador da entidade A não lê, altera nem referencia registo da B (API e SQL direto com o role da aplicação).
- Mesmo e-mail em duas entidades com passwords diferentes entra só na entidade correta.
- Utilizador inativo numa entidade não aparece na escolha de entidade.

## 10. Decisões tomadas e pontos em aberto

**Decidido:**
- AppReporte dos membros 4 e 163 pertence à entidade 1 (Verbo Braga).
- Sem migração de passwords. Cada entidade exige definição de senha nova.
- `members` global descontinuada; substituída por `entity_members` por entidade.
- `id` sequencial por entidade, reiniciado em 1 em cada entidade, repetível entre entidades. Renumeração permitida enquanto não há go-live.

- Chave da entidade: `entities.id` (confirmado). `entity_number` não é usado como chave.

**Em aberto:**
1. Política de retenção (anos antes de arquivar, por tipo de dado).
3. Limiar de volume para particionar `process_records` por `entity_id`. Medir após fase 2.
4. Renumeração: confirmar que pode ser feita agora, em produção, com backup, antes do go-live.
