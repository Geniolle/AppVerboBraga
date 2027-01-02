# Refactor Roadmap

## Objetivo

Estruturar uma refatoração melhor para o `AppGenesis` sem reiniciar a reorganização já em curso.
O projeto já saiu do formato monolítico original, mas ainda mantém acoplamentos fortes entre rotas, serviços, queries SQL, templates e JavaScript do ecrã principal.

Esta proposta prioriza:

- mudanças pequenas e reversíveis;
- redução de acoplamento;
- extração de responsabilidades por domínio;
- aumento de cobertura útil de testes;
- eliminação gradual de pontos centrais de risco.

## Diagnóstico Atual

### O que já está melhor

- Já existe separação inicial por `config`, `db`, `models`, `routes`, `services`, `repositories`, `schemas`.
- Os routers novos por domínio já estão publicados em `appgenesis/app.py`.
- Há testes básicos para auth, profile, menu settings e WhatsApp.
- Há migrações, scripts operacionais e uma divisão inicial entre backend e assets.

### Estado medido em 2026-11-28

Os números abaixo desta secção são históricos. Medição atual (`wc -l`, `grep`):

| Item | Valor |
|---|---|
| `from appgenesis.core import *` / `import *` em `appgenesis/` | 0 |
| Importadores explícitos de `appgenesis.core` | 25 em `appgenesis/`, 16 em `tests/`, 12 em `scripts/` |
| Funções de topo redefinidas no mesmo módulo (`appgenesis/`) | 0 |
| SQL direto em `appgenesis/routes` (`session.execute/scalar/get`, `select/update/delete(`) | 67 linhas (34 em `routes/users`) |
| `menu_settings.py` / `services/page.py` | 1720 / 1466 linhas |
| `routes/profile/profile_handlers.py` / `settings_handlers.py` | 2654 / 1391 linhas |
| `templates/new_user.html` / `static/js/new_user.js` / `static/css/new_user.css` | 2567 / 10721 / 7133 linhas |
| Testes / migrations | 98 ficheiros / 24 migrations |
| Módulos pagos | `domains/modules/permissions.resolve_module_access` existe; nenhuma rota o chama |

### Principais problemas que ainda travam a refatoração

1. `appgenesis/core.py` continua a ser um agregador global de framework, settings, DB, modelos e utilitários.
   Hoje 24 módulos ainda dependem de `from appgenesis.core import *`.

2. As rotas continuam com lógica de aplicação e acesso a dados embutidos.
   Há pelo menos 59 ocorrências de `session.execute/select/update/delete` dentro de `appgenesis/routes`.

3. Os serviços estão grandes e misturam responsabilidades.
   Exemplos:
   - `appgenesis/menu_settings.py`
   - `appgenesis/services/page.py`
   - `appgenesis/routes/profile/profile_handlers.py`
   - `appgenesis/routes/profile/settings_handlers.py`

4. O ecrã principal continua monolítico no frontend.
   Exemplos:
   - `templates/new_user.html` com ~2000 linhas
   - `static/js/new_user.js` com ~2300 linhas
   - `static/css/new_user.css` com ~1500 linhas

5. Há duplicação de normalização e regras entre Python e JavaScript.
   Funções de processo dinâmico e de menu aparecem dos dois lados com regras semelhantes.

6. Os repositórios existem, mas ainda têm uso marginal.
   A maior parte das queries continua espalhada entre rotas e serviços.

7. Ainda existem sinais de texto corrompido/mojibake na aplicação.
   Isso precisa ser tratado como dívida transversal e não como detalhe cosmético.

## Direção Arquitetural Recomendada

Em vez de uma refatoração "big bang", a melhor estrutura é aprofundar a divisão atual em 4 camadas pragmáticas:

### 1. HTTP / Presentation

Responsável por:

- routers FastAPI;
- leitura de `Request/Form/Query`;
- conversão de erros para `RedirectResponse/TemplateResponse/JSONResponse`;
- composição mínima de contexto de página.

Estrutura sugerida:

```text
appgenesis/http/
  deps/
  presenters/
  responses/
```

Se não quiser renomear tudo agora, manter `routes/` e introduzir subpastas claras:

```text
appgenesis/routes/<dominio>/
  router.py
  handlers/
  presenters/
```

### 2. Application / Use Cases

Responsável por:

- regras de negócio de cada fluxo;
- validações de aplicação;
- coordenação entre repositórios, integrações e policies;
- retorno de DTOs/resultados sem dependência de FastAPI/Jinja.

Estrutura sugerida:

```text
appgenesis/use_cases/
  auth/
  users/
  entities/
  profile/
  menu_settings/
  dashboard/
```

### 3. Domain

Responsável por:

- entidades de domínio já existentes via models;
- regras puras;
- enums;
- policies;
- normalização reutilizável.

Estrutura sugerida:

```text
appgenesis/domain/
  auth/
  users/
  entities/
  profile/
  menu_settings/
  shared/
```

### 4. Infrastructure

Responsável por:

- SQLAlchemy repositories;
- email;
- OAuth;
- WhatsApp;
- storage de logos;
- bootstrap/migração técnica.

Estrutura sugerida:

```text
appgenesis/infrastructure/
  db/
  email/
  oauth/
  whatsapp/
  storage/
```

## Estrutura Alvo por Domínio

O melhor corte aqui não é "por tipo técnico" apenas, mas por feature.
O projeto já está perto disso nas rotas; falta levar o mesmo princípio para serviços, repositórios e frontend.

### Auth

Separar:

- login/logout/session;
- OAuth;
- convite/ativação;
- métricas do login admin.

Sugestão:

```text
appgenesis/use_cases/auth/
  login.py
  oauth_login.py
  invite_user.py
  accept_invite.py
  admin_metrics.py
```

### Users

Separar:

- criação;
- atualização;
- reenvio de convite;
- remoção/bloqueio;
- resolução de entidade do utilizador;
- políticas de permissão.

### Entities

Separar:

- criação;
- atualização;
- remoção;
- upload/logo;
- regras de `profile_scope`;
- numeração interna.

### Profile

Separar:

- dados pessoais;
- morada;
- formação;
- verificação WhatsApp;
- processos dinâmicos;
- montagem do perfil para renderização.

### Menu Settings

`appgenesis/menu_settings.py` deve virar um package próprio.

Sugestão:

```text
appgenesis/menu_settings/
  __init__.py
  constants.py
  normalizers.py
  field_options.py
  repository.py
  service.py
  visibility.py
```

Hoje esse ficheiro mistura:

- constantes;
- normalização;
- correção de texto;
- queries SQL;
- regras de negócio;
- persistência;
- ordenação;
- segurança de menus do sistema.

## Refatoração Prioritária por Fases

## Fase 0: Consolidar Base

Objetivo: parar de aumentar a dívida durante a refatoração.

Entregas:

- remover novos usos de `from appgenesis.core import *`;
- adotar imports explícitos nos ficheiros novos/alterados;
- criar guideline curta para handlers, use cases e repositories;
- ampliar testes antes de mexer nos módulos mais instáveis.

Testes a adicionar primeiro:

- `tests/routes/test_users_create.py`
- `tests/routes/test_entities_create.py`
- `tests/routes/test_profile_personal.py`
- `tests/services/test_page_context.py`
- `tests/menu_settings/test_visibility.py`

## Fase 1: Matar o `core.py`

Objetivo: eliminar o hub global de dependências.

Extrair para módulos específicos:

- `appgenesis/http/templates.py`
- `appgenesis/http/session_middleware.py`
- `appgenesis/db/session.py`
- `appgenesis/config/settings.py`
- `appgenesis/integrations/oauth.py`
- `appgenesis/domain/constants.py` ou módulos equivalentes por domínio

Regra:

- nenhum módulo novo deve importar `core.py`;
- módulos antigos passam a migrar por toque;
- `core.py` fica temporariamente como compat layer curta, depois é removido.

## Fase 2: Levar SQL para Repositories

Objetivo: tirar queries das rotas.

Prioridade:

1. `routes/users/*`
2. `routes/entities/*`
3. `routes/profile/profile_handlers.py`
4. `routes/auth/*`

Criar repositórios por agregado:

```text
appgenesis/repositories/
  user_repository.py
  member_repository.py
  entity_repository.py
  profile_repository.py
  menu_settings_repository.py
```

Regra prática:

- router não faz `select/update/delete`;
- router chama use case;
- use case chama repository.

## Fase 3: Dividir os serviços grandes

Objetivo: substituir serviços genéricos por casos de uso menores.

### `services/page.py`

Dividir em:

```text
appgenesis/use_cases/dashboard/get_home_dashboard.py
appgenesis/use_cases/page/build_new_user_page_context.py
appgenesis/use_cases/entities/get_entity_edit_data.py
appgenesis/use_cases/users/get_user_edit_data.py
```

### `services/auth.py`

Dividir em:

```text
appgenesis/use_cases/auth/passwords.py
appgenesis/use_cases/auth/invites.py
appgenesis/use_cases/auth/oauth.py
appgenesis/use_cases/auth/login_page.py
appgenesis/use_cases/auth/upsert_user_by_email.py
```

### `routes/profile/profile_handlers.py`

Dividir em handlers menores:

```text
appgenesis/routes/profile/handlers/personal.py
appgenesis/routes/profile/handlers/address.py
appgenesis/routes/profile/handlers/training.py
appgenesis/routes/profile/handlers/whatsapp.py
appgenesis/routes/profile/handlers/process_data.py
```

## Fase 4: Quebrar o ecrã `new_user`

Objetivo: reduzir o maior ponto de fragilidade do frontend.

### Templates

Separar `templates/new_user.html` em partials por card/área:

```text
templates/new_user/
  page.html
  sections/home_summary.html
  sections/profile_personal.html
  sections/profile_address.html
  sections/profile_training.html
  sections/dynamic_process.html
  sections/admin_users.html
  sections/admin_entities.html
  sections/admin_settings.html
```

### JavaScript

Separar `static/js/new_user.js` em módulos por feature:

```text
static/js/new_user/
  bootstrap.js
  navigation.js
  menu-tabs.js
  profile-form.js
  dynamic-process.js
  admin-users.js
  admin-entities.js
  admin-settings.js
  charts.js
  utils.js
```

### CSS

Separar `static/css/new_user.css` por blocos de UI:

```text
static/css/new_user/
  base.css
  layout.css
  cards.css
  forms.css
  tabs.css
  dashboard.css
  profile.css
  admin.css
```

Regra importante:

- o backend deve entregar um bootstrap JSON estável;
- o JS deve consumir esse bootstrap;
- evitar duplicar normalização de regras de negócio no browser.

## Fase 5: Fechar dívidas transversais

Objetivo: estabilizar a manutenção.

Incluir:

- correção sistemática de mojibake;
- centralização de mensagens PT-PT;
- tipagem melhor de DTOs e resultados;
- padronização de erros de validação;
- smoke tests dos principais fluxos;
- revisão de logs para não expor dados sensíveis.

## Ordem Recomendada de Ataque

Se for para executar isto com menor risco, a ordem mais eficiente é:

1. testes de regressão dos fluxos críticos;
2. eliminação progressiva de `core.py`;
3. extração de repositories/use cases nas rotas de utilizadores e entidades;
4. split de `menu_settings.py`;
5. split de `services/page.py`;
6. split do ecrã `new_user`;
7. limpeza de encoding e mensagens.

## O Que Não Vale a Pena Fazer Agora

- renomear toda a árvore do projeto de uma vez;
- trocar framework ou ORM;
- criar arquitetura excessivamente abstrata;
- mover tudo para patterns complexos sem cobertura de testes;
- mexer no frontend e backend ao mesmo tempo no mesmo fluxo sem testes antes.

## Primeiros PRs Recomendados

### PR 1

Escopo:

- adicionar testes de criação de utilizador, entidade e update de perfil;
- introduzir imports explícitos nos ficheiros tocados;
- documentar guideline de camadas.

### PR 2

Escopo:

- criar `member_repository.py` e `menu_settings_repository.py`;
- migrar queries de `routes/users/create_handler.py`;
- criar use case `create_user`.

### PR 3

Escopo:

- migrar `routes/entities/create_handler.py` para use case próprio;
- isolar upload de logo em serviço/repositório de storage.

### PR 4

Escopo:

- dividir `menu_settings.py` em package;
- manter API pública compatível temporariamente.

### PR 5

Escopo:

- extrair `build_new_user_page_context`;
- começar a quebrar `new_user.html` e `new_user.js`.

## Critérios de Conclusão da Refatoração

Considerar a refatoração bem estruturada quando:

- `core.py` deixar de ser ponto central;
- routers deixarem de fazer SQL direto;
- `menu_settings.py`, `page.py` e `new_user.*` deixarem de ser ficheiros gigantes;
- cada fluxo crítico tiver testes de regressão;
- o frontend principal estiver dividido por secções reutilizáveis;
- não houver texto PT-PT corrompido nos fluxos principais.

## Registo de execução

Cada etapa segue a regra 17 do `AGENTS.md`. Estado registado aqui.

| Etapa | Descrição | PR | Testes | Validação | Estado |
|---|---|---|---|---|---|
| 0 | Regra de execução por etapas e registo | #95 | n/a (docs) | revisão | concluída |
| 1 | Remover ferramentas de debug de flicker (`debug_flicker`) | #96 (deploy prd ok) | `test_debug_flicker_removed_v1.py` + CI (503 passed) | dev sem scripts de flicker, sem erros; prd healthy | concluída |
| 1b | Logs de depuração gated por flag no backend (`_debug_sessoes_*`, `_log_sessoes_*`, `_debug_process_editor_*`, `_log_process_editor_*`) | #101 (deploy prd ok) | `test_no_debug_logging_helpers_v1.py` + CI (511 passed) | dev/prd: páginas 200, sem tracebacks | concluída |
| 1c | Logs de depuração gated por flag no frontend (`navigation_reload_guard_v1.js`, `return_after_save.js`, `new_user.js`, `admin_subprocesses_v1.js`, `configurable_items_manager_core_v1.js`, `global_loading_overlay_v1.js`, `sidebar_global_refresh_v1.js`, `tabs_overflow_v1.js`) | - | - | - | pendente |
| 2 | Versão de assets automática (substitui `?v=` manuais) | (esta etapa) | `test_static_asset_version_v1.py` + CI (506 passed) | dev: 60 refs `/static/` com a mesma versão, sem erros na consola | concluída (prd no deploy) |
| 3 | Assets de código saem do volume de produção (`static_prod`) | #98 | `test_prod_compose_static_volumes_v1.py` + CI; `docker compose config` válido | prd: 1 logo, 1 foto, 1 `eventos.json` copiados para `app_*_prod` (checksums iguais); health 200; logo/foto/css 200; volume `app_static_prod` mantido como legado | concluída |
| 4 | Remover remendos de texto corrompido (JS `ui_text_cleanup`, `settings_process_tabs`, `_fix_common_mojibake`, tabela `??`) | (esta etapa) | `test_no_mojibake_literals_v1.py` + CI (509 passed); pyflakes 79→78 | dev e prd: 0 registos corrompidos (`DB_TARGETS`, leitura); páginas sem Ã/�, sem erros na consola | em curso |
| 5a | `new_user.html`: bootstrap inline (`window.__APPGENESIS_BOOTSTRAP__`, 30 chaves) → bloco JSON `#appgenesis-bootstrap` + `static/js/modules/app_bootstrap_v1.js` | #100 (deploy prd ok) | `test_app_bootstrap_json_v1.py` (2) + CI | dev: 30 chaves, dados corretos, 0 erros; prd 200 | concluída |
| 5b | `new_user.js` (10.721 linhas) por domínio: auth/menu/perfil/processos/utilizadores, uma fatia por PR, cada uma com teste e validação | ver registo 15 | ver registo 15 | ver registo 15 | concluída (numa só PR: divisão mecânica verificada por AST) |
| 5c | `new_user.css` (7.133 linhas) por componente, mantendo a ordem de cascata | ver registo 16 | ver registo 16 | ver registo 16 | concluída |
| 6 | Testes excluídos do CI e pyflakes bloqueante | - | - | - | pendente |
| 7 | Isolamento da lista de utilizadores por entidade da sessão; filtro no SQL; admins do sistema só para owner | #398 (deploy prd ok) | `test_scoped_users_isolation_v1.py` + CI (638 passed, 2 falhas pré-existentes) | dev: HTTP com login owner/legado, sem vazamento de emails; prd health 200, 0 membros com vínculo em 2 entidades | concluída |
| 8 | Alinhar números dos documentos ao código (medição 2026-11-28); modelo `EntityMenuData` (alembic check limpo) | #399 (deploy prd ok) | n/a (docs) | revisão | concluída |
| 9 | Remover `appgenesis/core.py`: 53 importadores passam à origem (`db.session`, `web.templates`, `config.settings`, `authlib`) | #400 (deploy prd ok) | CI (639 passed, 2 falhas pré-existentes); `app.routes` 13 = 13 | dev: login owner/legado, abas Administrativo com HTML de tamanho idêntico, sem traceback | concluída |
| 10 | Etapa 3: SQL de `routes/users/*` para `repositories/user_repository.py`; helpers duplicados de `create_user.py` removidos; owner só gere admins do sistema (`legado`/`owner`) e membros das suas entidades de dados; "último admin" sem query por candidato | #401 (deploy prd ok) | `test_scoped_users_isolation_v1.py` (+2) + CI (641 passed, 2 falhas pré-existentes) | dev: owner edita admin legado (ok) e é recusado ao editar utilizador comum da 1001 por POST direto; abas sem vazamento | concluída |
| 11 | Etapa 4: `profile_handlers.py` (2654) e `settings_handlers.py` (1391) partidos em `routes/profile/handlers/` (`auth_profile`, `personal`, `process_data`, `admin_lists`, `profile_common`, `sidebar_sections`, `menu_subprocess`) por AST, sem mudar corpos; 6 funções mortas removidas | #403 (deploy prd ok) | CI (641 passed, 2 falhas pré-existentes); 63 rotas iguais (método, caminho, função) | dev: 7 GET 200 e 16 POST sem 5xx (owner e admin legado), sem traceback | concluída |
| 12 | Segurança: criar/apagar menu partilhado e eliminar entidade exigem owner do tenant (antes bastava `is_admin_user`, que aceita `system_type=owner` ligado só a entidade legado); gravação em lote de sessões recusa pedido sem linhas | #406 (deploy prd ok) | `test_tenant_structure_guards_v1.py` (4) + CI (645 passed, 2 falhas pré-existentes) | dev: utilizador owner-em-legado recusado nas 4 rotas; owner verdadeiro cria menu; sem traceback | concluída |
| 13 | Etapa 8 (parcial): pyflakes bloqueante no CI; base a zero (146 imports mortos removidos, reexportações e imports de efeito em `__all__`, forward refs dos modelos em `TYPE_CHECKING`, 2 variáveis mortas) | #407 (deploy prd ok) | CI (645 passed); 63 rotas iguais; nenhum acesso por atributo a nome removido | dev: HTML de 3 páginas do owner idêntico a `master`; validações HTTP anteriores repetidas sem diferença | concluída; job Selenium não criado (precisa de app+Postgres+Chrome no runner) |
| 14 | Etapa 7: administrador de entidade legado por função (`is_entity_admin_v1`): gere membros (`default`), funções de membros e perfis de autorização da própria entidade; sem escalada (não cria/promove Admin/Super User/Legado, não mexe em funções de administrador nem noutros administradores). Corrige também a página de erro da criação de utilizador (rebentava com `UndefinedError` e não mostrava `errors`) | (esta etapa) | `test_entity_admin_v1.py` (4) + `test_create_user_use_case.py` (+1) + CI (652 passed, 2 falhas pré-existentes) | dev com filtro ligado: admin legado cria/edita membros, recusado em owner/outros admins/funções de admin/menus; membro 403; owner igual; 0 tracebacks | concluída |
| 15 | Etapa 5b: `static/js/new_user.js` (10.721 linhas) dividido em 16 scripts clássicos em `static/js/new_user/` (estado, menus, home, processo dinâmico ×3, navegação, Meu Perfil, construtores de processo, ligação aos runtimes, utilizadores, arranque, runtimes de Meu Perfil, retorno pós-gravação, secções, feedback de UI), carregados por ordem no template. Só declarações `function` mudaram de sítio (hoisting); todo o código que corre no load mantém a ordem original | (esta etapa) | AST: mesmas 358 instruções e mesma ordem das executáveis; 0 leituras de nomes de fatias posteriores no load (análise precisa e conservadora); `node --check` por ficheiro (também no CI); `test_new_user_js_parts_v1.py`; CI (637 passed) | dev, master vs branch: 13 URLs do owner + 6 do admin de entidade + 6 do membro, desktop e mobile, e cliques em todos os menus e abas: menu ativo, cards visíveis, aba ativa e URL idênticos; 0 erros JS | concluída |
| 16 | Etapa 5c: `static/css/new_user.css` (7.133 linhas) partido em 11 ficheiros consecutivos em `static/css/new_user/` (base, controlos de Meus dados, formulários/tabelas, configuração de processos, responsivo, layout de campos/entidade, paginação, formulários admin/botões, extras de Meus dados, empresa/entidade, processos de lista/agenda), carregados no mesmo ponto do template e pela mesma ordem: cascata igual. Mantida a chaveta `}` a mais pré-existente (linha 6476 do original, agora em `11_process_lists_agenda.css`), que faz o browser descartar a regra `.dynamic-process-list-title-group-v1`; corrigida a seguir (a regra era morta: classe sem uso desde `2f7c3e70`), com teste de chavetas equilibradas | (esta etapa) | concatenação igual byte a byte ao original; cortes só no nível de topo (fora de regras, `@media` e comentários); `test_new_user_css_parts_v1.py` | dev, master vs branch: estilos computados e caixas de 31.786 elementos (9 URLs do owner, desktop e mobile) iguais, exceto o spinner de loading em rotação | concluída |
| 17 | Etapa 8 (resto): job `browser` no CI com Postgres vazio, seed mínimo (`scripts/ci_seed_browser.py`: admin owner + menu Definições), app real com o filtro por função ligado e Chrome headless. Testes desatualizados corrigidos (perfil de autorização é aba de Administrativo; ids `admin-sidebar-sections-card-active` e `recent-entities-card`; rota `/settings/menu/edit` já não existe; wrapper `setActiveSubmenu`). 3 ficheiros sem browser voltam ao job `test` | (esta etapa) | job `browser`: 48 passed, 3 skipped, 15 em quarentena (precisam de processos com dados); job `test` verde | CI | concluída; quarentena documentada no workflow |
| 18 | Etapa 8 (fim da quarentena): seed do CI com entidade owner 1000, config de Empresa e processo de formulário `calendario` (só estrutura). Testes alinhados ao produto: editor abre em Geral (só leitura), Cancelar/Guardar pela aba Sessão, Guardar fica no editor com toast, Cancelar de campos-config abre o formulário primeiro, lista automática aponta para Administrativo > Perfil de autorização, cache buster dinâmico, erro inline sem segunda navegação. **Bug corrigido:** o menu Empresa abria vazio desde o #347 (`#empresa-card` só com scope `administrativo`); agora `administrativo,empresa` | (esta etapa) | job `browser`: 66 passed, 0 skipped, 0 em quarentena; job `test` verde; `test_empresa_card_scope_v1.py` | dev: Empresa mostra Dados da empresa; o card não aparece noutros menus (URL e cliques) | concluída |
| 19 | Etapa 6: `require_module_access` (domínio, 403, fail closed) e dependency `require_module(module_key)` (revalida a entidade da sessão com `get_current_user` antes de verificar o entitlement). Ainda não há rotas de módulo; o primeiro módulo usa a dependency em todas as rotas | (esta etapa) | `test_require_module_v1.py` (entidade ativa/inativa/expirada, core, inexistente, sem login, `entity_id` forjado: um mutante sem revalidação é apanhado); CI (660 passed); pyflakes | n/a (sem rota em produção que use o guard) | concluída |
| 20 | Dados em prd (pedido do utilizador): os menus das sessões Igreja (AppReporte, Ensaio, Frequência dos cultos, Membresia, Músicas, Stock, TAKEWAY, Whatsapp) e Tesouraria (Entradas) passam da entidade 1000 para a 1001 com SISTEMA Legado (só a 1001 os vê); Ausências fica na 1000, na sessão Geral, SISTEMA Default (todas as entidades). Só `sidebar_menu_settings` (9 linhas com `entity_id` 1000 → 1001 e `visibility_scopes` `["legado"]`; 1 linha `ausencias` com `sidebar_section` `geral`). Os registos destes menus já eram da 1001 (Membresia 113, Músicas 142); sessões vazias ficam escondidas, por isso não se alteraram sessões | (este PR, só registo) | ensaio numa cópia da BD no servidor (transação com contagens 9 e 1 verificadas) | prd, pela lógica da app: antes, 1000 e 1001 viam Igreja (9) e Tesouraria (1); depois, 1000 vê Geral (Agenda, Ausências, Home, Meus dados) e Sistema; 1001 vê Geral (com Ausências), Igreja (8), Tesouraria (Entradas) e Sistema. Backup `appgenesis-prod-pre-mover-menus-1001-20261129-071810.sql.gz`; health 200 | concluída |
| 21 | Dados em prd (pedido do utilizador): a 1001 não via os menus de Igreja e Tesouraria por falta de perfis de autorização (já antes da linha 20; o filtro por função está ligado). Criados na 1001, pelos repositórios da app, 9 perfis Legado (`appreporte`, `ensaio`, `frequencia_dos_cultos`, `membresia`, `musicas`, `stock`, `takeway`, `whatsapp`, `entradas`) com nível `v2:exibir,editar,criar` e acrescentados às funções LEGADO e USER (perfis anteriores mantidos) | (este PR, só registo) | ensaio numa cópia da BD no servidor; segunda corrida recusa duplicados (`duplicate_key`) | prd, pela lógica da app: antes, LEGADO (1) via Administrativo/Agenda/Home/Meus dados e USER (72) Agenda/Home/Meus dados; depois, ambos veem também os 9 menus. Backup `appgenesis-prod-pre-perfis-1001-20261129-075320.sql.gz`; health 200 | concluída |
| 22 | Dados em prd (pedido do utilizador): perfil de autorização Legado `ausencias` na 1001 (sessão Geral, `v2:exibir,editar,criar`), acrescentado às funções LEGADO e USER, para a 1001 ver o menu Ausências (Default da 1000) | (este PR, só registo) | ensaio numa cópia da BD no servidor | prd, pela lógica da app: LEGADO (1) e USER (72) passam a ver Ausências. Backup `appgenesis-prod-pre-perfil-ausencias-1001-20261129-080301.sql.gz`; health 200 | concluída |
| 23 | Dados em prd (pedido do utilizador): Definições (`sessoes`) passa a aparecer ao administrador legado da 1001, como o Administrativo. Perfil Legado `sessoes` na 1001 (sessão Sistema, `v2:exibir,editar,criar,eliminar`, igual ao perfil Administrativo) acrescentado só à função LEGADO; a função USER não o recebe. Nota: a app usa como chave do perfil a do menu quando a etiqueta coincide com um menu ("Definições" → `sessoes`), por isso a função recebe a chave lida da listagem | (este PR, só registo) | ensaio numa cópia da BD no servidor | prd, pela lógica da app: LEGADO (1) passa a ver Definições; USER (72) continua sem. Backup `appgenesis-prod-pre-perfil-definicoes-1001-20261129-145425.sql.gz`; health 200 | concluída |
| 24 | Dados em prd (pedido do utilizador): retirada a atribuição da função LEGADO (1001) ao utilizador 4 (IT VERBO BRAGA); `user_ids` da LEGADO passa de `[4]` a `[]`. A função mantém-se. Na aba Administradores do sistema a ficha só lista as funções da aba Funções administrativas da Owner (#491) | (este PR, só registo) | ensaio em transação no servidor (rollback) antes de gravar | prd, pela lógica da app: utilizador 4 na 1001 passa de 15 menus (LEGADO + Dados Básicos) a 4 (Dados Básicos: Agenda, Ausências, Home, Meus dados). Backup `appgenesis-prod-pre-retirar-legado-20261130-114228.sql.gz` | concluída |
| 25 | Dados em prd (pedido do utilizador): reposta a configuração do processo Meus dados (`sidebar_menu_settings` id 4, `meu_perfil`), perdida entre 2026-11-27 06:26 e 06:37 (logo após o deploy de #374; as duas linhas `meu_perfil` ficaram com a config quase vazia). Origem: `menu_config` da linha 4 no backup `appgenesis-prod-pre-sessao-legado-20261127-062622.sql.gz`; mantidas as chaves atuais (visibilidade, sessão `geral`, refresh). Causa exata ainda por confirmar | (este PR, só registo) | ensaio em transação no servidor (rollback) antes de gravar | prd: Meus dados volta a mostrar as abas Dados pessoais, Dados de agregado familiar, Dados de morada e Dados de treinamento (verificado no ecrã). Backup `appgenesis-prod-pre-restaurar-meus-dados-20261130-122857.sql.gz` | concluída |
| 26 | Dados em prd (pedido do utilizador): perfil de autorização `ausensias` ("Ausênsias", 1000, Default, função Dados Básicos) passa de menu "Todos os menus › Geral" (`todos@geral`) para só o menu Ausências (`ausencias`, cabeçalho `ausencias:todos`); o perfil Ausência só vale no seu processo. Ações mantidas (`v2:exibir,editar,criar`) | (este PR, só registo) | ensaio em transação no servidor (rollback) antes de gravar | prd, pela lógica da app (utilizadora 163 da 1001, Dados Básicos + Autorização Liderança): Agenda passa de exibir/editar/criar a exibir/editar (o + de novo agendamento deixa de aparecer); Home de exibir/editar/criar a exibir; Ausências mantém exibir/editar/criar. Backup `appgenesis-prod-pre-perfil-ausensias-20261130-153058.sql.gz` | concluída |
| 27 | Dados em prd (pedido do utilizador): Geral › Ausências › Ausência, campo `custom_nome_colaborador` ("Nome do colaborador") recebe `"auto_fill": "utilizador_logado"` na `menu_config` de `ausencias` (código em #502): preenchido com o nome do utilizador logado e só leitura; o servidor grava sempre esse nome | (este PR, só registo) | ensaio em transação no servidor (rollback) antes de gravar; a app lê a opção com `auto_fill` | prd: no formulário de nova ausência o campo aparece com o nome do utilizador logado e bloqueado (verificado no ecrã). Backup `appgenesis-prod-pre-autofill-ausencias-20261130-162406.sql.gz` | concluída |
| 28 | Dados em prd (pedido do utilizador): Ensaio > Responsável (`custom_responsavel`) recebe `"auto_fill": "utilizador_logado"` na `menu_config` de `ensaio` (código em #502): preenchido com o nome do utilizador logado e só leitura | (este PR, só registo) | ensaio com opção lida pela app (`auto_fill` presente) antes de gravar | prd: formulário Criar Ensaio mostra o nome do utilizador logado e bloqueado (verificado no ecrã). Backup `appgenesis-prod-pre-autofill-ensaio-20261201-104514.sql.gz` | concluída |
| 29 | Dados em prd (pedido do utilizador): Ensaio com estado na lista (`process_list_config.state_enabled = true`): aparece a coluna Estado, ativar/inativar, e Eliminar só nos inativos. Ordem dos campos e tamanhos ainda por fazer | (este PR, só registo) | ensaio com `resolve_dynamic_process_layout_config` (state_enabled true) antes de gravar | prd: coluna Estado (Ativo) visível na lista. Backup `appgenesis-prod-pre-ensaio-estado-*.sql.gz` | concluída |
| 30 | Dados em prd (pedido do utilizador): perfil de autorização `ensaio` (1001) passa de `v2:exibir,editar,criar` a `v2:exibir,editar,criar,eliminar`, para o ícone Eliminar aparecer nos ensaios inativos (usado pela função Louvor Básico e Dados Básicos) | (este PR, só registo) | ensaio em transação no servidor (rollback) antes de gravar | prd: Eliminar (ícone de lixo) visível no menu de ações dos ensaios inativos (verificado no ecrã). Backup `appgenesis-prod-pre-perfil-ensaio-eliminar-*.sql.gz` | concluída |
| 31 | Dados em prd (pedido do utilizador): Músicas > Url (`custom_url`) recebe `"open_link": true` na `menu_config` de `musicas` (entidade 1): ícone ao lado do campo que abre o link escrito (código no PR #538) | (este PR, só registo) | `musicas` com `custom_url` `open_link` true antes de gravar (backup `appgenesis-prod-pre-open-link-20261202-100103.sql.gz`) | prd: ícone de link ao lado do campo Url no formulário de Música, para utilizadores que veem o campo (Objeto) | Sim | concluída |
| 32 | Desvios da fase 1 do plano de teste em Meus dados: datas dd/mm/aaaa na visualização, mensagem de sucesso genérica, Guardar, interruptores Sim/Não, telefone sem espaços, visualização pela Ocupação da linha. Por decidir: Multiplicar ligado a campo de quantidade | #798 | CI test+browser; `test_meus_dados_desvios_v1.py` | staging como Colaborador | concluída |
| 33 | Campos adicionais por cabeçalho: ação Copiar campo, seleção do cabeçalho por campo e rótulos iguais em cabeçalhos diferentes com chaves internas próprias | #923 (draft) | CI test+browser (1.393 passed, 13 skipped; novo teste Selenium de cópia/cabeçalho); pyflakes, `node --check`, `git diff --check` | staging `6383ec3`: health healthy, arranque normal, sem traceback; validação visual manual aguarda autenticação de teste | em curso; merge e PRD pendentes |

### 2026-12-12 — Configuração sem rótulos fixos (PR #815, empilhado no #813)

- Etapas num só PR: abas (Suporte, Perfis, Administrativo, Definições) só da configuração; menus de sistema por entidade (`menusconfig01`); campos e título do cartão da entidade; rótulos dos subprocessos administrativos.
- Testes: suíte sem browser. Falha pré-existente, ignorada no CI: `tests/test_menu_move_diagnostic_browser.py` (`no such table: entities`).
- Por fazer: validação no staging e deploy. Fora do âmbito até decisão: Sim/Não, mensagens de erro, "Resumo Geral", "Dados pessoais".

### 2026-12-12 — Deploy em produção de `169df00d` (PR #813 e #815)
- Staging: `b95ef78a` validado (abas, rótulos, editor de Dados da empresa); mesmo conteúdo do `master` publicado.
- Backup antes: `appgenesis-prod-pre-169df00d-20261212-154409.sql.gz` (35 tabelas).
- Migrações: `auth_attempt_buckets01` → `menusconfig01`. Só atualizam configuração; linhas de menu por entidade antes e depois: 1001 = 10, 1000 = 8.
- Validação: `/health` e `/login` 200, contentor `healthy`, 0 tracebacks; abas e editor conferidos no ecrã.
- Reverter: repor o backup (as migrações de dados não têm downgrade).
- Por testar: criação de uma entidade nova no staging.

### 2026-12-13 — Reporte Infantil: campos ocultos pelo perfil, auto_fill e edição na lista
- Encontrado num teste Colaborador → Líder no staging: (1) campo obrigatório fora do Objeto do perfil bloqueava o gravar; (2) editar trocava o "Utilizador logado" gravado pelo de quem editava; (3) campos ocultos por regra abriam vazios na edição, e a regra Só leitura não se aplicava no ecrã.
- Regra: campo fora do Objeto do perfil mantém o valor gravado, não é obrigatório e não muda por envio direto; o valor de auto_fill gravado mantém-se ao editar.
- Testes: `tests/test_campos_ocultos_por_perfil_v1.py`. Validado num ambiente local com cópia da base de staging: criar com incidente, analisar, concluir, Resolução em só leitura, Responsável mantido.
- Staging (13/12, `f5bb6b50`): backup `appgenesis-staging-pre-pr818-20261213-063347.sql.gz`; sem migrações; Colaborador criou aula com incidente e o Líder analisou e concluiu; `/health` 200. Por fazer: merge e produção.

### 2026-12-13 — Deploy em produção de `2f46d4c8` (PR #818)
- Backup antes: `appgenesis-prod-pre-2f46d4c8-20261213-064502.sql.gz` (35 tabelas).
- Sem migrações e sem alteração de dados ou configuração. O PR #817 já estava em produção.
- Validação: contentor `healthy`, `/health`, `/login` e `/` 200, 0 tracebacks, JavaScript novo servido.
- Por testar: percurso no ecrã em produção (precisa de sessão iniciada pelo utilizador).

### 2026-12-13 — Objeto "Só no próprio" e registo concluído fechado (Reporte Infantil)
- Pedido: o Líder, em registos de outros, só altera Status do incidente, Resolução e Estado; concluído, o registo fica fechado para quem o criou.
- Código: token `:c` no Objeto (editor, servidor e ecrã); regra Só leitura com acionador oculto usa o gravado; ativar/inativar não é recusado por campos só de leitura.
- Defeitos antigos corrigidos no editor do perfil: gravar mudava a chave do perfil (a função perdia o menu); o Estado desaparecia do Objeto; um menu movido de sessão abria com outro menu escolhido.
- Testes: `tests/test_objeto_so_proprio_v1.py`, `tests/test_auth_profile_repository.py`. Validado num ambiente local com cópia do staging (Admin grava o perfil no ecrã; Colaborador cria; Líder conclui, inativa e reativa; Colaborador vê tudo só de leitura).
- Configuração a aplicar (staging e depois produção): no perfil do Líder, "Só no próprio" em Data, Tipo, Sala, Quantidade, Responsável, Resumo e Incidente; regras Só leitura (Status = Concluído) nesses campos.
- Por fazer: staging, produção; pendências no Home e no sino (PR seguinte).

### 2026-12-13 — Pendências no Home e no sino
- Regra configurável no processo, bloco no Home com "Abrir" e contador no sino; destinatários pelas permissões. Spec: `docs/specs/pendencias-home-sino-v1.md`.
- Testes: `tests/test_pendencias_home_sino_v1.py`. Sem migration Alembic.
- Validado no browser em ambiente local com dados de teste (gravar a regra, bloco no Home, "Abrir", concluir baixa o contador, sino, 375px). Destinatários restritos cobertos por testes unitários.
- Staging (f4b224dd, 2026-12-13): publicado com cópia da BD; configurados "Só no próprio" no perfil do líder, "Só leitura" por Status = Concluído e a regra de pendência. Validado: colaborador cria incidente sem alerta; líder vê sino e bloco, altera só Status, Resolução e Estado, conclui e a pendência sai; colaborador vê o registo fechado.
- Bug encontrado (já existia no master): o editor de Campos subsequentes mostra as regras "ocultar" da função de quem edita e grava-as como "Mostrar campo". Corrigido à mão no staging; falta corrigir o código antes de configurar a produção.
- Por fazer: correção do editor, produção.

## Editor de Campos subsequentes sem as regras de função (2026-12-13)

- Bug: o editor mostrava as regras "ocultar" da função de quem editava e, ao gravar, guardava-as como "Mostrar campo".
- Correção: a lista gravada fica em `_objeto_full` e as telas administrativas usam-na (`services/page.py`).
- Validado: teste novo; página do editor com e sem a correção em ambiente local (a regra da função só aparece sem ela).
- Staging (2026-12-13, ramo `stg` = 821 + 822, com cópia da BD): editor com 9 regras; depois de gravar continuam 9.
- Por fazer: produção; verificar lá se há regras de função gravadas (só leitura, com autorização).

### 2026-12-13 — Deploy de `cbff3edb` em produção (PRs 820, 821, 822)

- Backup: `appgenesis-prod-pre-cbff3edb-20261213-085022.sql.gz`. Sem migrações. `/health` 200, login 200, contentor `healthy`, logs sem erros.
- Configuração (entidade 1001), aplicada por script com as funções da aplicação: no perfil `appreporte_lider`, "Só no próprio" em 7 campos; regras de Campos subsequentes do `app_reporte` de 3 para 9 (6 de Só leitura por Status = Concluído); regra de pendência criada. 22 perfis antes e depois, só o do líder mudou.
- Verificado antes: produção sem regras gravadas pelo bug do editor.
- Por fazer: atribuir a função "reporte_infantil_lider" (0 utilizadores) e validar no ecrã em produção.

### 2026-12-13 — Cadeado configurável nas regras Só leitura

- Campos subsequentes: novo campo **Mostrar cadeado** (`show_lock`, padrão Não) nas regras Só leitura. Sem ele o campo fica bloqueado e a cinzento, sem cadeado.
- Atenção no deploy: as regras já gravadas passam a não mostrar cadeado até se ligar a opção.
- Validado: suíte do CI e `node --check`.
- Staging (2026-12-13, ramo `stg` = master + 824, com cópia da BD): perfil `appreporte` com Status incidente e Resolução do incidente só de leitura (`:v`); "Mostrar cadeado = Sim" na regra da Resolução. Visto como colaborador: cadeado só na Resolução.

### 2026-12-13 — Deploy de `6a3fefbf` em produção (PR 824)

- Backup: `appgenesis-prod-pre-6a3fefbf-20261213-162526.sql.gz`. Sem migrações. `/health` 200, login 200, contentor `healthy`, logs sem erros.
- Configuração (entidade 1001), aplicada por script: perfil `appreporte` de 7 para 9 entradas no Objeto (`custom_status:v`, `custom_resolucao_do_incidente:v`); 22 perfis antes e depois, só este mudou. Regras de Campos subsequentes 9 antes e depois; só a da Resolução passou a "com cadeado".
- A origem do perfil mantém-se "Igreja" em produção (no staging passou a "Relatórios" ao gravar).
- Por fazer: validar no ecrã em produção (sem utilizadores de teste lá).

### 2026-12-13 — Status e Resolução do incidente só para o líder

- Pedido: o colaborador não deve ver os dois campos (substitui o "só de leitura" registado acima).
- Perfil `appreporte` (entidade 1001): Objeto de 9 para 7 entradas, sem `custom_status:v` e `custom_resolucao_do_incidente:v`; 22 perfis antes e depois, só este mudou. Sem deploy de código.
- Staging: backup `appgenesis-staging-pre-ocultar-20261213-162832.sql.gz`. Visto no ecrã: colaborador não vê os campos (registo aberto e novo com incidente = Sim); líder vê e edita.
- Produção: backup `appgenesis-prod-pre-ocultar-20261213-163036.sql.gz`; `/health` 200, logs sem erros. Por validar no ecrã.

### 2026-12-13 — Deploy de `cd07b17b` em produção (PR 827)

- Menu da coluna Ações: "Inativar" e "Ativar" passam a ter texto e ícone.
- Staging: "Inativar" visto no ecrã como líder; "Ativar" coberto por teste (sem registos inativos).
- Produção: backup `appgenesis-prod-pre-cd07b17b-20261213-164322.sql.gz`. Sem migrações. `/health` 200, login 200, contentor `healthy`, logs sem erros. Por validar no ecrã.

### 2026-12-13 — Sem registos duplicados e estado só pelo registo (PR 829)

- Regra configurável por menu: campos que não podem repetir (`unique_fields`). Listas de processo sem botão Inativar/Ativar; o PR 827 foi revertido.
- Correção: nos registos por entidade o campo Estado do formulário não era gravado.
- Testes: suíte CI 1165 verdes.
- Duplicados ativos antes de configurar: staging 0 em 9, produção 0 em 2.
- Staging: backup `appgenesis-staging-pre-duplicados-20261213-165916.sql.gz`; regra = Data, Tipo de registo, Sala, Responsável. Visto no ecrã: duplicado recusado com mensagem; líder passa registo a Inativo (muda de bloco) e reativa; colaborador sem Inativar no menu e sem campo Estado. Copiar um registo inativo abre como Ativo; editar um inativo abre como Inativo.
- Risco: sem índice único na BD; dois pedidos no mesmo instante podem passar.
- Produção (2026-12-13): PR 829 publicado (6e8b9652); backup `appgenesis-prod-pre-duplicados-20261213-192649.sql.gz`; `/health` e login 200, 0 Traceback. Regra gravada no ecrã: Data, Tipo de registo, Sala, Responsável. Não testada a recusa de duplicado em produção.

### 2026-12-13 — Eliminar registo de processo não eliminava

- Causa: `_save_entity_process_record` não tratava `history_action=delete`; o pedido caía na criação ("Preencha: …"). Afetava Reporte Infantil, Agenda, Músicas, Ensaio e Ausências.
- Correção: `delete_process_record`; só elimina registos inativos, validado no servidor; permissão `eliminar` já era exigida na rota.
- Testes: suíte CI 1168 verdes.
- Staging (928b08ef): visto no ecrã como Admin Teste, registo de teste inativo eliminado com "Registo eliminado com sucesso."; 0 Traceback. Produção (2026-12-13): PR 831 publicado (39b32d2f); backup `appgenesis-prod-pre-eliminar-20261213-200908.sql.gz`; `/health` e login 200, 0 Traceback. Eliminar não testado em produção, para não apagar dados.

### 2026-12-13 — Colaborador só altera os próprios registos (Reporte Infantil)

- Perfil **AppReporte**: "Só no próprio" em Data, Tipo, Sala, Quantidade, Responsável, Resumo e Incidente. Só configuração, sem código.
- O Colaborador já só via os seus (Condição = Registo do utilizador); a mudança faz o servidor recusar também um pedido direto. Staging: recusado com "Sem permissão para alterar: Quantidade, Resumo da aula."
- Produção: aplicado e relido no ecrã. Ao gravar, a origem do perfil passou de "Igreja" para "Relatórios", como no staging.
- Roteiro de regressão: `docs/testes/plano-de-teste-staging.md`.

### 2026-12-13 — Calendário: número branco na data sob o ponteiro

- PR 833 em produção (dd62fcf6); backup `appgenesis-prod-pre-calendario-20261213-203420.sql.gz`; `/health` e login 200, 0 Traceback.

### 2026-12-13 — Sino abre um popup com as notificações

- O clique no sino deixa de mudar de página: mostra até 5 pendências com Abrir, o suporte e "Sem notificações.". Spec: `docs/specs/pendencias-home-sino-v1.md`. Produção: por publicar.

### 2026-12-13 — Home com um card por processo

- PR 834 (popup do sino) publicado em produção (99cd3eea), backup `appgenesis-prod-pre-sino-20261213-210359.sql.gz`, health e login 200, 0 Traceback.
- Home: um card por processo com pendências; o Resumo geral do sistema passa a card à parte, só para quem vê o Administrativo. Produção: PR 835 (aa7ec6f3), backup `appgenesis-prod-pre-cards-20261213-211357.sql.gz`, health e login 200, 0 Traceback.

### 2026-12-13 — Cards do Home no estilo painel

- Escolha do utilizador entre três exemplos. Contagem grande e "Abrir"; com várias pendências, chevron com a lista. Produção: PR 836 (545a0c8d), backup `appgenesis-prod-pre-painel-20261213-212641.sql.gz`, health e login 200, 0 Traceback. Staging atualizado para o master.

### 2026-12-13 — Card de suporte no Home

- Card para quem tem o menu Serviços e suporte: pedidos em aberto e "Abrir ticket" (ou "Ver tickets" para o Owner). Produção: PR 837 (830a94d9), backup `appgenesis-prod-pre-suporte-20261213-214249.sql.gz`, health e login 200, 0 Traceback.

### 2026-12-13 — Suporte: o servidor exige o menu

- Abrir, responder e confirmar tickets passam a exigir o menu Serviços e suporte (dado por função); antes bastava ter sessão. Owner continua a responder e é o único a mudar o estado. Produção: PR 838 (b3fdbc95), backup `appgenesis-prod-pre-suporte-acesso-20261214-052535.sql.gz`, health e login 200, 0 Traceback.

### 2026-12-14 — Pendências: valor inicial do campo que fecha

- Definições > Pendências ganha "Valor inicial do campo que fecha": ao gravar um registo que abre a pendência sem esse campo, o servidor grava o valor. Configurar "Em espera" no Reporte Infantil (staging e produção) depois do deploy. Registos antigos não mudam. Staging: verificado (Colaborador grava com incidente, Status "Em espera"). Produção: PR 839 (816997f3), backup `appgenesis-prod-pre-valor-inicial-20261214-053052.sql.gz`, health e login 200, 0 Traceback; `pending_rule` do `app_reporte` ganhou `initial_value` = Em espera (1 regra antes e depois).

### 2026-12-14 — Guardar fecha o registo aberto pelo sino ou pelo Home

- `open_record` sai do endereço quando é lido; antes, a página voltava ao mesmo endereço depois de Guardar e reabria o detalhe. Produção: por publicar.

### 2026-12-14 — Abas de consulta

- Processos tipo lista ganham abas de consulta configuráveis (`menu_config.query_tabs`): registos de outra aba filtrados por um campo, sem duplicar. Primeira: "Reporte Ocorrência" no Reporte Infantil. O PR 840 foi publicado (b9457cf8, backup `appgenesis-prod-pre-guardar-fecha-20261214-054310.sql.gz`, health e login 200). Validado no staging (Líder: filtro, abrir, Guardar volta à aba, endereço direto; Admin: formulário nas Definições). Produção desta etapa: por publicar (PR 841).
- Produção (dados, 2026-12-14): campo Data do Reporte Infantil passa a seguir o calendário (antes: desligado); entidade 1001 com calendário de trabalho ativo, quarta e domingo (antes: desativado, 0 dias). Backup `appgenesis-prod-pre-calendario-20261214-061413.sql.gz`; 2 registos existentes, 0 fora desses dias; health e login 200, 0 Traceback.
- Produção (2026-12-14): PR 841 publicado (cc6319f6, backup `appgenesis-prod-pre-aba-consulta-20261214-061732.sql.gz`, health e login 200, 0 Traceback). Aba "Reporte Ocorrência" criada no Reporte Infantil (antes: 0 abas de consulta; depois: 1). Ecrã de produção não validado no browser.

### 2026-12-14 — Ocultar abas no perfil de autorização

- O perfil ganha **Ocultar abas** (primeiro uso: Colaborador sem "Reporte Ocorrência"). Validado no staging por HTTP (perfil do Colaborador grava a opção, lista de abas vem vazia, gravar na aba oculta é recusado, Cabeçalho sem a aba de consulta); sem validação visual. Produção desta etapa: por publicar (PR 842).
- Produção (2026-12-14): PR 842 publicado (9a97b06d, backup `appgenesis-prod-pre-ocultar-abas-20261214-064856.sql.gz`, health e login 200, 0 Traceback). Perfil `appreporte` passa a ocultar "Reporte Ocorrência" (antes: nenhuma aba oculta; 22 perfis, só este mudou).

### 2026-12-14 — Ocultar registos inativos no perfil

- A lista **Ocultar** do perfil ganha **Registos inativos** (primeiro uso: Colaborador no Reporte Infantil). Produção desta etapa: por publicar.
- Produção (2026-12-14): PR 843 publicado (7cea5db7, backup `appgenesis-prod-pre-ocultar-inativos-20261214-070225.sql.gz`, health e login 200, 0 Traceback). Perfil `appreporte` passa a ocultar também os registos inativos (antes: só "Reporte Ocorrência"; 22 perfis, só este mudou). Validado no staging no ecrã do Colaborador; ecrã de produção não validado.

### 2026-12-14 — Ações da lista configuráveis por aba

- Copiar, Editar e Eliminar ligam-se por aba em Administrativo > Menu > Ações da lista (spec `docs/specs/acoes-da-lista-v1.md`). Primeiro uso: sem Copiar no Reporte Infantil. Produção: por publicar.
- Produção (2026-12-14): PR 844 publicado (fbb509fa, backup `appgenesis-prod-pre-acoes-lista-20261214-073840.sql.gz`, health e login 200, 0 Traceback). Reporte Infantil sem Copiar nas abas "Reporte sala" e "Reporte Ocorrência" (antes: `list_actions_off` não existia). Ecrã de produção não validado. Nota: a gravação procura o menu só por `menu_key`, como as abas de consulta.

### 2026-12-14 — Mensagens antigas depois de Guardar

- O endereço de regresso mantinha o erro ou sucesso do pedido anterior e a página mostrava os dois. Passa a levar só a mensagem deste pedido (todos os processos). Produção: por publicar.
- Produção (2026-12-14): PR 845 publicado (7e5905af, backup `appgenesis-prod-pre-mensagens-20261214-095615.sql.gz`, health e login 200, 0 Traceback). Ecrã de produção não validado.

### 2026-12-14 — Entrar no sistema abre sempre em Home

- Regra global: login, login social e ativação de convite abrem em Home. Só a ativação de convite abria Meus dados; passa a Home, com a mesma mensagem de sucesso. Produção: por publicar.
- Produção (2026-12-14): PR 846 publicado (48d78ad9, backup `appgenesis-prod-pre-home-20261214-101534.sql.gz`, health e login 200, 0 Traceback). Ecrã de produção não validado.

### 2026-12-14 — Ausências só do próprio

- Servidor: com a Condição "Registo do utilizador", editar, mudar o estado ou eliminar o registo de outra pessoa é recusado (antes só a lista filtrava). Vale para todos os processos.
- Staging: Condição "Registo do utilizador" nos perfis de Ausências (`ausensias` 1000 e 1001, `ausencias` 1001). Produção: por aplicar e publicar.
- Produção (2026-12-14): PR 847 publicado (a67ee42d, backup `appgenesis-prod-pre-ausencias-proprio-20261214-105509.sql.gz`, health e login 200, 0 Traceback). Condição aplicada a `ausensias` (1000) e `ausencias` (1001), antes vazia; âmbito depois: 1001 com 95 utilizadores só no próprio; 1000 com 2 em todos e 2 no próprio. Ecrã de produção não validado.
- Corrigido (publicado em produção em 2026-12-14, PR 848): o contexto pós-gravação (sessionStorage, 120 s) também era guardado no logoff e entrar de novo voltava à página anterior; o ecrã de login passa a limpar o `sessionStorage`.

### 2026-12-14 — Registos vencidos passam a inativos

- Opção por processo (Campos Subsequentes › Registos vencidos): data anterior a hoje (Lisboa) conta como inativo, calculado na leitura, sem gravar. Sem data fica ativo; mudar a data para o futuro devolve aos ativos; não se reativa à mão. Spec `docs/specs/registos-vencidos-v1.md`. Ligada nas Ausências com "Data fim", que passa a obrigatória, em staging e em produção (PR 849, 2026-12-14). Produção: backup `appgenesis-prod-pre-vencidos-20261214-113028.sql.gz`, `healthy`, health/login 200, 0 Traceback; ausências: 1 registo, 1 vencido (passa a inativos), 0 sem data fim.

### 2026-12-14 — Fonte de lista "Departamentos do utilizador"

- Nova fonte configurável para campos Lista: só os departamentos de Meus dados do utilizador (acesso a todos os menus vê todos). Spec `docs/specs/departamentos-do-utilizador-v1.md`. Ligada no Organizador da Agenda em staging e em produção (PR 851, 2026-12-14). Produção: backup `appgenesis-prod-pre-organizador-20261214-121722.sql.gz`, `healthy`, health/login 200, 0 Traceback.

## 2026-12-14 — Configuração da Agenda (staging e produção)

Só configuração, sem código.

- Condição dos perfis `agenda_user` e `agenda_liderenca`: "Registo do utilizador" → "Todos os registos" (2 perfis alterados em cada ambiente). A Agenda é comum a todos; só quem tem `agenda_liderenca` cria e edita. Backups `appgenesis-stg-pre-agenda-todos-20261214-122345.sql.gz` e `appgenesis-prod-pre-agenda-todos-20261214-122353.sql.gz`.
- Registos duplicados: antes sem regra; depois Data do agendamento + Hora de início + Localização. Ativos: staging 1, produção 3; grupos repetidos: 0. Backups `appgenesis-stg-pre-agenda-unica-20261214-122806.sql.gz` e `appgenesis-prod-pre-agenda-unica-20261214-123329.sql.gz`.
- Validado no staging como Líder: vê o agendamento existente e uma cópia igual é recusada. Ecrã de produção não validado.

## 2026-12-14 — Campos "Criado por" e "Criado em"

- Novos tipos de campo, calculados do registo, só para quem os tem no Objeto do perfil. Spec `docs/specs/campos-criado-por-em-v1.md`.
- Staging (2026-12-14): campos criados na Agenda (15 → 17), perfil `agenda_auditoria` nas entidades 1000 e 1001, atribuído à função Administração (o Owner tem todos os perfis). Backup `appgenesis-stg-pre-criado-por-20261214-131022.sql.gz`. Validado: Admin vê (só leitura), Copiar não leva, Líder não recebe os valores. Ecrã do Owner não validado.
- Produção (2026-12-14, PR 854): backup `appgenesis-prod-pre-criado-por-20261214-140454.sql.gz`, `healthy`, health/login 200, 0 Traceback; campos 15 → 17, perfil `agenda_auditoria` em 1000 e 1001, atribuído à função Administração (sem utilizadores hoje). Veem os campos os 2 Owner na entidade 1000. Função Administradores do sistema (1001): por decidir. Ecrã de produção não validado.

## 2026-12-14 — Registos de outros só para consulta (Agenda)

- Objeto `:c` em todos os campos passa a fechar o registo de outra pessoa: sem Editar/Eliminar/Guardar e o servidor recusa. Spec: `docs/specs/registos-de-outros-so-leitura-v1.md`.
- Staging: backup `appgenesis-stg-pre-agenda-outros-20261214-142719.sql.gz`; perfil `agenda_user` (1000, herdado pela 1001) com 15 campos `:v`; `agenda_liderenca` (1001) com 15 campos `:c`. Validado como Líder no browser; suíte CI 1210 testes.
- Produção (2026-12-14, PR 856): backup `appgenesis-prod-pre-agenda-outros-20261214-144543.sql.gz`, `healthy`, health/login 200, 0 Traceback; `agenda_user` (1000) com 15 campos `:v`; `agenda_liderenca` (1001) com 15 campos `:c`; user 4 recebeu a função Administração (1001). Reporte Infantil: colaboradores deixam de ver Editar/Inativar em reportes de outros. Ecrã de produção não validado.

## 2026-12-14 — Agenda: Colaborador só consulta

- `agenda_user` sem os campos "Inserir data na escala", "Atribuir aos recados" e "Precisa de apoio dos departamentos?" (15 → 12 no Objeto).
- "Guardar" deixa de aparecer em formulários só de consulta. O CSS anulava o atributo `hidden`, por isso em produção (PR 856) o botão ainda aparece nos registos de outros (o servidor recusa a gravação).
- Staging: backup `appgenesis-stg-pre-colaborador-20261214-151519.sql.gz`; utilizador de teste colaborador sem a função Agenda Liderança; validado no browser como Colaborador e Líder; suíte CI 1212 testes.
- Produção (2026-12-14, PR 857): backup `appgenesis-prod-pre-colaborador-20261214-152243.sql.gz`, `healthy`, health/login 200, 0 Traceback; `agenda_user` 15 → 12 campos. Na entidade 1001: 97 utilizadores só consultam e não veem os três campos; users 4 e 163 veem. Ecrã de produção não validado.

## 2026-12-14 — Agenda: agendamentos passados vão para inativos

- Regra "Registos vencidos" ligada na Agenda com "Data do agendamento" (configuração, sem código). Eventos de vários dias passam a inativos no dia seguinte ao início.
- Staging: backup `appgenesis-stg-pre-agenda-vencidos-20261214-152851.sql.gz`; validado no ecrã.
- Produção: backup `appgenesis-prod-pre-agenda-vencidos-20261214-153721.sql.gz`, health 200, 0 Traceback; 3 agendamentos, 3 passaram a inativos. Ecrã de produção não validado.

## 2026-12-14 — Agenda: campo Estado ativo

- `process_list_config.state_enabled` e `process_record_state_enabled` ligados na Agenda (configuração, sem código). Lista e formulário mostram Estado.
- Não há opção em Definições para ligar o Estado; foi por script.
- Staging: backup `appgenesis-stg-pre-agenda-estado-20261214-154646.sql.gz`; validado como Admin.
- Produção: backup `appgenesis-prod-pre-agenda-estado-20261214-154809.sql.gz`, health 200, 0 Traceback. Ecrã de produção não validado.

## 2026-12-14 — Estado segue o Objeto também na lista

- A coluna Estado esconde-se quando o Objeto dos perfis não inclui o campo de estado (antes só o formulário). Vale para todos os processos.
- Agenda: `agenda.__estado:v` sai do Objeto de `agenda_user` (Colaborador deixa de ver o Estado; Líder mantém por `agenda_liderenca`).
- Agenda: `agenda_user` passa a ocultar "Registos inativos" (Ocultar abas), a pedido: o Colaborador só vê os ativos.
- Staging: backup `appgenesis-stg-pre-agenda-colab-inativos-20261214-160400.sql.gz`, healthy, 0 Traceback, validado no ecrã como Colaborador. Produção por fazer.
- Produção (PR 860): backup `appgenesis-prod-pre-agenda-colab-20261214-162611.sql.gz`, healthy, health/login 200, 0 Traceback; `agenda_user` aplicado. Na entidade 1001 só 2 utilizadores veem Estado e inativos; 97 não (inclui Owners só com consulta). Ecrã de produção não validado.

## 2026-12-14 — Sem Guardar num registo todo bloqueado

- Reporte Infantil: o Colaborador via "Guardar" num registo concluído, sem nada para alterar. O botão passa a depender de haver algum campo alterável (vale para todos os processos).
- Staging: validado no ecrã como Líder e Colaborador. Produção (PR 862): backup `appgenesis-prod-pre-guardar-20261214-172405.sql.gz`, healthy, health/login 200, 0 Traceback. Ecrã de produção não validado.

## 2026-12-14 — Contactos: o perfil não abre os dados pessoais

- O Líder via os dados pessoais editáveis em Contactos (o servidor ignorava-os). Os editáveis passam a ser campos do administrador ∩ Objeto do perfil.
- PR 864 em produção: backup `appgenesis-prod-pre-contactos-20261214-175641.sql.gz`, healthy, health/login 200, 0 Traceback. Ecrã de produção não validado.
- Contactos inativos: ocultos ao Líder por configuração (`membresia.__inativos` nos perfis `contactos_lider` e `colaborador`). Staging validado no ecrã (Líder não vê, Admin vê). Produção: aplicado, backup `appgenesis-prod-pre-inativos-contactos-20261214-180004.sql.gz`; validado por permissão, não no ecrã.

## 2026-12-14 — Departamentos: clicar na linha abria as Sessões

- O link de edição não levava `target`, e o servidor mostrava a aba Sessões. Acrescentado na configuração do subprocesso, mais o alias da aba no JS.
- Causa principal no servidor: para o menu `sessoes` o contexto devolvia só contas ou sessões. Corrigido; staging validado no ecrã (linha Crianças, Cancelar, aba Sessões). Produção por fazer.
- PR 866 em produção: backup `appgenesis-prod-pre-departamentos-20261214-195217.sql.gz`, healthy, health/login 200, 0 Traceback. Ecrã de produção não validado.

## 2026-12-14 — Contactos: Departamento + Cargo em Multiplicar

- Grilling: bloco único, manual, lista em pares. Servidor: `contactos_view.py` (`quantity__membresia__`). Testes: `tests/test_contactos_multiplicar_v1.py`.
- Configuração no staging por validar no ecrã; produção por fazer.

## 2026-12-14 — Contactos: Departamento + Cargo em Multiplicar (produção)

- Código: PR 868 (merge `3f2db41e`), deploy prod com backup `appgenesis-prod-pre-multiplicar-20261214-212926.sql.gz`; health 200, login 200, 0 Traceback.
- Config prod (entidade 1): `membresia` com regra `departamento_cargo` (Multiplicar), Ocupação = Multiplicar em `custom_departamento` e `custom_funcao`.
- Dados prod: 1 membro com `contactos__departamento`/`contactos__funcao` antes; migrado para `quantity__membresia__departamento_cargo` (1 item). Valores antigos mantidos.
- Pendente: coluna Departamento na lista (não aparece; ver depuração em `resolveDynamicProcessListColumnsV2`).


## 2026-12-15 — Meus dados mostra Departamento e Cargo de Contactos (só leitura)

- Causa: Contactos grava Departamento + Cargo em `quantity__membresia__departamento_cargo` (regra Multiplicar do menu `membresia`). Meus dados só juntava `contactos__*` e não lia esse bloco, por isso o colaborador via vazio.
- Correção (opção B, sem migração de dados): `meus_dados_membresia_values` em `contactos_view.py` junta os valores dos blocos (ex.: `Crianças, Louvor`) para `custom_departamento` / `custom_funcao` em Meus dados, só de leitura. Gravação continua em Contactos (líder).
- Testes: `tests/test_dados_departamentais_contactos_v1.py` (2 novos).
- Modelo: `entity_department_memberships` (entity_id, id; FKs compostas para `entity_members` e `departments`; `role_name`; `is_active`). Um ou mais departamentos por pessoa. Migração `dept_memberships_entity01` copia o bloco `quantity__membresia__departamento_cargo` para linhas; a chave JSON fica (rollback) mas deixa de ser lida/gravada.
- Regra: só o líder do departamento (vínculo ativo, cargo `Líder`) cria/remove vínculos desse departamento, em Contactos. Meus dados mostra uma linha por departamento, só leitura.
- Produção: migração a fazer com backup (`appgenesis-prod-pre-*`), contagem antes/depois.

## 2026-12-15 — Disponibilidade mensal e Ligação de escala por departamento (Multiplicar com 4 campos)

- Pedido: cada linha de departamento tem 4 campos (Departamento, Cargo, Disponibilidade mensal, Ligação de escala); Departamento + Cargo não se repetem; tudo por configuração.
- Configuração (Configuração dos campos, grupo Multiplicar): por campo, **Só leitura** e **Chave única**; **Fonte Contactos** em Meus dados lê as linhas de `entity_department_memberships`. Ordem dos campos = contrato (1.º departamento, 2.º cargo, 3.º disponibilidade, 4.º ligação). Spec: `docs/specs/multiplicar-unificado-v1.md`.
- Gravação: o colaborador grava Disponibilidade e Ligação em Meus dados (por linha); o líder grava Departamento e Cargo em Contactos (`replace_member_departments` por diferença, mantém os valores das linhas que não mudam). Linha repetida recusada no servidor (`find_duplicate_unique_row_v1`).
- Correções durante a validação: aba de Meus dados só com campos do grupo (cabeçalho da regra); grupo reaproveita a regra antiga `departamento_cargo` (`resolve_multiply_group_rule_key_v1`); a cópia legada `quantity__membresia__departamento_cargo` deixava de sobrepor a tabela; campos da regra de departamentos que não são Só leitura são editáveis em Contactos (filtrados pelo perfil).
- Testes: `tests/test_multiplicar_chave_unica_v1.py` (+ os da branch) e CI sem Selenium: 1267 passed; pyflakes `appgenesis/` limpo; `node --check` ok.
- Staging (utilizadores de teste): colaborador grava por linha; líder vê os 4 campos (2 só leitura), Guardar sem alterações mantém os valores (BD do membro 98 igual), linha repetida recusada com a mensagem; perfil `contactos_lider` passou a ver os 2 campos novos (Objeto, só visualizar).
- Produção (por fazer, com autorização): deploy; refazer pela UI a configuração de Meus dados e Contactos (criar os 2 campos em Contactos, grupo, Só leitura, Chave única) e o Objeto do perfil do líder. Sem SQL.
- Risco: mudar o Cargo de uma linha em Contactos desativa a linha e cria outra; Disponibilidade e Ligação dessa linha perdem-se (o colaborador volta a preencher).

## 2026-12-15 — Incidente: gravar a configuração de um menu copiava-a para outra entidade

- **O que aconteceu (produção):** ao gravar a Configuração dos campos de Meus dados (Owner na 1000), a linha `sidebar_menu_settings` id=4 (entidade 2 / Nº 1000, menu Default servido a todas) ficou com a configuração da linha id=103 (entidade 1 / Nº 1001, sombreada). Perderam-se 6 campos servidos à 1001: `custom_dados_departamentais`, `custom_departamento`, `custom_funcao`, `custom_disponibilidade_mensal`, `custom_ligacao_de_escala`, `custom_grupo_dados_de_morada`. O mesmo Guardar terminou com 422 "Campo não encontrado.".
- **Causa:** leituras de `menu_config` por `menu_key` com `LIMIT 1` (sem entidade nem ordem) e gravações `UPDATE ... WHERE menu_key` (todas as entidades). Com a mesma `menu_key` em duas entidades, a leitura apanhava uma e a gravação escrevia em todas. No staging não aparecia (uma linha por menu).
- **Dados apagados com autorização:** valor antigo solto `custom_disponibilidade_mensal` do utilizador ID 1 da 1001 (sem departamento). Diff de `entity_members` contra o backup: só essa chave.
- **Reposição (SQL, autorizada pelo utilizador):** cópia da tabela antes (`~/backups/appgenesis-prod-pre-restauro-meu-perfil-20261215-121025.sql.gz`), `menu_config` das linhas 4 e 103 reposto do backup `appgenesis-prod-pre-c6aac699-20261215-111119.sql.gz` via tabela temporária (byte a byte, md5 igual ao backup, sem mojibake). Antes: linha 4 com 25 campos; depois: 31. Linha 100 (Contactos) não tocada.
- **Correção (este PR):** `menu_row_entity_id_v1` (normalizers) escolhe a linha servida à entidade ativa (menu Default do owner > linha da entidade > owner > primeira); todas as leituras e gravações de `sidebar_menu_settings` por `menu_key` passam a filtrar `entity_id = :menu_entity_id`. A entidade ativa vem da sessão via middleware (`set_menu_request_entity_id_v1`).
- **Testes:** `tests/test_menu_config_por_entidade_v1.py` (falha no código antigo, passa com a correção); `test_layout_campo_configuracao_v1` passa a ter `entity_id` na tabela falsa.
- **Pendente:** depois do deploy, voltar a configurar pela UI o grupo Multiplicar de Meus dados (Departamento, Cargo, Disponibilidade, Ligação; Fonte Contactos; Chave única) e confirmar que a linha 103 não muda.
- **Risco:** `create_sidebar_menu_setting` ainda procura menu existente por chave ou nome sem entidade (reativação); fica para etapa seguinte.

- **Staging (PR #877):** Owner de teste gravou um campo de Meus dados; só a linha servida (id 4, owner) mudou, a linha 103 ficou igual (md5 antes/depois).
- **Produção (merge `69aea6e0`):** backup `~/backups/appgenesis-prod-pre-69aea6e0-20261215-123728.sql.gz` (36 CREATE TABLE); antes do deploy as linhas 4 e 103 tinham o md5 do restauro; contentor healthy, `/health`, `/login` e público 200, 0 Tracebacks.
- **Configuração de Meus dados refeita pela UI (Owner na 1000):** Ocupação Multiplicar em Cargo, Disponibilidade mensal e Ligação de escala; Departamento com grupo dos 4 campos, Fonte Contactos, Só leitura em Departamento e Cargo, Chave única em Departamento e Cargo. Regra `mult_custom_departamento` (`read_only_source` = `contactos_departamentos`, cabeçalho `custom_dados_departamentais`), igual ao staging. Linha 4 continua com 31 campos; linhas 100 e 103 sem alteração. Uma tentativa intermédia (grupo antes de Multiplicar nos outros campos) deu 422 de validação, sem efeito noutras linhas.
- **Perfis `contactos_lider` e `colaborador` (1001):** Visualizar (`:v`) em `membresia.custom_disponibilidade_mensal` e `membresia.custom_ligacao_de_escala`.

### 2026-12-15 — Bloco Multiplicar segue o recolher do grupo (Contactos, Dados departamentais)
- **Causa:** o dono do Multiplicar (Departamento) podia estar fora do grupo; o bloco era anexado sem `fieldGroup` e ficava aberto com o chevron fechado. Corrigido em `appendQuantityBlockInGroupV1`: o grupo vem do primeiro campo repetido que pertence a um grupo.
- **Testes:** `tests/test_multiplicar_grupo_v1.py` (+1, regressão); suíte CI sem Selenium: 1272 passed; pyflakes e `git diff --check` limpos; `node --check` ok.
- **Staging (`ee615bfa`):** líder em Contactos vê Dados departamentais fechado; linhas Multiplicar ocultas até abrir o chevron.
- **Produção (`d869c930`):** backup `~/backups/appgenesis-prod-pre-d869c930-20261215-151246.sql.gz` (36 CREATE TABLE); `/health`, `/login` e site 200; contentor healthy; 0 Tracebacks.
- **PR:** #879 (fix), merge em master `d869c930`.

## 2026-12-21 — Adam: desempenho (E1) e alteração de configuração de produção

- **Alteração de configuração em produção (autorizada):** `pg_stat_statements` ativado na base `app_igreja` (`ALTER SYSTEM SET shared_preload_libraries='pg_stat_statements'`, reinício só do contentor `db`, `CREATE EXTENSION`). Mudança permanente de configuração. Backup antes: `~/backups/appgenesis-prod-pre-pgstat-20261221-081720.sql.gz` (`gzip -t` OK). `/health` 200 depois.
- **Medição:** consultas SQL por `/api/adam/status` (um pedido limpo, `pg_stat_statements`): 1514 → 558 → 123 → 79 → 55 → 49 → 43 → 38 → 32. Meta do plano (`docs/adam/PLANO-AGENTE-LOCAL.md`, E1): ≤ 30. Ainda não atingida.
- **Iterações (PRs, todas com CI sem Selenium verde, 1410 passed):**
  - #958: memória por pedido (`services/request_cache.py`), ativa só nas rotas do Adam.
  - #959: leituras de permissão (menus, funções, vínculos, admin).
  - #960: `User.system_type` por pedido (`services/user_system_type.py`).
  - #961: dono, entidade modelo, departamentos.
  - #962: `profile_scope` e vínculos de membro.
  - #963: `get_user_entity_permissions` e `owner_settings_allowed`.
  - #964: configuração de menus (`get_sidebar_menu_settings`, defaults).
  - #965: idioma do pedido.
  - #966: sessão extra do idioma removida, linhas de menu numa consulta.
  - #967: vínculo ativo do contexto reutiliza a consulta memorizada.
- **Deploy:** cada PR com backup da base antes (`~/backups/appgenesis-prod-pre-<commit>-*.sql.gz`), `web` healthy, `/health` 200, `/login` 200, 0 Tracebacks.
- **Pendente:** 2 consultas para ≤ 30 (leituras de `entity_menu_data` e de `sidebar_menu_settings` por menu; fonte de uma leitura de `entities` ainda não identificada).
- **Risco:** a memória por pedido só existe dentro de `request_cache()` (rotas do Adam). Escritas e a releitura após bloqueio correm com `bypass_request_cache()`.

### 2026-12-21 — E1 do Adam: iterações 11 a 19, reversões e meta atingida

- **Iteração 11 (PR #971, merge `cf5dd312`→`65f2ff6a`):** `entity_menu_data` lido em lote para entidade ativa e owner (`get_entity_menu_data_pair`). 32 → 31.
- **Iterações 12–14 (PRs #972, #973, #974):** memo sobre `profile_scope`. Sem ganho: a leitura ocorre uma vez por pedido. **Revertidas** no PR #975 (merge `fb1a307b`).
- **Iteração 16 (PR #976, merge `833454d0`):** `session.get` em `_resolve_actor_page_context`. Sem efeito na contagem; mantido, depois revertido com a 17.
- **Iteração 17 (PR #977, merge `6eae14be`):** `session.get(Entity)` em `resolve_visible_menu_keys_v1`. Carregou a entidade completa (`entities` 3 → 4) sem reduzir o total. **Revertida** no PR #978 (merge `f638e893`).
- **Iteração 19 (PR #979, merge `26d37785`):** `profile_scope` vem do JOIN de vínculos (`_get_user_linked_entity_rows`), sem consulta nova e sem carregar a entidade. Fallback por id só se a entidade não estiver ligada ao utilizador.
- **Medição em produção (um pedido limpo, `pg_stat_statements`):** `/api/adam/status` = **30 consultas** (base 1514). Meta do plano E1 (≤ 30) atingida.
- **Backups antes de cada deploy:** `~/backups/appgenesis-prod-pre-<etapa>-*.sql.gz` (`gzip -t` OK). Último: `appgenesis-prod-pre-19a-20261221-133732.sql.gz`.
- **Deploy e validação:** `web` healthy, `/health` 200, `/login` 200, 0 Tracebacks; `/api/adam/status` 200, Adam disponível, 41 capacidades (admin).
- **Lição:** `@memo` só reduz chamadas repetidas no mesmo pedido. Uma leitura única por pedido não se corrige com memo; corrige-se juntando-a a uma leitura que já existe. `session.get` só poupa consulta se a entidade já estiver no identity map do pedido (não estava).
- **Pendente:** E2–E12 não iniciadas. D11 (bloquear eliminação de departamento ligado a função) aguarda aprovação. Teste do líder em produção aguarda autorização para ajustar o perfil (Exibir no menu `adam`).

## 2026-12-21 — Adam: acesso ao líder por função (configuração de produção)

- Código: PR #981 (`feat/adam-acesso-por-funcao`), acesso ao Adam pelo separador Adam do menu Administrativo (`domains/adam/context.adam_tab_granted_v1`). Deploy `3844cf3b`; `/health` 200, `/login` 200, 0 Tracebacks.
- Backup antes do deploy: `~/backups/appgenesis-prod-pre-adam-acesso-20261221-140327.sql.gz`.
- Configuração (entidade 1001, pela UI, autorizada):
  - Perfil de autorização `adam_lider` (Adam (Líder)): Origem Sistema, Menu Administrativo, Cabeçalho Adam, Autorização Exibir, Estado Ativo.
  - Função `adam_l_der` (Adam (Líder)): Departamento Crianças (7), Cargo Líder (`f1408acf…`), perfil `adam_lider`, Estado Ativo. Aplica-se por departamento + cargo (líderes de Crianças: users 98 e 193).
- Backup antes da configuração: `~/backups/appgenesis-prod-pre-leader-adam-20261221-140454.sql.gz`.
- Validação do líder (comunicacaoverbobraga@gmail.com, user 193): `/api/adam/status` com `available: true`, 7 capacidades, mas o menu Administrativo mostrava todos os separadores (Dados da empresa, Utilizador, Funções, Perfil, Transportes, Mais), incluindo dados da entidade. Vazamento.
- Correção imediata: função `adam_l_der` desativada (`status` `inativo`; backup `~/backups/appgenesis-prod-pre-desativa-adam-lider-20261221-161658.sql.gz`).
- Revert do acesso por função: PR #983 (merge `58932f84`, reverte `3844cf3b`/#981). Backup `~/backups/appgenesis-prod-pre-revert-adam-20261221-162544.sql.gz`. `web` healthy, `/health` 200, `/login` 200, 0 Tracebacks. Adam volta a ser só para administradores (admin validado: `available: true`, `can_administer: true`, 41 capacidades; líder: `available: false`).
- Causa pendente: abas administrativas não são filtradas por perfil. Correção em nova etapa (ver roadmap seguinte).

## 2026-12-21 — D11 e abas do Administrativo por perfil

- D11 (PR #985, merge `72e6259a`): eliminar departamento ligado a função é recusado, com o nome da função ("O departamento está associado à função X."). Vale no ecrã normal e no Adam. Deploy `72e6259a`; backup `~/backups/appgenesis-prod-pre-d11-20261221-164915.sql.gz`.
- Abas do Administrativo por perfil (PR #986, merge `2030ce21`): perfil com Cabeçalho concreto mostra só essa aba (`administrativo_allowed_tabs_v1`). Adam por função reaplicado (`adam_tab_granted_v1`). Deploy `2030ce21`; backup `~/backups/appgenesis-prod-pre-d11-20261221-165947.sql.gz` (nome herdado, conteúdo = estado antes do deploy).
- Função `adam_l_der` reativada (status `ativo`) após o deploy; backup `~/backups/appgenesis-prod-pre-ativa-adam-lider-20261221-170009.sql.gz`.
- Admin validado: `available: true`, `can_administer: true`, 41 capacidades; abas: Dados da empresa, Utilizador, Funções administrativas, Perfil de autorização, Transportes, Adam.
- Pendente: validação do líder (abas só Adam; `/api/adam/status` com `available: true` e 7 capacidades).

## 2026-12-21 — Adam: fuga de colaboradores ao líder (correção e reativação)

- **Problema:** `GET /api/adam/collaborators` só aplicava o âmbito do líder com `scope=diagnostico`. Sem o parâmetro, o líder via todos os colaboradores da entidade 1001 (94 em produção, com nome e número). Fuga de dados pessoais. Pré-existente à reativação de `adam_l_der`; o filtro de abas (#986) não cobria esta rota.
- **Contenção:** função `adam_l_der` pôs-se `inativo` (backup `~/backups/appgenesis-prod-pre-desativa-adam-lider-20261221-182015.sql.gz`). Verificado: `available: false`, `/collaborators` 403.
- **Correção:** PR #990, merge `3f243ddc`. O âmbito (`diagnosis_member_ids`) passa a ser sempre aplicado; admin continua a ver todos. Teste de regressão `test_leader_sees_only_led_teams_even_without_scope_param`. CI `test` e `browser` verdes; suíte sem Selenium 1433 passed, 0 failed.
- **Deploy:** backup `~/backups/appgenesis-prod-pre-d11-20261221-184807.sql.gz` (`gzip -t` OK). `web` healthy, `/health` 200, `/login` 200, 0 tracebacks.
- **Reativação:** `adam_l_der` → `ativo`. Backup `~/backups/appgenesis-prod-pre-desativa-adam-lider-2-20261221-184830.sql.gz` (conteúdo: estado com função `inativo`; o nome do ficheiro herdou o sufixo do script).
- **Validação como líder (browser):** `available: true`, `can_administer: false`, 7 capacidades; `/collaborators` devolve 3 (Crianças). Perguntas ao Adam ainda não validadas.

## 2026-12-22 — Agenda e Mensagens da entidade 1001

- Ramo `fix/agenda-mensagens-1001`. Agenda recebeu o campo adicional de destino na aba do tipo de agendamento e a condição Mostrar campo para Reunião. Definições recebeu os campos associados a Mensagens. A navegação regista o formulário também ao entrar por outra página.
- Produção, com autorização para a 1001 e backup `appgenesis-prod-pre-agenda1001-20261222-075637.sql.gz` verificado. Configurações próprias dos dois menus de 0 para 2. Foram atribuídos 16 campos a Mensagens e o número de campos sem aba na Agenda passou de 1 para 0 na configuração local. Os menus da 1000 mantêm os valores anteriores. Sem mudança de esquema.
- Na 1001, departamentos ativos de 4 para 5 e registos da Agenda de 3 para 6. Foram criadas três reuniões de teste identificadas e uma configuração individual desativada. Pré-visualização pelo servidor confirmou os três itens. O envio semanal exige ativação e destino independentes. Temporizador desligado.
- Validação da configuração em ambiente isolado, com as duas entidades, sem dados de reuniões nem credenciais. PR #1002. Suíte no servidor com 1471 aprovados e 12 ignorados. O primeiro CI detetou uma importação de scripts indisponível na instalação editável. A regra de horário passou para o serviço da Agenda. A entrega depende do CI, da aprovação de merge e da validação no browser em produção. A confirmação de entrega individual depende de credenciais, modelo e destino.
- Reversão antes de edições posteriores: repor a versão anterior e restaurar apenas a configuração afetada da 1001 a partir do backup. Conservar agendamentos e alterações administrativas posteriores.

## 2026-12-22 — Adam: frase livre, nomes e consultas de equipa (E4 e A1)

- **Já em produção** (`f9db3959`): motivos de recusa na rota de editar (#992), catálogo com formas de tratamento (#994), interpretação com opções (#996), estado da conversa em memória durante 10 minutos (#998) e ligação ao chat (#999). Backup antes do deploy: `~/backups/appgenesis-prod-pre-adam-20261222-074211.sql.gz` (`gzip -t` OK). `web` healthy, `/health` 200, `/login` 200, 0 tracebacks.
- **Fuga de nomes corrigida (#1000):** no diagnóstico de acesso, um nome parcial devolvia ao líder sugestões de pessoas fora dos seus departamentos. O alcance passa a estar na consulta. Corrige também `authorization.list`, que falhava sempre.
- **A1:** nomes lidos na frase, dentro do alcance; consultas `team.list`, `department.leader` e `collaborator.count`; `department.memberships` disponível ao líder só para os departamentos que lidera; "não consigo…" passa a responder sobre o próprio utilizador.
- **Medição:** 28 frases através da conversa, com dados fictícios: 16 entendidas (antes, 5 pelo interpretador). O conjunto serviu para desenhar a A1, por isso não é uma avaliação cega.
- **Fora desta entrega:** "quem tem acesso a um menu", que exige avaliar cada pessoa sem repetir consultas.
- **Riscos:** o estado da conversa perde-se ao reiniciar o servidor. Sem migration nem alteração de configuração.

## 2026-12-22 — Adam: deploy da A1, validação do líder e consultas por pergunta

- **Deploy:** `903a2518` (#1000 e #1001). Backup `~/backups/appgenesis-prod-pre-adam-20261222-083024.sql.gz` (`gzip -t` OK). `web` healthy, `/health` 200, `/login` 200, 0 tracebacks.
- **Ocorrência:** o deploy anterior, `5ded2981` (backup `~/backups/appgenesis-prod-pre-adam-20261222-082338.sql.gz`), levou o #1002 (Agenda e Mensagens), que entrou em `master` durante a operação e não estava previsto. O deploy passou a exigir que `master` seja igual ao código testado.
- **Validação como líder (entidade 1001):** 11 capacidades, 3 colaboradores e só o departamento Crianças. Nomes parciais não sugerem ninguém de fora. IDs fora do alcance e pessoa inexistente recebem a mesma resposta.
- **Validação como administrador:** 44 capacidades; nome ambíguo, continuação da conversa e autorizações de um utilizador respondem.
- **Lentidão encontrada:** cada pergunta do líder fazia 1743 consultas SQL e demorava cerca de 3,6 s (administrador: cerca de 0,8 s). As permissões eram relidas depois do bloqueio com a memória do pedido desligada. Passam a ser relidas com a memória vazia, mas ligada.

## 2026-12-22 — Adam A2: sugestões por IA de semelhança

- Ramo `feat/adam-a2-sugestoes-ia`. Frases que as regras não entendem recebem até três sugestões de um modelo local (`multilingual-e5-small`, int8), só entre as capacidades permitidas ao utilizador. A IA não decide nem executa. Detalhe em `docs/adam/README.md`.
- **Deploy do #1003:** `a0464da1`, backup `~/backups/appgenesis-prod-pre-adam-20261222-090219.sql.gz` verificado. Uma pergunta do líder passou de 1743 para 224 consultas e de cerca de 3,6 s para 0,8 a 1,7 s.
- **Medição no PC**, com 72 frases novas escritas pelo agente: resposta certa entre três sugestões em 55 de 72 como administrador e 20 de 22 como líder. Antes, 4 de 72.
- **Testes:** suíte do CI sem Selenium 1505 passed, 13 skipped, 0 failed; widget em Chrome, desktop e mobile, 2 passed.
- **Riscos:** o build descarrega 135 MB do Hugging Face para a imagem. Acerto, tempo e memória no processador ARM do servidor por medir antes de ativar.

## 2026-12-22 — Home do líder de departamento (PRs #1005, #1006, #1007 e etapa 4)

- **Etapas:** "A minha equipa", "A seguir" (ausências e Agenda, 14 dias), "Para resolver" (pendências dos liderados) e configuração dos blocos em Definições > Menu > Home > Geral. Spec: `docs/specs/home-lider-v1.md`.
- **Exposição nova:** o líder vê nome e período das ausências dos liderados.
- **Validação:** suíte CI local; aplicação real com Postgres descartável (Home com os blocos, gravar ordem e ocultar bloco). Sem migration.
- **Por fazer:** staging com um líder de teste, merge, produção, integração com o Adam. Por confirmar com dados reais: as datas de Ausências são os dois primeiros campos de data do processo.

## 2026-12-22 — Adam A3: ajuda sobre os processos de cada entidade

- Ramo `feat/adam-a3-ajuda-processos`. Nova consulta `process.guide`: botão, abas, campos e condições do processo, com o filtro oficial da página. Detalhe em `docs/adam/README.md`.
- Ao retirar um vínculo, o cargo só é pedido se houver mais do que um.
- **Validação:** suíte do CI sem Selenium em 4 partes e widget em Chrome (desktop e mobile). Aplicação real com Postgres descartável e dados fictícios: quatro perguntas como administrador, 0 tracebacks. Perfil restrito simulado sobre o código oficial de permissões.
- **Por fazer:** validar com um líder em produção e repetir `scripts/adam/avaliar_sugestoes.py` com o modelo (os 5 exemplos novos podem alterar as sugestões da A2).
- **Deploy da A2 (#1004):** `77fc4737`, backup `~/backups/appgenesis-prod-pre-adam-20261222-094101.sql.gz` (`gzip -t` OK). No servidor, ação certa entre três sugestões em 54 de 72 como administrador, mediana de 11 ms e cerca de 520 MB de memória.
- **A4, teste isolado no servidor:** em 72 frases, Qwen3 0.6B acertou 28 (1,5 s) e Qwen2.5 1.5B acertou 35 (5,7 s), contra 33 da IA de semelhança. Não ligados ao Adam. Ficheiros de teste apagados.
- Sem migration nem alteração de configuração.

## 2026-12-22 — Adam A3: deploy, medição no servidor e validação do líder

- **Deploy da A3 (#1009):** `5f678cfe`, ativo desde as 18:11 UTC. Backup `~/backups/appgenesis-prod-pre-5f678cfe-20261222-175957.sql.gz` (`gzip -t` OK, 40 tabelas no dump e 40 na BD). `web` healthy, `/health` 200, `/login` 200, 0 erros nos logs, também depois da validação. Imagem anterior guardada como `app-web:rollback-1477e581-20261222-181144`.
- **Build:** feito a partir do commit (`git archive`) com uma tag própria, medido antes de ativar. Só depois passou a `app-web:latest`.
- **Medição no servidor**, ação certa entre três sugestões, com as mesmas 72 frases: administrador 54 de 72 (igual à imagem anterior); líder 19 de 22 (antes 20 de 22). À primeira, sem mudança: 33 de 72 e 12 de 22. Mediana de 10 a 11 ms e cerca de 517 MB de memória.
- **Frase perdida pelo líder:** "Que separadores tem a área de Definições?". `process.guide` ocupou o terceiro lugar, que era de `session.list`.
- **Validação como líder em produção**, só consultas:
  - "Como faço para lançar um reporte?": explica o Reporte Infantil, com abas, campos e condições. Diz para preencher os campos, mas indica-os como Só leitura. O formulário confirma: o líder tem o botão «+» e os campos obrigatórios bloqueados.
  - "Como funciona a Agenda?": "Não pode criar registos em Agenda. Pode exibir."
  - "Como funciona o Reporte Financeiro?" (menu sem acesso): não revela nada desse menu, mas responde com o Reporte Infantil sem avisar da troca. Repetido numa conversa nova, com o mesmo resultado.
  - "Como funciona o menu Músicas?" (menu sem acesso): não revela nada; pede o Assunto.
- **Por corrigir:** numa consulta, um nome parcial com uma só correspondência é aceite sem aviso (`_partial` e `_resolve` em `appgenesis/domains/adam/names.py`); `process.guide` não deve mandar preencher campos quando todos são Só leitura.
- **Por decidir:** se o líder deve lançar reportes. Se sim, libertar os campos no perfil; se não, retirar a ação Criar.
- **Não feito:** a A3 não passou por staging antes da produção.
- Sem migration nem alteração de configuração ou de dados.

## 2026-12-22 — Adam: um nome parecido deixa de ser aceite sem aviso

- Ramo `fix/adam-nome-parecido`. Corrige a troca encontrada na validação da A3: "Como funciona o Reporte Financeiro?" explicava o Reporte Infantil. O mesmo acontecia com pessoas ("Ana Silva" respondia por outra Ana).
- **Regra:** numa consulta, uma parte do nome continua a chegar ("reporte"), exceto se ao lado houver uma palavra desconhecida. Nesse caso o Adam diz que não encontrou o nome e mostra a opção parecida para o utilizador escolher. Um menu sem acesso e um que não existe têm a mesma resposta.
- **Fora do âmbito:** um nome completo seguido de outra palavra ("Agenda Cultural") continua a ser aceite numa consulta. A ajuda que manda preencher campos Só leitura continua por corrigir.
- **Testes:** os 5 casos novos da troca falhavam antes da correção. Em 793 comparações com as frases de teste existentes, 6 passam a pedir confirmação da pessoa.
- **Por fazer:** validar em staging com um líder de teste, depois deploy em produção.
- Sem migration nem alteração de configuração.

## 2026-12-22 — Adam: deploy da correção do nome parecido

- **Deploy do #1012:** `0fa9fe09`, ativo desde as 19:47 UTC. Backup `~/backups/appgenesis-prod-pre-0fa9fe09-20261222-194342.sql.gz` (`gzip -t` OK, 40 tabelas no dump e 40 na BD). `web` healthy, `/health` 200, `/login` 200, 0 erros nos logs, também depois da validação. Imagem anterior guardada como `app-web:rollback-5f678cfe-20261222-194733`.
- **Sem staging:** não passou por staging antes da produção, por decisão do utilizador.
- **Medição no servidor**, ação certa entre três sugestões: administrador 54 de 72 e líder 19 de 22, igual à A3. Cerca de 518 MB de memória.
- **Validação como líder em produção**, só consultas:
  - "Como funciona o Reporte Financeiro?" (menu sem acesso) e "Como funciona o Reporte Inexistente?": a mesma resposta, "Não encontrei exatamente esse nome", com o Reporte Infantil como opção.
  - Escolher essa opção explica o Reporte Infantil.
  - "Como faço para lançar um reporte?" e "Como funciona a Agenda?": respondem logo, como antes.
- **Por decidir:** se o líder deve lançar reportes. A ajuda continua a mandar preencher campos Só leitura.
- Sem migration nem alteração de configuração ou de dados.

## 2026-12-22 — Adam A4: compreensão da pergunta, só no servidor

- **Pedido:** o Adam deixar de ficar preso às ações e perceber melhor a pergunta, sem IA externa.
- **Novo `understanding.py`:** conversa, recusas ("não quero eliminar"), perguntas sobre efeitos, desistências e dúvidas a meio de um pedido. As recusas e as perguntas sobre efeitos não preparam alterações; as desistências e as dúvidas não preenchem campos.
- **Assunto anterior:** "E a Agenda?" e "Que permissões tem?" continuam a última consulta. Só na memória, por pessoa e entidade, dez minutos. Nunca em escritas, e o acesso é verificado de novo.
- **IA de semelhança:** diz "Isso ainda não sei fazer" para pedidos fora do alcance (`data/fora.json`) e responde logo a uma consulta muito parecida com um exemplo. Nunca escolhe uma escrita.
- **Prova com conversas**, numa entidade fictícia e com o modelo real, resposta certa à primeira: 78 conversas de diagnóstico, de 13 para 56; 60 de controlo, escritas antes da correção, de 10 para 47, e respostas erradas de 8 para 0. As frases são exigentes de propósito: não medem o uso real.
- **Medição das sugestões:** administrador 54 de 72 (igual), líder 20 de 22 (antes 19).
- **Testes:** `tests/adam/test_understanding_a4.py`.
- **Limites:** duas perguntas numa frase, dois menus numa frase e "Como posso fazer um bolo?", que ainda pede o menu.
- **Por fazer:** deploy em produção e validação. Sem migration nem alteração de configuração ou de permissões.

## 2026-12-22 — Departamentos: campo Multiplicar (cargos por departamento)

- Definições > Departamentos passa a respeitar Ocupação = Multiplicar (linhas `−` / `+`). Spec: `docs/specs/campo-multiplicar-v1.md`. Sem migration: usa `departments.dynamic_values`.
- Adam: sem capacidade nova; mudar descrição ou estado de um departamento mantém os cargos (teste).
- Testes: suíte do CI sem Selenium verde (1555 passaram, 12 ignorados). Validado no browser com BD local descartável: configurar o campo, criar, editar, remover e recusar cargo repetido.
- **Pendente:** staging, deploy, criar o campo Cargo em produção (Definições > Menu > Definições) e preencher os cargos de cada departamento.

## 2026-12-22 — Contactos: cargos do departamento por pessoa

- O líder atribui em Contactos os cargos (um ou vários) que cada pessoa exerce no departamento. A lista é a de Definições > Departamentos. Spec: `docs/specs/multiplicar-unificado-v1.md`.
- **Migration:** `dept_membership_positions01` (coluna `positions` em `entity_department_memberships`, só estrutura; `downgrade` testado).
- **Decisão:** é um campo à parte do Cargo (Líder/Colaborador), porque esse decide funções e acessos.
- **Adam:** sem capacidade nova; os vínculos que ele altera preservam os cargos.
- **Validado no browser com BD local descartável:** configurar o campo pelo ecrã, atribuir como líder, recusa noutro departamento, troca de departamento, telemóvel e Meus dados só leitura.
- **Pendente:** staging, deploy com backup e migration, preencher primeiro os cargos em Definições > Departamentos, e criar o campo em Contactos (e em Meus dados, se for para a pessoa o ver).

## 2026-12-22 — Deploy: Adam A4 e cargos por departamento

- **Deploy do `11c883ef`** (#1015 e #1014), ativo desde as 21:12 UTC. Backup `~/backups/appgenesis-prod-pre-11c883ef-20261222-211029.sql.gz` (gzip e 40 tabelas confirmados, sem restauro de teste). Reversão: `app-web:rollback-0fa9fe09-20261222-211201`.
- **Fora deste deploy:** #1016 (cargos por pessoa em Contactos), que tem migration e já está no `master`. O próximo deploy a partir do `master` leva-o.
- **Sem staging:** não passou por staging antes da produção, por decisão do utilizador.
- **Medição no servidor**, ação certa entre três sugestões: administrador 54 de 72 (igual) e líder 20 de 22 (antes 19). Mediana de 10 a 11 ms, cerca de 518 MB.
- **Verificação:** contentor `healthy`, `/health` e `/login` a 200, 0 erros nos logs.
- **Validação do Adam como líder em produção**, só consultas:
  - "Olá" e "obrigado": responde sem sugerir ações.
  - "O que posso fazer no Reporte Infantil?" e depois "E na Agenda?": segue o assunto.
  - "Não quero eliminar o departamento Crianças": não prepara nada.
  - "Que horas são?": diz que ainda não sabe fazer.
  - "Como faço para lançar um reporte?" e "Como funciona o Reporte Financeiro?" (sem acesso): como antes.
- **Por validar:** Definições > Departamentos, com uma conta de administrador (#1014).
- Sem migration nem alteração de configuração.

## 2026-12-23 — Adam A5: duas perguntas, erros de escrita e fora do âmbito

- **Duas perguntas na mesma frase:** responde às duas, incluindo a mesma pergunta sobre dois nomes. Só consultas claras e completas; uma alteração nunca entra numa resposta dupla.
- **Erros de escrita:** corrige as palavras da pergunta ("lidr", "funsiona") e diz o que percebeu. Uma alteração mal escrita nunca é adivinhada.
- **Fora do âmbito:** "Como posso fazer um bolo?" e "Quantas pessoas foram ao culto?" respondem que ainda não sabe fazer.
- **Conversa:** "obrigado" depois de uma consulta já não diz que o pedido ficou por terminar. O aviso mantém-se nas alterações.
- **Medição**, com o modelo real e numa entidade fictícia: 35 conversas de controlo escritas antes da correção, de 19 para 33 certas e de 4 para 0 erradas. Duas correções foram feitas depois de ver o primeiro resultado do controlo (31 certas). Nas provas da A4: 65 de 78 e 52 de 60, sem respostas erradas.
- Permissões inalteradas: continuam a vir das funções. Sem migration nem alteração de configuração.
- **Deploy e validação:** ver o registo de deploy da A5, mais abaixo.

## 2026-12-23 — Deploy: cargos do departamento por pessoa em Contactos

- **Deploy do `b4a4b66d`** (#1016), ativo desde as 06:26 UTC, com cerca de 7 segundos até o site voltar a responder. Backup `~/backups/appgenesis-prod-pre-b4a4b66d-20261223-062623.sql.gz` (gzip e 40 tabelas confirmados, sem restauro de teste). Reversão: `app-web:rollback-11c883ef-20261223-062643`; a coluna nova pode ficar.
- **Migration em produção:** `dept_membership_positions01` aplicada no arranque. Coluna `positions` (`jsonb`, aceita vazio) criada e os 4 vínculos existentes iguais antes e depois.
- **Staging antes da produção**, no mesmo commit:
  - Migration aplicada, contentor `healthy`, `/health` e `/login` a 200.
  - Testes aos serviços na BD de staging, numa transação desfeita no fim. Sem o campo configurado, Contactos lê e grava como antes. Com o campo, o líder atribui vários cargos; são recusados quem não lidera e um cargo inexistente.
  - Staging ficou no `b4a4b66d`; antes tinha o ramo `codex/agenda-whatsapp-retomada`.
- **Verificação em produção:** contentor `healthy`, `/health`, `/login` e página inicial a 200, 0 erros nos logs, lista de Contactos lida pelo serviço sem erro.
- **Imagem:** construída a partir do commit, e não da pasta do servidor, para não incluir ficheiros locais.
- **`alembic check` em staging:** aponta diferenças em `process_records`, `entity_menu_fields.label` e `support_entity_link_events.link_id`, tabelas que o #1016 não altera. Por analisar.
- **Por validar:** os ecrãs de Contactos e Meus dados com sessão iniciada, em staging e em produção.
- **Pendente:** a funcionalidade ainda não aparece. Falta registar os cargos em Definições > Departamentos e criar em Contactos o campo com a fonte "Cargos do departamento".
- Sem alteração de configuração em produção.

## 2026-12-23 — Menus: a entidade legado configura os campos que são seus

- **Problema:** em Definições > Menu > Definições, a 1001 via "Apenas Owner pode configurar os campos do processo", apesar de ter configuração própria (`local_process_fields`). A lista de menus indicava a Owner como dona, ou não indicava dona nos menus de base.
- **Regra confirmada:** a entidade legado cria e configura o que é seu, só para si. O que é Default, criado pela Owner, só a Owner altera.
- **Correção:** cada menu indica `fields_entity_id`, a entidade dona dos campos, e o editor usa esse valor (`can_configure_menu_fields_v1`). As mensagens de menus e sessões passam a dizer o motivo real.
- **Testes:** `tests/test_legado_configura_menus_proprios_v1.py`.
- Sem migration nem alteração de dados. Por fazer: staging e deploy.

## 2026-12-23 — Deploy: Adam A5

- **Deploy do `941c0ea1`** (#1019), ativo desde as 06:48 UTC. Backup `~/backups/appgenesis-prod-pre-941c0ea1-20261223-064440.sql.gz` (gzip e 40 tabelas confirmados, sem restauro de teste). Reversão: `app-web:rollback-b4a4b66d-20261223-064850`.
- **Sem staging:** a A5 não passou por staging antes da produção, por decisão do utilizador.
- **Medição no servidor**, ação certa entre três sugestões: administrador 54 de 72 e líder 20 de 22, igual à versão anterior. Mediana de 10 a 11 ms e cerca de 518 MB.
- **Verificação:** contentor `healthy`, `/health`, `/login` e página inicial a 200, 0 erros nos logs, também depois das perguntas.
- **Validação do Adam como líder em produção**, só consultas:
  - "Quem é o líder das Crianças e quantas pessoas tem?" e "Como funciona a Agenda e o Reporte Infantil?": responde às duas partes.
  - "quem é o lidr das crianças": diz o que percebeu e responde.
  - "Como posso fazer um bolo?": diz que ainda não sabe fazer.
  - "obrigado" depois de uma consulta: só "De nada!".
  - "Como faço para lançar um reporte?" e "Como funciona o Reporte Financeiro?" (sem acesso): como antes.
- Sem migration nem alteração de configuração.

## 2026-12-23 — Reporte Infantil: aba "Reporte ocorrência" repetida

Só configuração em produção, sem código nem deploy.

- **Causa:** a 19/12 foi criado em produção (transporte `PRDK000004`) um cabeçalho "Reporte ocorrência" com cópias dos campos de Reporte sala. A aba de consulta com o mesmo nome já existia desde 14/12. O Status e a Resolução do incidente passaram para o cabeçalho novo e deixaram de aparecer em Reporte sala e na consulta.
- **Correção (07:16 UTC, entidade 1001):** retirados o cabeçalho `custom_reporte_ocorrencia` e os 8 campos copiados, sem registos. `custom_status` e `custom_resolucao_do_incidente` voltaram a `custom_reporte_sala`. Campos do menu: 20 antes, 11 depois. Registos, funções e outros menus iguais antes e depois.
- **Backup:** `~/backups/appgenesis-prod-pre-reporte-abas-20261223-071043.sql.gz` (gzip e 40 tabelas confirmados), restaurado numa base temporária onde a correção foi ensaiada. Para reverter, repor só a configuração deste menu.
- **Validação como líder em produção**, só consultas: duas abas, coluna "Status incidente" na consulta e os dois campos no registo; 0 erros nos logs.
- **Transportes:** gravado por script, por isso não está em nenhum transporte. Importar o `PRDK000004` noutro ambiente leva a aba repetida.
- **Pendente:**
  - Staging ainda tem o cabeçalho a mais; corrigir antes de transportar de lá o Reporte Infantil.
  - Na função "Reporte Infantil (Líder)", o Status e a Resolução estão como só leitura, por isso o líder ainda não resolve incidentes.

## 2026-12-23 — Adam: permissão própria no perfil, sem depender do Administrativo

- **Problema:** para um líder usar o Adam, a sua função tinha de dar o menu Administrativo com o cabeçalho Adam. No ecrã, o líder via as outras abas do Administrativo, e a lista de perfis e as requests de transporte abriam.
- **Regra confirmada:** o líder só atribui em Contactos. Não tem acesso a Administrativo nem a Definições, e as permissões vêm sempre das funções.
- **Permissão Adam:** no perfil de autorização, o Menu de origem passa a ter a opção Adam. Mostra o Adam sem criar um menu nem abrir o Administrativo. Configurar o Adam continua a exigir a edição do Administrativo.
- **Abas:** o browser recebe só as abas do Administrativo que o perfil permite, como o servidor já fazia.
- **Transportes:** gerir requests exige editar Definições. Ver o Administrativo deixa de chegar.
- **Compatibilidade:** o perfil antigo (Administrativo, cabeçalho Adam) continua a dar o Adam, para não haver interrupção até ser alterado.
- **Testes:** `tests/adam/test_permissao_propria_v1.py`.
- Sem migration. **Por fazer:** staging, deploy, mudar o perfil "Adam (Líder)" para a opção nova e validar com um líder.

## 2026-12-23 — Equipa: o líder trata só dos seus liderados

- **Menu novo `equipa`:** mostra uma vez cada pessoa dos departamentos que o utilizador lidera e deixa atribuir a Função no departamento. Spec: `docs/specs/equipa-v1.md`.
- **Muda a regra anterior** ("o líder só atribui em Contactos"): em Colaborador fica quem pertence ao departamento e com que cargo; a função passa para a Equipa.
- **Servidor:** `equipa_view.py`, com a mesma tabela dos vínculos. Recusa quem não lidera a pessoa ou o departamento, também ao administrador. O bloco "A minha equipa" da Home usa a mesma consulta.
- **Permissões:** só pelas funções e perfis. Sem migration.
- **Testes:** `tests/test_equipa_v1.py`.
- **Produção (2026-12-23, 08:55 UTC):** ativo o `7a5cd2f1` (PR #1025), com backup antes. Sem staging; foi ensaiado numa cópia isolada da base. Adam sem alteração: administrador 54/72, líder 20/22.
- **Configuração em produção, com backup antes de cada passo:** menu `equipa` criado (`sidebar_menu_settings` de 22 para 23 linhas); perfil "Equipa Líder" criado e junto à função "Contactos (Líder)"; "Função no departamento" retirada do Colaborador (36 para 35 campos). Nenhuma pessoa alterada.
- **Validação como líder:** vê só os seus 2 liderados; deu e retirou uma função a uma pessoa (reposta como estava); 0 erros nos logs.
- **Correção depois da validação:** com o Departamento "só ver" no perfil, a lista de funções não aparecia. O departamento e o cargo passam a trancar-se por campo. Até ao deploy desta correção, o perfil "Equipa Líder" tem o Departamento sem "só ver"; a Equipa tranca-o na mesma.
- **Por fazer:** deploy da correção; dar o perfil aos líderes de outros departamentos.

## 2026-12-23 — Equipa: configuração da escala por pessoa (escala automática, etapa 1)

- **O líder** define na Equipa a hierarquia, se a pessoa pode ajudar mais e as opções menos usadas. **A pessoa** diz a disponibilidade em Meus dados. Specs: `docs/specs/equipa-v1.md` e `docs/specs/escala-automatica-v1.md`.
- **Migração `dept_membership_scale01`:** coluna opcional `entity_department_memberships.scale_settings`. Sem dados.
- **Correção:** mudar o Cargo no mesmo departamento deixa de apagar disponibilidade, ligação de escala e função (risco registado em 2026-12-15).
- **Sem efeito até configurar:** os campos só aparecem depois de correr `menu_equipa_v1 escala` e de dar acesso no perfil.
- **Testes:** `tests/test_equipa_v1.py`. **Adam:** só o texto de ajuda da Equipa.
- **Por fazer:** staging, deploy com backup, configuração e validação com um líder.

## 2026-12-23 — Escala automática, etapas 2 e 3: lugares, incompatibilidades e motor em simulação

- **Etapa 2 (PR #1037), em produção:** menus `lugares_da_escala` e `incompatibilidades_da_escala`, criados por `menu_lugares_escala_v1` com backup antes. Acesso só por perfis, com a Condição "Registos do departamento da função", juntos às quatro funções de líder da Escala. Validado como líder: gravar, recusar repetido, inativar e eliminar.
- **Etapa 3:** motor em `appgenesis/services/auto_scale/` com a lógica dos scripts originais, e `scripts/escala_automatica_v1.py` (`configurar` e `simular`). Spec: `docs/specs/escala-automatica-v1.md`; as diferenças para os scripts estão na secção 6.
- **Sem efeito para o utilizador:** nenhum ecrã chama o motor e a simulação nunca grava na Escala. Sem migration.
- **Testes:** `tests/test_auto_scale_engine_v1.py` e `tests/test_auto_scale_loader_v1.py`. Comparado com o motor original em grupos fictícios.
- **Adam:** sem alteração; não há ação nova para o utilizador.
- **Por fazer:** staging, deploy com backup, `configurar` em produção e simulação com dados reais. Depois, a etapa 4 (rascunho e revisão).

## 2026-12-23 — Escala automática, etapa 4: rascunho e revisão

- **Dois menus de lista, sem ecrã próprio:** Gerar escala (guardar calcula o rascunho; inativar descarta-o) e Rascunho da escala (trocar a pessoa ou fixar). Substituem as duas tabelas previstas na spec: sem migration.
- **Código:** `appgenesis/services/auto_scale/drafts.py`, chamado por `_save_entity_process_record`; noutros menus não faz nada. Motor e carregador passam a contar os lugares mantidos ao gerar de novo.
- **Nada chega à Escala de trabalho:** publicar é a etapa 5.
- **Sem efeito até configurar:** os menus criam-se com `menu_lugares_escala_v1 --rascunho`, depois de `escala_automatica_v1 configurar`; o acesso é por perfis.
- **Testes:** `tests/test_auto_scale_drafts_v1.py`. **Adam:** sem alteração; reavaliar quando os menus existirem em produção.
- **Por fazer:** staging, deploy com backup, menus e perfis em produção e validação com um líder. Depois, a etapa 5 (publicar e anular).

## 2026-12-23 — Escala automática, etapa 5: publicar e anular

- **No menu Gerar escala, sem ecrã nem tabela novos:** o campo Ao guardar calcula, publica ou anula; a Situação diz como ficou.
- **Código:** `appgenesis/services/auto_scale/publish.py`, chamado por `drafts.py` na mesma transação da gravação. Publicar exige Criar na Escala, anular exige Editar, com a Condição do departamento.
- **Tudo ou nada:** as regras voltam a ser validadas ao publicar; um conflito não grava nada.
- **Fila:** cada registo publicado guarda a sua origem, e a geração seguinte continua a partir dela, incluindo trocas à mão, Ceia e lacunas. Os registos anteriores não movem a fila.
- **Sem migration.** Sem efeito até configurar: `escala_automatica_v1 configurar` liga também o texto obrigatório do mês.
- **Testes:** `tests/test_auto_scale_drafts_v1.py`. **Adam:** sem alteração; reavaliar quando os menus existirem em produção.
- **Por fazer:** staging, deploy com backup das etapas 3 a 5, configuração, menus e perfis em produção e validação com um líder.

## 2026-12-23 — Escala automática: acumular funções marca-se em Departamentos

- **Porquê:** a aba `Excluse` diz que funções não se acumulam no mesmo dia. O menu Incompatibilidades obrigava a uma tabela à parte e só bloqueava outro departamento inteiro. Cada função passa a dizer com quem se acumula: nunca, só no mesmo departamento, ou com qualquer uma que também o permita.
- **Código:** `list_department_role_values` lê a opção; `ScaleInput.shares_own` e `shares_any` substituem `conflicts` e `exclusive`. Sem migração: a opção fica na linha da função, em `departments.dynamic_values`.
- **Comportamento:** função por marcar não se acumula. Antes, sem registos, tudo se acumulava.
- **Scripts:** `menu_lugares_escala_v1 --acumular` cria o campo; `escala_automatica_v1 configurar` liga-o e deixa de pedir `--menu-incompatibilidades`. Este comando passa também a ler menus partilhados por outra entidade (ex.: Ausências), que o faziam parar.
- **Por fazer em produção, com backup e autorização:** criar o campo, marcar as funções, correr `configurar` e retirar o menu Incompatibilidades com os seus perfis.

## 2026-12-23 — Rascunho da escala: pessoa repetida e lista do Colaborador

- **Porquê:** num teste em produção, o rascunho aceitou a mesma pessoa em duas salas, na mesma função e data. A lista do Colaborador mostrava o departamento inteiro.
- **Código:** `_check_person` deixa de olhar à sala; `publish.py` recusa a repetição mesmo com Fixar ou já avisada; `draft_role_field_keys` diz ao formulário que campo tem a função da linha.
- **Sem migration nem configuração nova.** Os outros menus não mudam.
- **Testes:** `tests/test_auto_scale_drafts_v1.py`, `tests/test_pessoas_do_departamento_v1.py`. **Adam:** sem alteração.
- **Por fazer:** staging, deploy e validação com um líder.

## 2026-12-24 — Minhas Escalas: ver as minhas e responder

- **Porquê:** cada pessoa precisa de ver as suas próximas escalas e dizer se pode servir; o líder precisa de ver a resposta.
- **Código:** `own_records_view.py` é uma vista por configuração (`own_records_view` no menu, `answer_field` na Escala). Lista em `page.py`, resposta em `process_data.py`, um só cartão em `applyOwnRecordsLayoutV1`.
- **Script:** `menu_lugares_escala_v1 --minhas-escalas` cria o menu e o campo Presença.
- **Sem migration.** Sem a configuração, nenhum menu muda.
- **Testes:** `tests/test_minhas_escalas_v1.py`. **Adam:** sem alteração. **Especificação:** `docs/specs/minhas-escalas-v1.md`.
- **Por fazer em produção, com backup e autorização:** deploy, criar o menu e o campo, criar o perfil e juntá-lo à função que todos têm.

## 2026-12-24 — Minhas Escalas passa a menu do Owner, em Geral

- **Porquê:** os menus de Geral têm de aparecer em todas as entidades do tenant. O script criava este na entidade da Escala, em Igreja.
- **Script:** `--minhas-escalas` cria o menu na entidade Owner, em Geral e com visibilidade Default, e para se o menu já existir. A Presença continua a entrar na Escala da entidade indicada.
- **Regra nova:** `AGENTS.md`, secção 15.
- **Produção:** menu, campo e acesso criados, e menu passado para o Owner, em 2026-12-24, com backup. Sem migration.
- **Testes:** `tests/test_minhas_escalas_v1.py`. **Adam:** sem alteração.

## 2026-12-24 — Home do líder: escalas por confirmar

- **Porquê:** o líder só via a Presença abrindo a Escala de trabalho, registo a registo.
- **Código:** bloco `presencas` em `leader_home.py`, com `list_unconfirmed_records` em `own_records_view.py`. Título, ordem e mostrar editam-se nos Blocos do líder, como os outros.
- **Configuração:** `own_records_view.confirmed` diz qual a opção que confirma. Sem ela, qualquer resposta conta como confirmada.
- **Sem migration.** **Testes:** `tests/test_home_lider_presencas_v1.py`. **Adam:** sem alteração.
- **Por fazer em produção, com backup e autorização:** deploy e gravar `confirmed` no menu Minhas Escalas.

## 2026-12-24 — Home do líder: "Ver mais" nas listas

- **Porquê:** com muitas pessoas, um card esticava todos os outros.
- **Código:** macro `see_more` em `home_leader_blocks_v1.html`, com o mesmo abrir e fechar dos cards de pendências, e CSS em `01_base_layout.css`. Sem JavaScript.
- **Sem migration.** **Testes:** `tests/test_home_lider_presencas_v1.py`. **Adam:** sem alteração.

## 2026-12-24 — Home: cards mais compactos

- **Porquê:** número e espaços grandes demais para a informação que mostram.
- **Código:** só CSS e a macro `see_more`. As listas passam de 5 para 3 linhas; o número e a sua legenda ficam na mesma linha. Vale para todos os cards do Home.
- **Sem migration.** **Adam:** sem alteração.

## 2026-12-24 — Home do colaborador: escalas por confirmar

- **Porquê:** a pessoa só sabia que tinha de responder se abrisse Minhas Escalas.
- **Código:** `pending_records.py` passa a contar como pendente o que falta responder numa vista `own_records_view`. Alimenta o card da Home e o sino, sem configuração nova. A macro `see_more` passou para `templates/macros/home_see_more.html`.
- **Sem migration.** **Testes:** `tests/test_home_minhas_escalas_v1.py`. **Adam:** sem alteração.

## 2026-12-24 — Home do líder: "Não posso" é uma pendência

- **Porquê:** quem responde que não pode obriga a trocar a pessoa, e isso tem de saltar à vista.
- **Código:** as respostas negativas passam do bloco `presencas` para `pendencias` ("Para resolver") e para o sino (`refused_pending_blocks_v1` em `leader_home.py`).
- **Sem migration nem configuração.** **Testes:** `tests/test_home_lider_presencas_v1.py`. **Adam:** sem alteração.

## 2026-12-24 — Home do líder: assunto em cada linha de "Para resolver"

- **Porquê:** com pendências de vários processos, não se percebia o que era cada linha.
- **Código:** cada linha é assunto, nome e data. O assunto vem da configuração: Título das Pendências do processo ou `own_records_view.title`.
- **Configuração:** Reporte Infantil com "Reporte ocorrência" e Minhas Escalas com "Confirmação de escala". Sem migration. **Adam:** sem alteração.

## 2026-12-24 — Home do líder: "Para resolver" agrupado por assunto

- **Código:** só o template `home_leader_blocks_v1.html`. O assunto aparece uma vez e as linhas ficam por baixo, com 3 e "Ver mais" por grupo.
- **Sem migration nem configuração.** **Testes:** `tests/test_home_lider_presencas_v1.py`. **Adam:** sem alteração.

## 2026-12-24 — Home: botão com seta em cada linha

- **Porquê:** o texto "Abrir" colado à linha ficava feio e faltava em algumas linhas.
- **Código:** macro `home_row_open.html` e classe `home-row-open-v1`, nos cards do líder e do colaborador. No líder, a ligação aparece no que o perfil já lhe mostra; as permissões não mudam.
- **Sem migration nem configuração.** **Adam:** sem alteração.

## 2026-12-24 — Minhas Escalas: Solicitar troca

- **Porquê:** quem já confirmou e afinal vai faltar não tinha como avisar nem quem o substituísse.
- **Código:** `scale_swaps.py` (pedir, cancelar, aceitar, quem pode) e `routes/profile/handlers/scale_swap.py`. As regras são as da escala automática (`date_block`). O pedido vive no registo da Escala.
- **Home:** card "Solicitação de troca" para os colegas e "Solicitações pendentes" para o líder, com passagem a "Para resolver" a 7 dias da data.
- **Configuração:** `own_records_view.swap` em Minhas Escalas. Sem migration. **Testes:** `tests/test_solicitar_troca_v1.py`.
- **Adam:** sem alteração. Pedir e aceitar são ações da própria pessoa no seu ecrã, com permissão de Editar no menu; não há configuração nova que o Adam deva gerir.

## 2026-12-24 — Home do líder: etiquetas por processo e prazo da troca

- **Porquê:** em "Para resolver", o nome do processo confundia-se com as linhas, e não se via que trocas já passaram do prazo.
- **Código:** `home_leader_blocks_v1.html` usa as etiquetas `dynamic-process-badge` das listas. Assunto em cinzento; troca em amarelo no prazo e em vermelho a partir de `leader_days` (`tone` em `leader_home.py`).
- **Sem migration nem configuração.** **Adam:** sem alteração.

## 2026-12-24 — Solicitar troca: aviso a quem pediu

- **Porquê:** quando alguém aceitava, a data só desaparecia da lista de quem pediu.
- **Código:** ao aceitar, `scale_swaps.py` guarda o aviso no registo (`scale_swap__accepted`). Card "Troca aceite" na Home e no sino, até **OK** (ação `seen`) ou a data passar.
- **Sem migration nem configuração.** **Testes:** `tests/test_solicitar_troca_v1.py`. **Adam:** sem alteração.

## 2026-12-24 — Ausências em dias de escala

- **Porquê:** uma pessoa escalada podia marcar ausência sem o líder saber.
- **Código:** `scale_absences.py` e `POST /users/profile/scale-absence`. A ausência grava-se e aguarda; o líder escolhe na Home quem fica, com a sugestão de `candidates_for` (motor da escala); depois fica confirmada e a pessoa é avisada.
- **Sem migration nem configuração.** **Testes:** `tests/test_ausencia_na_escala_v1.py`. **Adam:** sem alteração.

## 2026-12-24 — Diretório de acesso da entidade no login

- **Porquê:** com várias entidades, o login só sabia em qual entrar depois de testar a palavra-passe em todas.
- **Código:** `services/login_directory.py`, campo opcional "Entidade" (`@`) no login e na redefinição da palavra-passe, link `GET /entrar/{diretorio}` e campo na ficha da entidade. Sem diretório, o login funciona como antes.
- **Migration:** `entity_login_directory01` (coluna única e opcional em `entities`, sem dados). **Testes:** `tests/test_diretorio_no_login_v1.py`. **Adam:** sem alteração.

## 2026-12-24 — API do aplicativo, etapa 1 (só leitura)

- **Porquê:** o app Android/iPhone precisa de uma ligação própria, com as mesmas permissões do site.
- **Código:** `routes/mobile_routes.py` (`/api/mobile/v1`), `mobile_sessions.py`, `mobile_views.py` e `mobile_settings.py`. `resolve_actor_processes_v1` saiu de `get_page_data`, sem mudar o comportamento: site e app leem da mesma função.
- **Configuração:** opção **Aplicativo** em Definições > Menu > Geral. Sem ela ligada, o menu não aparece no app.
- **Migration:** `mobile_sessions01` (tabela nova, sem dados). **Testes:** `tests/test_api_app_v1.py`. **Spec:** `docs/specs/api-app-v1.md`. **Adam:** sem alteração; avaliar quando o app gravar registos.

## 2026-12-24 — Todas as entidades com diretório de acesso

- **Porquê:** o diretório é para todas as entidades do tenant, não só para as que o preencherem.
- **Código:** `build_login_directory_v1` cria-o a partir do nome quando a entidade ainda não tem um, ao criar e ao guardar a ficha. No login o campo continua opcional.
- **Migration:** `entity_login_directory02` preenche as entidades sem diretório; não altera os já definidos. **Testes:** `tests/test_diretorio_em_todas_as_entidades_v1.py`. **Adam:** sem alteração.
- **Configuração em produção (com backup):** Verbo Braga com `verbobraga`; na Home do líder, "Escala recusada" e "À espera de resposta".

## 2026-12-24 — Regras de gravação separadas do formulário

- **Porquê:** o app vai criar e editar registos com as mesmas regras do site, sem as copiar.
- **Código:** as regras saíram de `handlers/process_data.py` para `services/process_record_save.py` e `services/process_field_rules.py`. A rota fica a ler o formulário e a redirecionar. Sem mudança de comportamento.
- **Fora deste passo:** os processos guardados na ficha da pessoa continuam na rota. O app ainda não grava.
- **Sem migration nem configuração.** **Testes:** `tests/test_gravacao_registos_v1.py`. **Spec:** `docs/specs/gravacao-registos-v1.md`. **Adam:** sem alteração.

## 2026-12-24 — Home: quantidade ao lado do título

- **Porquê:** o número por baixo do título gastava uma linha em cada card.
- **Código:** `home_leader_blocks_v1.html` e `home_summary_card_v1.html` usam `home-process-title-v1` (título e número na mesma linha). "colaboradores" e "liderados" passam para a dica do número.
- **Sem migration nem configuração.** **Testes:** `tests/test_home_numero_no_titulo_v1.py`. **Adam:** sem alteração.
- **Configuração em produção (com backup):** o líder vê só a Escala de trabalho; Gerar escala e Lugares ficam para o administrador; Rascunho da escala escondido (não entra no cálculo seguinte).

## 2026-12-24 — Gravar uma aba vazia mostra um aviso

- **Porquê:** criar um registo com todos os campos vazios, numa aba sem campos obrigatórios, dava erro 500.
- **Código:** `EmptyRecordError` em `process_records_service.py`; `process_record_save.py` responde "Preencha pelo menos um campo." ao criar e ao editar. Nada é gravado.
- **Sem migration nem configuração.** **Testes:** `tests/test_gravacao_registos_v1.py`. **Adam:** sem alteração.

## 2026-12-24 — Home do líder: cores em "Para resolver"

- **Etiquetas:** escala recusada a vermelho; as outras pendências (ex.: reportes) a amarelo. A cor vem do tipo de pendência, não do nome do processo.
- **Código:** `appgenesis/services/leader_home.py`. **Sem migration nem configuração.** **Testes:** `tests/test_home_lider_presencas_v1.py`. **Adam:** sem alteração.

## 2026-12-24 — Home do líder: datas por baixo do nome

- **"Aguardando confirmação":** as datas de cada colaborador passam para a linha por baixo do nome.
- **Código:** `home_leader_blocks_v1.html`. **Sem migration.** **Testes:** `tests/test_home_lider_presencas_v1.py`. **Adam:** sem alteração.
- **Configuração em produção (com backup):** o card "À espera de resposta" passa a "Aguardando confirmação".

## 2026-12-24 — Home do líder: agenda de todos os departamentos

- **"A seguir":** mostra os eventos dos próximos 14 dias de todos os departamentos, com o departamento ao lado. Antes só os departamentos liderados, e o card parecia vazio.
- **Acesso:** continua a ser o do perfil (menu Agenda e a sua Condição). Sai o limite de 5; entra "Ver mais".
- **Código:** `appgenesis/services/leader_home.py`. **Sem migration nem configuração.** **Testes:** `tests/test_home_lider_v1.py`. **Adam:** sem alteração.

## 2026-12-24 — App móvel: primeiros ecrãs, só de leitura

- **Porquê:** etapa 2 do app Android/iPhone. A configuração continua só no site.
- **Código:** pasta nova `appgenesis-mobile/` (Expo SDK 58, React Native): entrar, Início, Menu, registos, detalhe e conta. Usa `/api/mobile/v1`; o servidor e o site não mudam.
- **Testes:** `npm run check` em `appgenesis-mobile` (tipos, lint e 11 testes). Ainda não corre no CI. Ecrãs vistos no navegador com dados inventados; falta experimentar em Android, iPhone e com contas reais.
- **Provisório:** nome e ícone. Falta o identificador das lojas. **Adam:** sem alteração; o app só lê.

## 2026-12-24 — CI: menos minutos gastos

- **Porquê:** num repositório privado os minutos do GitHub Actions são limitados; em dezembro gastaram-se cerca de 6000 em 24 dias (estimativa).
- **CI:** depois do merge corre só `test`; a suíte completa do `master` corre uma vez por dia. Um commit novo cancela a execução anterior do mesmo PR. PR só de documentação ou de `appgenesis-mobile/` salta os testes do site (`scripts/ci_scope.py`, na dúvida corre tudo).
- **Risco:** uma falha de ecrã causada por dois PRs juntos pode só aparecer na suíte diária. **Testes:** `tests/test_ci_scope_v1.py`. **Adam:** sem alteração.

## 2026-12-24 — Ausências: porque aguarda o líder

- **Ao abrir uma ausência que aguarda o líder:** por baixo do motivo aparece um aviso com ícone de atenção e cada dia, departamento e função em que o colaborador já está escalado. Sai quando a ausência fica confirmada.
- **Código:** `mark_absences` em `appgenesis/services/scale_absences.py` põe o texto em `row.notice`; `setRecordNoticeV1` em `04_dynamic_process_lists.js` mostra-o em qualquer processo cujo registo o traga. **Sem migration nem configuração.** **Testes:** `tests/test_ausencia_na_escala_v1.py`. **Adam:** sem alteração.

## 2026-12-24 — App móvel: APK de teste gerado no GitHub

- **Porquê:** experimentar o app num Android antes das lojas.
- **CI:** `.github/workflows/app-mobile.yml` corre `npm run check` e gera o APK quando `appgenesis-mobile/` muda. O APK fica 14 dias nos ficheiros da execução.
- **App:** identificador provisório `pt.appgenesis.teste`; sem permissões de armazenamento nem de janelas por cima de outros apps; `expo-system-ui` para o modo escuro.
- **Riscos:** o APK liga-se à produção, só de leitura (entrar cria uma sessão), por decisão do utilizador. A chave de assinatura é a de teste, pública: não serve para a loja.

## 2026-12-24 — App móvel: criar e editar registos

- **Porquê:** o app só mostrava dados. Colaborador, líder e administrador passam a fazer o dia a dia no telemóvel.
- **Servidor:** `services/mobile_forms.py` e cinco endereços em `/api/mobile/v1` (formulário, criar, editar, estado, eliminar). Grava pelo mesmo serviço do site, com as mesmas permissões. O que o app não mostra nunca se apaga.
- **App (0.2.0):** formulários, calendário, listas, confirmações e "Responder" em Minhas escalas.
- **Fica no site:** configuração, Equipa, Contactos, Meus dados, listas de linhas e grupos Multiplicar.
- **Imagem Docker:** cópias `.env.*` deixam de entrar.
- **Sem migration nem configuração.** **Testes:** `tests/test_api_app_v1.py` e `npm run check`. **Spec:** `docs/specs/api-app-v1.md`. **Adam:** sem alteração.

## 2026-12-24 — Home do líder: ausências dentro de "Para resolver"

- **"Ausências por confirmar"** deixa de ser um card à parte e passa a ser o primeiro grupo de "Para resolver", com etiqueta amarela. Entra no número do card. A escolha de quem fica e o botão são os mesmos.
- **Com o bloco "Para resolver" desligado** na configuração, continuam a ter card próprio.
- **Código:** `home_leader_blocks_v1.html` e `01_base_layout.css`. **Sem migration nem configuração.** **Testes:** `tests/test_ausencia_na_escala_v1.py`. **Adam:** sem alteração.

## 2026-12-24 — Home: responder à escala, escalas confirmadas e página mais rápida

- **Colaborador:** responde a cada escala no próprio card, sem abrir o registo; a sala aparece, para duas escalas do mesmo dia não parecerem iguais; as confirmadas ficam num card próprio.
- **Líder:** em "Para resolver", cada ocorrência mostra o seu resumo em vez da data em que foi criada.
- **Quem edita todos os registos da escala:** card com as escalas por confirmar ou recusadas dos departamentos sem líder.
- **Velocidade:** a memória do pedido passa a valer na página inteira (`cached_request`) e reconhece a mesma leitura feita por outro repositório igual. Continua a nunca passar de um pedido para outro.
- **Sem migration nem configuração nova.** **Testes:** `tests/test_home_minhas_escalas_v1.py`, `tests/test_solicitar_troca_v1.py`, `tests/test_request_cache_v1.py`. **Adam:** sem alteração de regras; aproveita a mesma memória.

## 2026-12-24 — Escala à mão: erro quando a pessoa já está noutro lugar

- **Regra:** ao gravar a Escala à mão, a mesma pessoa só fica em dois lugares no mesmo dia se as funções o permitirem ("Acumula no mesmo dia?", em Definições > Departamentos). Antes só a geração automática o verificava.
- **Código:** `sharing_conflict_v1` em `appgenesis/services/auto_scale/sharing.py`, chamado por `process_record_save.py` (site e app). **Sem migration nem configuração nova.** **Testes:** `tests/test_solicitar_troca_v1.py`. **Adam:** sem alteração.

## 2026-12-24 — App móvel: menus ligados em produção, revisão e lojas

- **Configuração em produção** (opção Aplicativo, com backup antes): Minhas Escalas e Agenda como atalhos, Ausências, Escala de trabalho, Ensaio, Músicas, Reporte Infantil e Equipa. Muda-se em Definições > Menu.
- **Correção:** um perfil com "criar" ou "editar", mas só com campos de leitura, abria um formulário vazio no app. O botão deixa de aparecer.
- **App (0.2.1):** com o teclado aberto, o botão Gravar fica acima dele; a barra do telemóvel continua legível ao mudar para o modo escuro; deixa de se anunciar para iPad, onde nunca foi testado.
- **Prova num Android simulado** (Android 14, dados inventados), que mostrou os dois primeiros defeitos.
- **Lojas:** textos, formulários, rascunho da política de privacidade e passos em `docs/app-lojas.md`.
- **Sem migration.** **Testes:** `tests/test_api_app_v1.py`. **Adam:** sem alteração.

## 2026-12-24 — App móvel: novo design (0.3.0)

- **Início:** o próximo compromisso fica em destaque, com quanto falta; a agenda e a escala passam a listas simples; o que está vazio fica no fim.
- **Cartões:** o campo "Título…", "Assunto" ou "Tema" dá o título, em vez do tipo ("Reunião"). Os nomes dos campos só aparecem quando fazem falta (datas, números, sim ou não).
- **Listas:** "Novo registo" flutua e deixa a lista ocupar o ecrã; "A seguir" e "Anteriores" numa só peça.
- **Detalhe:** título no topo; Inativar e Eliminar lado a lado, menos fortes do que Editar.
- **Formulário e calendário:** ícones de data e de lista; setas para mudar de mês.
- **Barra de baixo:** "Escalas" em vez de "Minhas Esca…". O leitor de ecrã continua a dizer o nome completo.
- **Só o app:** nada muda no servidor nem na configuração. **Sem migration.** **Testes:** `appgenesis-mobile/tests/format.test.mjs`. **Adam:** sem alteração.

## 2026-12-25 — App móvel: o Início mostra os cartões do Home do site (0.4.0)

- **Pedido:** o Início do app não mostrava os cartões da página Home; devia seguir aquela ordem.
- **App:** o Início mostra os mesmos cartões, pela mesma ordem, com os mesmos botões: confirmar ou recusar uma escala, aceitar uma troca, escolher quem substitui uma ausência. Sai o destaque azul "A seguir".
- **API:** `GET /home` e `POST /home/actions`.
- **Código:** `services/home_cards.py` monta os dados para a página e para o app; `services/scale_actions.py` tem as regras das trocas e ausências, antes dentro dos handlers da página; `services/mobile_home.py` dá a forma do app. O site não muda.
- **Só no site:** apoio, transportes e resumo do sistema.
- **Ordem de publicação:** servidor antes do APK 0.4.0. A versão 0.3.0 continua a funcionar.
- **Sem migration nem configuração.** **Testes:** `tests/test_home_app_v1.py` e `npm run check`. **Spec:** `docs/specs/api-app-v1.md`. **Adam:** sem alteração.

## 2026-12-25 — Home do líder: ausências com seta em vez de campo

- **Card:** em "Ausências por confirmar" deixa de haver lista de pessoas e botão. Cada escala tem a seta que a abre no menu Escala. Trocar lá a pessoa confirma a ausência, como já acontecia.
- **Abrir um registo:** a lista mostra as linhas até ao registo, e o formulário fica por baixo da linha dele. Vale para todas as setas "Abrir" (`revealTableRow` em `process_shell_runtime_v1.js`).
- **Retirado:** `replace_absent`, `candidates_for` e a ação `replace` de `POST /users/profile/scale-absence`. **Sem migration nem configuração nova.** **Testes:** `tests/test_ausencia_na_escala_v1.py` e `tests/test_abrir_registo_uma_vez_v1.py`. **Adam:** sem alteração.

## 2026-12-25 — Campo de lista herdado

- **Opção nova** em Definições > Menu, "Preencher automaticamente: Herdado", para campos de lista: preenche-se ao criar e não muda depois de gravado. Usa-se no Departamento da Escala de trabalho.
- **Código:** `AUTO_FILL_INHERITED_V1`; o servidor mantém o valor em `process_record_save.py` e o ecrã usa o bloqueio dos Campos subsequentes. **Sem migration.** **Testes:** `tests/test_campos_ocultos_por_perfil_v1.py`. **Adam:** o campo continua a contar como campo a preencher.

### 2026-12-27 — Configuração do resumo de reuniões por entidade

- Ramo `fix/agenda-textos-config`. O tipo selecionado em Mensagens e os formatos de resumo são usados no teste e na execução semanal. O parâmetro enviado à Meta usa uma linha.
- No Genesys, 36 testes focados e 2239 testes da suíte passaram, 12 foram ignorados. Pyflakes passou. A simulação de `python -m scripts.agenda.configure_summary_fields --entity-number 1001` encontrou sete campos adicionais para o cabeçalho Mensagens. Aplicar com `--apply` apenas após backup e deploy.
- A API reconheceu as credenciais de teste e o modelo pt_PT estava em análise. Envio e validação visual dos novos campos pendentes. Sem alterações ao esquema ou às operações do Adam.

## 2026-12-27 — Livraria, etapa 1: base

- **Módulo pago `livraria`** com a secção Livraria e cinco menus: Ponto de venda, Catálogo, Compras e stock, Caixa e Relatórios. Os ecrãs abrem com o acesso validado, mas ainda não têm funções.
- **Acesso:** o menu só aparece com o módulo ativo na entidade e o menu dado por um perfil com Exibir. A rota usa a mesma regra e responde 403, também para quem vê todos os menus.
- **Barra lateral:** um menu pode abrir a rota de um módulo (`appgenesis/modules/menus.py`).
- **Migration** `livraria01`: 12 tabelas novas, nenhuma existente muda. **Instalação:** `scripts/modules/setup_bookstore.py --activate 1001`.
- **Testes:** `tests/test_livraria_base_v1.py`; migration testada em Postgres 16 (subir, descer, subir). `alembic check` acusa três diferenças que já existiam no `master` (`process_records`, `entity_menu_fields.label`, `support_entity_link_events.link_id`).
- **Spec:** `docs/specs/livraria-pos-v1.md`. **Adam:** respeita o módulo; sem capacidades novas (`docs/adam/COVERAGE.md`).

## 2026-12-27 — Livraria, etapa 2: catálogo

- **Ecrã Catálogo** com os separadores Livros, Categorias, Autores e Editoras: criar, editar, inativar e eliminar, nas listas padrão (ativos e inativos, pesquisa, Mais / Menos, formulário por baixo da linha).
- **Capas** com `pillow` (dependência nova): imagem validada, reduzida e gravada em WEBP no volume novo `app_bookstore_prod`, incluído no backup auxiliar. O volume nasce no primeiro `up -d web`; o backup das 03:20 falha se ele ainda não existir.
- **Base para os outros ecrãs do módulo:** `templates/modules/module_shell.html`, `get_app_shell_context_v1` e `open_menu`. A barra lateral ganha a opção de mostrar os menus como ligações, usada só nessas páginas.
- **Sem migration.** **Testes:** `tests/test_livraria_catalogo_v1.py`; fluxo completo num browser com Postgres 16, em 1366, 1024 e 390 px.
- **Spec:** `docs/specs/livraria-pos-v1.md`. **Adam:** sem capacidades novas (`docs/adam/COVERAGE.md`).

## 2026-12-27 — Livraria, etapa 3: compras e stock

- **Ecrã Compras e stock** com os separadores Compras (ativas e anuladas), Inventário e Movimentos. O stock só muda com um movimento e o custo médio refaz-se a partir deles.
- **Anular em vez de alterar:** uma compra errada anula-se, com autor e motivo, e regista-se de novo a partir dos mesmos dados.
- **Migration** `livraria02`: quatro colunas de anulação em `bookstore_purchases` e o movimento `purchase_void`. Nenhum registo existente muda. O downgrade falha se já houver compras anuladas.
- **FastAPI 0.168** passa a mínimo: o Inventário precisa de `form_limits`, porque o limite de 1000 campos só dava para 250 livros.
- **Testes:** `tests/test_livraria_stock_v1.py`; em Postgres 16, doze compras simultâneas, fatura repetida, perda e anulação em corrida, sempre com stock igual à soma; fluxo completo num browser em 1366, 1024 e 390 px.
- **Spec:** `docs/specs/livraria-pos-v1.md`. **Adam:** sem capacidades novas (`docs/adam/COVERAGE.md`).
- **Produção:** `7472ff00`, testado na 1001. Dados de teste apagados por SQL, com backup antes: movimentos 5 → 0, linhas de compra 2 → 0, compras 2 → 0, livros 1 → 0.

## 2026-12-27 — Livraria, etapa 4: importação da folha

- **Separador Importar** no Catálogo: simula, mostra o que entra e o que precisa de correção, e só depois grava. A simulação é a própria importação, desfeita no fim.
- **Pode repetir-se:** um livro que já existe nunca muda e uma linha de compra nunca entra duas vezes. As capas ligam-se pelo nome do ficheiro.
- **Fora desta etapa:** as vendas antigas, que ficam para a etapa 7.
- **Migration** `livraria03`: coluna `import_key` em `bookstore_purchase_lines`, única por entidade. Nenhum registo existente muda.
- **Dependências novas:** `openpyxl` (ler `.xlsx`) e `defusedxml` (protege a leitura de ficheiros preparados para esgotar a memória).
- **Testes:** `tests/test_livraria_importacao_v1.py`, com uma folha inventada; fluxo completo num browser com Postgres 16, com 267 títulos, 148 compras e 101 vendas, em 1366, 1024 e 390 px.
- **Spec:** `docs/specs/livraria-pos-v1.md`, secção 7. **Adam:** sem capacidades novas (`docs/adam/COVERAGE.md`).
- **Produção:** PR #1125, 2026-12-28, com backup antes. Simulação de uma folha inventada e da folha real na entidade 1001; nada gravado.
- **Ajuste depois de simular a folha real (2026-12-28):** a coluna ISBN também traz códigos de barras que não são ISBN. Vão para o Código de barras do livro, em vez de se perderem. Sem migration.
- **Importação da folha real (2026-12-28):** autorizada pelo dono do projeto, na entidade 1001. Antes: 0 livros e 0 compras; depois: 260 livros (146 ativos, 114 sem preço nos inativos), 11 compras e 295 exemplares. Uma segunda simulação não encontrou nada novo.

### Mensagens — compatibilidade com a navegação após guardar

- A publicação do PR #1131 apresentou 23 campos e a pré-visualização correta na entidade 1001. Guardar devolveu HTTP 422 antes da persistência devido aos dois parâmetros de navegação do controlador global. A imagem anterior foi reposta, com HTTP 303 na gravação e 23 campos preservados. Sem alterações de esquema ou envios manuais.
- Reproduzido o erro com os parâmetros de navegação em teste isolado. Os parâmetros são excluídos da validação de chaves de configuração e nunca são persistidos ou utilizados como destino. Pedidos só com metadados ou com campos desconhecidos são rejeitados.
- No Genesys passaram 23 testes focados, pyflakes e a suíte do CI com 2369 aprovados e 12 ignorados. A validação da nova imagem na ficha de produção depende do merge e deploy.

### Agenda — isolamento do Chromium para o emparelhamento (fase 5)

- Ramo fix/whatsapp-chromium-sandbox. Publicado o PR #1247 no Genesys com backup verificado de 60 tabelas. Na entidade 1001 foi desativado o teste manual (uma ficha ativa para zero, apenas enabled mudou). Credencial preservada, agendamento desligado, emparelhamento e identificador de teste desativados.
- Perfil seccomp exclusivo do conector, derivado da política efetiva do Docker 29.9.3 em ARM64 com todas as capacidades removidas. Acrescenta clone apenas para os conjuntos de namespaces USER, PID ou USER+PID+NET, unshare apenas USER e chroot para o isolamento interno. Não alterar o perfil global. Rever a base antes de atualizar Docker ou mudar arquitetura.
- Eliminada a opção de arranque sem sandbox. O cliente valida os namespaces e Seccomp-BPF em chrome://sandbox antes da navegação externa. Se falhar, manter o serviço parado e o emparelhamento desligado.
- No Genesys passaram cinco testes Node, node --check, o arranque e fecho do Chromium real sem rede via Compose, 73 testes focados e a suíte (2731 aprovados, 12 ignorados). Sem sessão real ou envio. A validação em produção do novo perfil depende de integração e deploy.

### Agenda — teste individual pelo WhatsApp Web (fase 5)

- Ramo feat/whatsapp-web-teste-individual. Publicado o PR #1244 com backup verificado de 60 tabelas. Na entidade 1001 foram acrescentados dois campos ao cabeçalho Mensagens (30 para 32, zero pendentes na segunda simulação). O perfil de edição recebe ambos. Validação do fragmento real em Chromium isolado, socket privado inativo, sem emparelhamento ou mudança de método.
- O teste do painel verifica o método e a entidade atuais, campos editáveis, acesso à Agenda, número guardado e sessão pronta. O complemento Compose identifica a entidade pelo número e exige WA_WEB_TEST_ID de 32 dígitos hexadecimais minúsculos por teste autorizado. Vazio bloqueia o envio. Nunca renovar após resultado incerto sem reconciliação. Sem envio por grupo, agendamento Web ou operação nova no Adam.
- No Genesys passaram 73 testes focados e a suíte com 2730 aprovados e 12 ignorados. Chromium isolado validou o formulário dos dois métodos. Foram simuladas confirmações, falhas e ausência de resposta. A prova real depende de publicação, isolamento do Chromium, emparelhamento e autorização de um teste. Sem alteração na sandbox de produção.

### Agenda — controlo de sessão em Mensagens (fase 4)

- PR do ramo feat/whatsapp-web-painel. Fase 3 (#1241) publicada após backup verificado de 60 tabelas. A máscara de criação do backup restringiu os ficheiros novos do serviço. Corrigidas permissões apenas do código. Serviço 1001 saudável, inativo, sem portas publicadas ou redução da sandbox.
- O comando configure_summary_fields --web-session cria no cabeçalho Mensagens duas listas locais. As opções usam chave técnica seguida de | e rótulo editável. A simulação com a estrutura da entidade 1001 passa de 30 para 32 campos sem duplicar. Sem escrita na base de produção.
- O painel verifica permissões, regras e número ativo. O complemento panel.compose.yml monta só o socket de WA_ENTITY_NUMBER. Manter WA_PAIRING_ENTITIES vazio até autorização de ligação. QR transitório, sem cache. Adam não recebe ações de emparelhamento nem acesso ao QR.
- Testes no Genesys com 64 focados, 2717 aprovados e 12 ignorados na suíte, 7 verificações após rebase do PR de perfis. Chromium em 1280 e 390 com QR simulado. Socket real em leitura respondeu 200 para 1001 e 404 para outro número. Por validar após deploy a ficha em produção. Nenhuma sessão emparelhada ou mensagem enviada.

### Agenda — serviço de sessões WhatsApp Web (fase 3)

- Ramo feat/whatsapp-web-sessoes. Compose separado por número de entidade, perfil persistente e socket Unix privado. Sem portas publicadas, ligação automática, alteração de dados ou operação nova no Adam. A fase 4 trata da autorização, dos campos e da ligação ao painel.
- No Genesys, a fase 2 (#1239) foi publicada com backup verificado, aplicação saudável e preparação validada na entidade 1001 sem envio. Para a fase 3 passaram 4 testes Node, o arranque e fecho do Chromium sem rede, node --check, npm audit das dependências instaladas, 52 testes focados e a suíte após rebase (2709 aprovados, 12 ignorados).
- O Chromium não iniciou com a sandbox interna no Docker do Genesys. O teste sem rede usou CONTAINER_ONLY_SANDBOX=1 em contentor descartável sem privilégios. A opção reduz isolamento e fica desligada por defeito. Exige decisão antes de qualquer ligação real. A versão de Puppeteer difere da original para evitar dependências vulneráveis. A compatibilidade com o WhatsApp real fica por validar.
- Reversão do serviço isolado com docker compose down no respetivo projeto e entidade, preservando volumes. Sem sessão emparelhada ou envio real nesta fase.

### Agenda — seleção do método de envio por entidade (fase 2)

- PR do ramo refactor/mensagens-metodos-envio. O painel, o teste por comando e a rotina semanal usam a mesma preparação. A ausência do campo mantém a Cloud API. Um método inválido ou indisponível bloqueia o envio antes da reserva semanal.
- A escolha persiste nos valores adicionais da entidade. O WhatsApp Web fica desativado até existir o serviço de sessões. Sem alteração de menus, operações do Adam, esquema ou dados em produção.
- No Genesys passaram a compilação, pyflakes, 52 testes focados e a suíte do CI (2705 aprovados, 12 ignorados). Fornecedor simulado, sem envio real. A validação da nova imagem na entidade 1001 depende de integração e deploy.

### Agenda — acompanhamento da entrega no WhatsApp

- Ramo fix/agenda-webhook-entrega. O envio individual ou semanal cria uma referência por tentativa na entidade antes da chamada. O webhook assinado confere o remetente e a referência ou o identificador da mensagem. Estados repetidos ou atrasados não apagam entregas. Conserva apenas estado, canal, código de erro e resumos criptográficos do remetente e identificador. Sem nova operação do Adam ou alteração de esquema.
- No Genesys passaram 43 testes focados e a suíte com 2598 aprovados, 12 ignorados e dois avisos. Pyflakes, compilação e diff verificados. Sem envio real. A validação externa exige configurar o segredo da aplicação e o token de verificação, subscrever a aplicação correta e validar as permissões de envio. O registo anterior de aceitação não permite recuperar o motivo da não entrega.
- Após deploy, validar a rota pública com subscrição verificada e uma única tentativa autorizada. Uma aceitação pela API não prova entrega. Sem repetição automática.

### Mensagens — origens dos campos da Agenda

- A opção --agenda-sources em scripts/agenda/configure_summary_fields.py prepara sete seletores locais em Mensagens. A atribuição é explícita por entidade e simula por omissão. O tipo provém da lista da Agenda filtrada pela regra do departamento-alvo. Pré-visualização e rotina semanal partilham a resolução. Configuração inválida bloqueia o envio. As restantes entidades conservam o fluxo anterior. Sem nova operação do Adam.
- Simulação isolada com metadados da entidade 1001, sete origens válidas, um tipo elegível e zero duplicados na repetição. Sem aplicar campos ou enviar mensagens. No Genesys passaram 65 testes focados e a suíte com 2530 aprovados e 12 ignorados após disponibilizar defusedxml 0.7.1 no contentor de testes. Pyflakes e git diff --check passaram.
- PR #1155 publicado com backup verificado. Na entidade 1001 o seletor de finalidade mostrou os oito textos e a opção de desvincular. Gravação da ficha existente com resposta 303 e pré-visualização com duas reuniões futuras. Aplicação dos novos seletores e validação visual dependem de aprovação do próximo deploy.

### Mensagens — finalidade dos textos do resumo

- Em Configuração dos campos, os textos longos de Mensagens podem assumir uma finalidade do resumo da entidade. Os rótulos vêm dos campos originais. Para transferir uma finalidade, desvincular primeiro o campo anterior. Os valores do resumo permanecem associados à finalidade, incluindo durante a desvinculação. Sem acesso a tokens, destinos ou ativação por este seletor.
- As permissões e regras do campo original também limitam o associado. O Adam não recebe operações novas. Não há migração nem alteração manual de dados.
- Contentor isolado do Genesys com 61 testes focados e suíte do CI com 2465 aprovados e 12 ignorados. Pyflakes e node --check passaram. Validação visual do seletor em produção pendente de CI e aprovação.
- PR #1153 publicado em produção com backup, saúde e migrations verificadas. Entidade 1001 com 23 campos, uma gravação dos valores existentes com resposta 303 e pré-visualização de três reuniões. Sem regras subsequentes ativas na entidade para exercitar no browser.

### Mensagens — campos subsequentes no formulário

- No ramo feat/mensagens-regras, a grelha usa a chave original dos campos e as regras do menu. Reaplica visibilidade e só leitura, preserva bloqueios por objeto e exclui o conteúdo da credencial dos acionadores. Sem nova operação no Adam ou alteração de dados.
- Validação no contentor isolado do Genesys com 43 testes focados e suíte do CI com 2462 aprovados, 12 ignorados e dois avisos de dependências. Pyflakes e node --check passaram. Validação visual em produção pendente de CI, aprovação e deploy.
- O PR #1152 anterior foi validado na entidade 1001 com 23 campos, três reuniões e uma gravação dos valores existentes com resposta 303. Sem envio.

### Mensagens — grupos e ocupação da linha

- Validação do PR #1133 em produção na entidade 1001 com backup. Uma gravação pelo formulário devolveu 303, mantendo os valores existentes, o token e a pré-visualização de três reuniões. Sem SQL manual.
- O ramo feat/mensagens-layout aplica grupo, título, ocupação e linha configurados pelo mesmo motor dos processos. Sem alteração de regras de acesso, de armazenamento, de catálogo do Adam ou de envio.
- Contentor isolado no Genesys com 42 testes focados e suíte CI com 2461 aprovados e 12 ignorados. Pyflakes e node --check passaram. O teste de ocupação inclui agora a adesão explícita de grelhas renderizadas no servidor. Validação visual desta etapa pendente após CI e aprovação.

### Mensagens — gravação dos campos adicionais por entidade

- Inventário em leitura na entidade 1001 com 23 campos associados à aba. O formulário e a gravação usam a configuração da entidade e as permissões por campo. Valores adicionais preservam a chave original e coexistem com a configuração cifrada da integração.
- Validação no contentor isolado do Genesys com 22 testes focados, pyflakes e suíte do CI (2367 passaram, 12 ignorados). Testes de navegador no CI do PR. Nenhuma escrita de dados em produção. O monitor e a tentativa de teste mantêm-se separados.
- O Adam não tem um fluxo de envio nesta área. Permanecem para as próximas etapas o editor de finalidades, a apresentação completa das regras, a origem dos dados e o processamento dinâmico.

## 2026-12-28 — Livraria, etapa 5: ponto de venda e caixa

- **Ponto de venda** tátil em página própria: abrir caixa, vender por toque, pesquisa ou leitor, receber em dinheiro (com troco), cartão ou MB WAY, reforçar, retirar para a Tesouraria e fechar com contagem.
- **Menu Caixa:** histórico das caixas e formas de pagamento (criar, mudar o nome e a ordem, inativar).
- **Segurança da venda:** uma só transação com os livros bloqueados; repetir o pedido devolve a mesma venda; sem resposta do servidor, o ecrã só deixa repetir o mesmo pedido.
- **Fora desta etapa:** desconto, crédito, espera, anulação, dois pagamentos e comprovativo (etapa 6). Até lá, só para testes.
- **Migration:** nenhuma; as tabelas vieram na etapa 1.
- **Testes:** `tests/test_livraria_pos_v1.py` e `tests/test_livraria_pos_js_v1.py`. Em Postgres 16: último livro em oito vendas simultâneas, o mesmo pedido oito vezes, abertura e fecho em corrida com vendas, sempre com o stock igual à soma. Fluxo completo num browser, com a resposta do servidor cortada a meio, em 1920, 1366, 1024, 800 e 390 px.
- **Spec:** `docs/specs/livraria-pos-v1.md`, secção 5. **Adam:** sem capacidades novas (`docs/adam/COVERAGE.md`).
- **Produção:** PR #1132, 2026-12-28, com backup antes. Culto simulado na entidade 1001 (três vendas, em dinheiro, cartão e MB WAY, e uma retirada) fechado com diferença zero.
- **Dados de teste apagados por SQL**, com autorização e backup antes. Antes: 1 caixa, 3 vendas e 291 exemplares; depois: 0 caixas, 0 vendas e 295 exemplares, com o stock igual à soma dos movimentos.
- **Ajuste depois do culto simulado:** a pesquisa limpa-se quando a venda fica registada, para a venda seguinte começar com a estante inteira. PR #1138, em produção desde 2026-12-28.

## 2026-12-28 — Livraria, etapa 6A: desconto, dois pagamentos, espera e anulação

- **Desconto** por livro ou em toda a venda, em percentagem. Quem vende vai até ao limite do novo separador **Definições** do menu Caixa (10 % por omissão); acima, só quem tem Editar no Ponto de venda.
- **Dois pagamentos** em formas diferentes, **vendas em espera** no equipamento e **lista de vendas** com procura por número.
- **Anulação** com Eliminar e motivo, de qualquer dia. O stock regressa, o dinheiro sai da caixa aberta e uma caixa já fechada não muda.
- **Migration** `livraria04`: coluna `voided_cash_session_id` em `bookstore_sales`, obrigatória numa venda anulada. Nenhum registo existente muda.
- **Fora desta parte:** crédito e comprovativo (6B). As vendas reais esperam pela resposta da contabilista.
- **Testes:** `tests/test_livraria_pos_v1.py` e `tests/test_livraria_pos_js_v1.py`, com os mesmos casos de arredondamento no servidor e no ecrã. Em Postgres 16: a mesma venda anulada seis vezes ao mesmo tempo, anulação em corrida com vendas e com o fecho, sempre com o stock igual à soma. Fluxo completo num browser, com a resposta do servidor cortada a meio e com um vendedor sem Editar nem Eliminar. Toque simulado em 1366 e 1024 px; em 1920, 800 e 390 px, só a disposição. Falta a prova num ecrã tátil real.
- **Spec:** `docs/specs/livraria-pos-v1.md`, secções 4, 5 e 8. **Adam:** sem capacidades novas (`docs/adam/COVERAGE.md`).
- **Produção:** PR #1143, 2026-12-28, com backup antes. Na entidade 1001, uma venda com desconto e dois pagamentos, uma espera, uma anulação e o fecho com diferença zero. Os dados desse teste ficaram, por escolha do dono do projeto: caixa 1, vendas 1 (anulada) e 2, e 294 exemplares no sistema para 295 na estante.

## 2026-12-28 — Livraria, etapa 6B: crédito e comprovativo

- **Crédito** com cliente obrigatório: uma pessoa dos Contactos, sem copiar os dados dela, ou nome e telefone. Pode pagar logo uma parte. O ecrã mostra o que a pessoa já deve.
- **Dívidas** recebidas no ponto de venda, no todo ou em parte, na caixa aberta. A caixa mostra à parte o que se vendeu a crédito e as dívidas recebidas.
- **Comprovativo** de 80 mm pelo browser, no fim da venda ou a partir da lista. Cabeçalho e rodapé nas **Definições** do menu Caixa.
- **Sem migration:** as tabelas da etapa 1 já o previam. A forma de pagamento «Crédito» cria-se na primeira abertura do ponto de venda ou das Formas de pagamento.
- **Testes:** `tests/test_livraria_credito_v1.py`. Em Postgres 16: a mesma dívida recebida seis vezes ao mesmo tempo, e receber em corrida com anular e com fechar. Fluxo completo num browser, com a resposta do servidor cortada a meio e com um vendedor sem Editar nem Eliminar; comprovativos gerados em PDF de 80 mm. Falta a prova num ecrã tátil e numa impressora reais.
- **Spec:** `docs/specs/livraria-pos-v1.md`, secção 5. **Adam:** sem capacidades novas (`docs/adam/COVERAGE.md`).
- **Produção:** PR #1145, 2026-12-28, com backup antes. Na entidade 1001, a venda 5 (3,90 €, cliente inventado): 1,00 € em MB WAY e 2,90 € a crédito, recebidos depois por cartão. Os totais da caixa e o stock batem certo. Ficou na caixa 2, que já estava aberta e assim continua.

## 2026-12-28 — Livraria, etapa 7A: relatórios e Excel

- **Quatro relatórios** no menu Relatórios: Vendas (por dia), Livros (custo e margem, por livro, autor, editora ou categoria), Stock (valor ao custo, mínimos e parados) e Dívidas (por pessoa). Cada um transfere-se em Excel.
- **Uma anulação conta no dia em que é feita:** um mês já entregue não muda.
- **Sem migration.** O ecrã «em preparação» deixou de existir, porque todos os menus da Livraria já têm funções.
- **Testes:** `tests/test_livraria_relatorios_v1.py`. Os totais são iguais aos das caixas e aos movimentos de stock, também em Postgres 16. Ecrãs vistos num browser em 1366, 768 e 390 px.
- **Produção:** PR 1148 (merge `7d0a9640`) com deploy em 2026-12-28 e backup antes. Na entidade 1001, só leitura: os quatro relatórios são iguais à base de dados e os quatro ficheiros Excel transferem-se.
- **Fora desta parte:** entrega à Tesouraria (7B) e vendas antigas da folha (7C).
- **Spec:** `docs/specs/livraria-pos-v1.md`, secção 5. **Adam:** sem capacidades novas (`docs/adam/COVERAGE.md`).

## 2026-12-28 — Livraria: capas dos livros (dados em produção)

- **Entidade 1001:** livros com capa passaram de 0 para 224, em 260. Backup antes: `appgenesis-prod-pre-capas-20261228-160144.sql.gz`.
- **Origem:** pasta `TITULOS_Images` da folha, gravada com `store_cover` no volume `app_bookstore_prod`. As imagens não entram no Git.
- **A folha tinha capas trocadas:** 26 imagens serviam a dois livros. Cada capa foi comparada com o título; as trocas que a pasta permitia corrigir foram corrigidas e 36 livros ficaram sem capa.
- **Segunda parte:** de 224 para 250 livros com capa, com 26 imagens do site da Verbo Shop, comparadas uma a uma. Backup antes: `appgenesis-prod-pre-capas2-20261228-160656.sql.gz`. Faltam 10 livros, um deles ativo (n.º 125, Bíblia NVT Preto).

## 2026-12-28 — Livraria, etapa 7B: entrega à Tesouraria e número de documento das vendas

- **Âmbito:** ao fechar a caixa indica-se quanto se entrega; o resto é a sugestão para a abertura seguinte. Cada entrega, no fecho ou a meio da caixa, fica por confirmar no menu Caixa até outra pessoa, com Editar, escrever o que recebeu. As vendas passam a ter número de documento (`VS00000001`).
- **Migration `livraria05`:** cinco colunas `received_*` e o tipo `closing_handover` em `bookstore_cash_movements`. As retiradas já feitas ficam por confirmar. As notas das devoluções trocam «Venda 1» pelo número de documento. Voltar atrás apaga as entregas feitas no fecho.
- **Riscos:** com uma só pessoa com Editar no menu Caixa, as entregas dela ficam por confirmar.
- **Fora desta parte:** vendas antigas da folha (7C).
- **Validação:** PR 1150, CI 2/2, suíte completa e browser no servidor de testes. Produção em `5c15ce55`, com `livraria05`; backup antes: `appgenesis-prod-pre-5c15ce55-20261228-170349.sql.gz`. Na entidade 1001, as 5 vendas têm número VS, a nota da devolução mudou (1 linha) e o fecho mostra a entrega. Falta confirmar uma entrega com uma segunda conta.
- **Spec:** `docs/specs/livraria-pos-v1.md`, secção 5. **Adam:** sem capacidades novas (`docs/adam/COVERAGE.md`).

## 2026-12-28 — Livraria: procurar o ISBN e a capa no site do fornecedor

- **Âmbito:** separador Fornecedores no Catálogo, com o site de cada um, e botão «Procurar no site» no formulário do livro. Só preenche campos vazios; grava-se em Guardar.
- **Migration `livraria06`:** tipo `supplier` e coluna `website` em `bookstore_lists`. Voltar atrás apaga os fornecedores da lista; as compras não mudam, porque guardam o nome em texto.
- **Riscos:** depende de a loja publicar a lista de produtos e o ISBN. As capas são da loja: o uso precisa da autorização dela.
- **Validação:** suíte completa, migration nos dois sentidos em Postgres 16 e browser (1366, 768 e 390 px), com pesquisas reais no site da Verbo Shop. PR 1154, CI 2/2.
- **Produção:** `740a4ce2`, com `livraria06`; backup antes: `appgenesis-prod-pre-740a4ce2-20261228-181049.sql.gz`. Entidade 1001: fornecedores de 0 para 1 (Verbo Shop), criado no servidor com `save_item`; a pesquisa e a leitura da capa funcionam a partir do servidor. Ecrã visto com o administrador, sem guardar nenhum livro.
- **Spec:** `docs/specs/livraria-pos-v1.md`, secção 5. **Adam:** sem capacidades novas (`docs/adam/COVERAGE.md`).

## 2026-12-28 — Livraria: etapa 7C cancelada

- **Decisão do dono do projeto:** as vendas antigas da folha não se importam. O histórico de vendas começa do zero no Gênesis; por enquanto a Livraria continua em testes.
- **Consequência:** o stock importado das compras não desconta o que a folha vendeu. A contagem física do arranque (etapa 8) acerta-o.
- **Antes do arranque:** eliminar as vendas e as caixas de teste da entidade 1001, com backup e autorização.

## 2026-12-28 — Livraria: ponto de venda em ecrã inteiro

- **Âmbito:** o menu lateral e o botão «Abrir ponto de venda» abrem-no em ecrã inteiro; «Sair» repõe o ecrã e volta à página onde se estava. Botão no cabeçalho para entrar e sair do ecrã inteiro.
- **Sem migration.** No iPhone, sem ecrã inteiro no browser, abre como antes.
- **Riscos:** F5 e o Retroceder do browser saem do ponto de venda para a página anterior; a venda a meio fica guardada no aparelho.
- **Validação:** suíte completa e browser (1366 e 390 px), com venda, comprovativo, Esc e sessão terminada. Produção (28/12, backup antes): abre por cima da página e pede o ecrã inteiro; o browser usado no teste não o concede, falta ver num Chrome normal. Aí viu-se que as saídas dos ecrãs da caixa iam para o Home: corrigido para voltarem à página onde se estava.
- **Spec:** `docs/specs/livraria-pos-v1.md`, secção 5. **Adam:** sem capacidades novas.

## 2026-12-28 — Acesso por função: default deny (PR 1157) e correções de dados em produção

- **Âmbito:** abas, cabeçalhos, campos e menus são negados por defeito. O utilizador só vê o que o perfil de autorização aplicável com Exibir e a função lhe dão. Menus core (home, meu_perfil, agenda, ausencias, minhas_escalas) ficam visíveis sem função.
- **Código:** PR 1157, merge `7815fa5c`. Perfil sem Objeto continua sem restrição de campos (perfis de líder em produção dependem disso).
- **Dados em produção (entidade 1001), sem migration:**
  1. Função `reporte_infantil_lider`: `user_ids` de 2 para 1 (`[98, 163]` para `[98]`). Retira a utilizadora 163 (colaboradora) da função de líder, que dava todas as abas. Contagem de funções: 14 antes e 14 depois. Backup: `appgenesis-prod-pre-fix-reporte-lider-20261228-185205.sql.gz`.
  2. Perfil `appreporte` (Reporte Infantil (Colaborador)): Objeto de 11 para 9 campos. Retira `app_reporte.custom_estado` e `app_reporte.custom_n_da_entidade`. Backup: `appgenesis-prod-pre-fix-appreporte-objeto-20261228-192127.sql.gz`.
- **Validação:** no servidor, para o utilizador 163, a consulta Reporte ocorrência fica oculta e os campos Estado e Nº da entidade ficam fora. No browser, as abas mostram só «Reporte sala». Formulário não aberto visualmente.
- **Riscos:** na visita anterior, o browser mostrou a aba Reporte ocorrência; a causa não foi confirmada, e o recarregamento seguinte já não a mostrou. Reverter: repor o valor anterior de cada alteração com o backup correspondente.
- **Spec:** `docs/specs/acesso-por-funcoes.md`. **Adam:** não avaliado nesta entrega.

## 2026-12-29 — Livraria: check-in por QR, pontos e vouchers

- **Âmbito:** no ponto de venda, **Check-in** mostra um QR; a pessoa lê-o com a app ou com a câmara e a venda fica em nome dela. Cada euro dá pontos e os pontos dão vouchers de desconto, que aparecem no Home da app. Relatório **Clientes**. No cabeçalho, só o logotipo da entidade, antes de «Sair».
- **Configuração:** Caixa > Definições > Pontos e vouchers. Vem desligado.
- **Migration `livraria07`:** tabelas `bookstore_checkins`, `bookstore_points` e `bookstore_vouchers`; colunas novas em `bookstore_settings`, `bookstore_sales` e `bookstore_sale_lines`. As vendas já feitas não mudam. Testada em Postgres 16 (subir, descer, subir).
- **Dependência nova:** `segno`, que desenha o QR.
- **Testes:** `tests/test_livraria_pontos_v1.py`. Percurso completo num browser com Postgres 16: QR lido da imagem, check-in pela API da app, voucher, espera entre duas pessoas, crédito e código acabado; ecrãs em 1366, 1180, 1024, 820 e 390 px.
- **App 0.5.0:** botão **Fazer check-in** no cartão «Pontos da livraria» e leitura do QR com `expo-camera`. A única permissão nova é a câmara. Percurso testado na versão web, com uma câmara simulada a ler um QR verdadeiro; falta num telemóvel.
- **Produção (29/12):** PR 1174, `2b3ea165`, com `livraria07`; backup antes: `appgenesis-prod-pre-2b3ea165-20261229-113054.sql.gz`. Livros, compras, movimentos e vendas com a mesma contagem (260, 11, 160 e 7). Na entidade 1001, os pontos passaram de desligados a ligados com `save_points`: 1 ponto por euro, 100 pontos por voucher, 5,00 € em compras a partir de 10,00 €, 90 dias.
- **Riscos:** na 1001 ainda não houve uma venda com check-in. Sem a app 0.5.0, a câmara do telemóvel abre a página do site, onde é preciso ter a sessão aberta.
- **Spec:** `docs/specs/livraria-pontos-v1.md`. **Adam:** sem capacidades novas (`docs/adam/COVERAGE.md`).

## 2026-12-29 — Livraria: campanhas e pontos por livro

- **Pedido:** cada entidade configura as suas campanhas e o que vale um ponto; as pessoas veem a campanha em vigor num aviso da app.
- **Mudança:** aba **Campanhas** no menu Caixa (desconto, pontos a multiplicar ou só aviso, com dias, categoria e só com check-in) e regra dos pontos por euro, por livro ou pelos dois. O ponto de venda aplica a campanha sozinho e recusa a venda se ela mudou entretanto.
- **Migration `livraria08`:** tabela `bookstore_campaigns`, `bookstore_settings.points_per_book` e `bookstore_sale_lines.campaign_name`. Nenhuma venda nem regra existente muda. Testada em Postgres 16 (subir, descer, subir).
- **App 0.6.0:** aviso no Início, uma vez por campanha, e cartão «Campanhas da livraria». Percurso testado na versão web.
- **Testes:** `tests/test_livraria_campanhas_v1.py`. Percurso num browser com Postgres 16: criar a campanha, vender, acabar a meio da venda, só com check-in e comprovativo; ecrãs em 1366, 1180, 820 e 390 px.
- **Produção (29/12):** PR 1179, `bfc32eac`, com `mobilepush01` (PR 1172) e `livraria08`; backup antes: `appgenesis-prod-pre-bfc32eac-20261229-130934.sql.gz`. Livros, compras, movimentos e vendas com a mesma contagem (260, 11, 160 e 7). Nenhuma campanha criada; a regra da 1001 continua em 1 ponto por euro, 0 por livro e 100 pontos por voucher.
- **Spec:** `docs/specs/livraria-campanhas-v1.md`. **Adam:** sem capacidades novas (`docs/adam/COVERAGE.md`).

## 2026-12-29 — Livraria: a loja passa da entidade 1001 para a 1000

- **Pedido:** a Verbo Shop aparece só na entidade 1000. As pessoas da 1001 continuam a comprar com check-in, pontos e crédito.
- **Mudança:** cada comprador passa a ser a entidade e a pessoa; em Caixa > Definições há nome, logótipo e «Entidades que compram nesta loja». Script `scripts/modules/move_bookstore_entity.py`.
- **Migration `livraria09`:** tabela `bookstore_buyer_entities`, `store_name` e `logo_path` em `bookstore_settings`, e a entidade da pessoa em vendas, check-ins, pontos e vouchers. Testada em Postgres 16 (subir, descer, subir).
- **Testes:** `tests/test_livraria_entidades_v1.py`, com duas pessoas de entidades diferentes com o mesmo número. Percurso num browser com Postgres 16, em 1366, 820 e 390 px. O logótipo impresso no comprovativo não foi visto em papel.
- **Produção (29/12):** PR 1188, `5312777a`. Backup do deploy: `appgenesis-prod-pre-5312777a-20261229-153348.sql.gz`. A migration não obteve o bloqueio de `entity_members` com o web ligado (ligações do web em «idle in transaction»); repetiu-se com o web parado 18 segundos.
- **Dados em produção:** backup `appgenesis-prod-pre-mudanca-livraria-20261229-153545.sql.gz`; o script correu primeiro em simulação.

  | | 1001 antes | 1000 depois |
  |---|---|---|
  | Livros, listas, formas de pagamento | 260, 55, 4 | 260, 55, 4 |
  | Compras e linhas | 11 e 148 | 11 e 148 |
  | Movimentos de stock | 161 | 148 (só compras) |
  | Livros em stock | 286 | 295 |
  | Vendas, linhas, pagamentos (de teste, apagadas) | 8, 11, 12 | 0 |
  | Caixas, movimentos, check-ins, pontos (de teste, apagados) | 3, 1, 3, 1 | 0 |

  O módulo ficou ativo na 1000 e inativo na 1001. A 1001 não tem linhas da Livraria.
- **Validação:** na 1000, com a conta IT Deixa Estar Service, os cinco menus abrem e a caixa está por abrir. Na 1001, as contas verificadas no servidor recebem 403 nos cinco ecrãs, e a app mostra os pontos da loja da 1000.
- **Riscos:** voltar atrás é repor o backup da mudança. Os menus de módulos inativos deixam também de aparecer na lista de Definições e nos tickets das entidades que não são a Owner (`drop_inactive_module_rows_v1`, PR seguinte ao 1189).
- **Spec:** `docs/specs/livraria-entidades-v1.md`. **Adam:** sem capacidades novas (`docs/adam/COVERAGE.md`).

### 2026-12-29: uma livraria por entidade

- **Etapa:** os interruptores de Processos adicionais passam a ser só da Owner, pedem confirmação ao desligar e recusam desligar a Livraria com a caixa aberta. Ligar a Livraria termina a ligação à loja de outra entidade.
- **Dados:** sem migration. As 17 tabelas da Livraria foram verificadas em produção: tudo pertence à entidade Nº 1000.
- **Testes:** `tests/test_livraria_duas_lojas_v1.py` (duas lojas ativas) e a suíte do CI: 2628 passed, 13 skipped.
- **Validação:** por fazer em produção: ligar na 1001, abrir os cinco menus e confirmar o catálogo vazio.
- **Riscos:** ao ligar na 1001, as pessoas dela deixam de comprar na loja da 1000. Voltar a ligá-las faz-se em Caixa → Definições, na 1000, com a loja da 1001 desligada.
- **Spec:** `docs/specs/livraria-entidades-v1.md`. **Adam:** sem capacidades novas.

### 2026-12-29: Livraria da entidade 1000, categorias, função de vendas e teste

- **Etapa:** o nome de uma categoria fica só com a primeira letra maiúscula, ao criar, editar ou importar (`save_item`). Sem migration.
- **Produção, #1204:** `7d9dbe95`; backup antes: `appgenesis-prod-pre-merge-1204-20261229-204541.sql.gz`. A Livraria continua ativa só na 1000.
- **Produção, acesso:** perfil «Livraria: vendas» (Ponto de venda, Exibir e Criar) e função «Vendedor da Livraria», criados pelo ecrã na 1000, só para a Owner e sem pessoas. Backup antes: `appgenesis-prod-pre-funcao-venda-1000-20261229-205134.sql.gz`.
- **Produção, teste de venda:** abrir caixa, duas vendas, anular e fechar, pelo ecrã. Depois apagaram-se só esses registos, com autorização: vendas 2 para 0, linhas 2 para 0, pagamentos 3 para 0, caixas 1 para 0, movimentos de caixa 2 para 0 e movimentos de stock 152 para 148. Livros (260), compras (11) e exemplares (295) iguais. Backup antes: `appgenesis-prod-pre-apagar-teste-1000-20261229-205850.sql.gz`.
- **Produção, categorias:** #1205, `ff1e4b05`; «BÍBLIA» e «LIVRO» da 1000 voltaram a guardar-se e ficaram «Bíblia» e «Livro». Backup antes: `appgenesis-prod-pre-merge-1205-20261229-211853.sql.gz`.
- **Autores e editoras:** maiúscula em cada nome (`proper_name`), na mesma gravação. Em produção com #1206, `bf6119d8`: dos 45 autores e 7 editoras da 1000 mudaram 48 nomes, sem criar, apagar nem desligar nenhum livro. Backup antes: `appgenesis-prod-pre-merge-1206-20261229-214409.sql.gz`.
- **Spec:** `docs/specs/livraria-pos-v1.md`. **Adam:** sem capacidades novas.

### 2026-12-29: login em vidro sobre o universo

- **Etapa:** fundo do universo e cartão em vidro no login, na escolha da entidade, na recuperação da palavra-passe, no registo, no modo administrador e no convite (`static/css/login.css`). Saem os textos de exemplo do login e do pedido de nova palavra-passe. Sem migration.
- **Validação:** dez ecrãs a 1280 px e sete a 390 px, com os templates reais, sem transbordo nem erros na consola.
- **Convite:** passa a carregar `login.css`; `user_invite_accept.css` fica só com o que acrescenta.
- **Guia:** `docs/ui-style-guide.md`. **Adam:** sem alteração.

## 2026-12-30 — Perfil de autorização com Módulo

- **Etapa:** campo Módulo no perfil de autorização (lista de `app_modules`, A-Z). Perfil com módulo só aparece e dá acesso na entidade que tem esse processo ativo; inativo fica atribuído, mas oculto. Spec: `docs/specs/perfil-modulo-v1.md`.
- **Ativação:** só o Owner com a entidade 1000 como contexto liga e desliga processos adicionais (`pode_gerir_modulos_v1`).
- **Sem migration.** **Adam:** pendente (perfis passam a ter `module_key`).
- **Validação:** testes focados de perfis, módulos e entidades (76 passed) e `tests/test_perfil_modulo_v1.py` (5 passed). Falta CI e validação em produção.

## 2026-12-30 — Eliminar ausências ativas na app

- **Etapa:** opção "Na app, permitir eliminar registos ativos até a data passar" em Registos vencidos (`expiry_delete_active`). Substitui a regra da PR #1228, que dependia da ligação à Escala e por isso não valia na entidade 1000. Spec: `docs/specs/registos-vencidos-v1.md`.
- **Migration:** `eliminarvencer01` liga a opção no menu Ausências.
- **Dados em produção (PR #1228):** perfil `ausensias` (entidade 1000, Default) de `v2:exibir,editar,criar` para `v2:exibir,editar,criar,eliminar`; 8 perfis antes e depois. Backup antes: `appgenesis-prod-pre-486eefdd-20261230-115554.sql.gz`.
- **Adam:** sem alteração.
- **Validação:** `tests/test_registos_vencidos_v1.py` no CI. Falta o deploy e a validação em produção.

## 2026-12-30 — `alembic check` limpo

- **Causa:** `ProcessRecord` não era importado em `appgenesis/models/__init__.py`, por isso o Alembic dava a tabela `process_records` como sobra e propunha apagá-la. Passa a ser importado.
- **Também:** `entity_menu_fields.label` ganha no modelo o valor por omissão que a tabela já tem; `support_entity_link_events.link_id` passa a BIGINT como a chave que referencia (migration `supportlinkbig01`).
- **Proteção:** o job `browser` do CI corre `alembic check` depois das migrations.
- **Adam:** sem alteração. **Validação:** CI. Falta o deploy.

## 2026-12-30 — App 0.7.0: avisos, foto e Meus dados

- **Avisos no telemóvel:** o APK saía sem a configuração do Firebase (a PR #1194 foi fechada sem o ficheiro estar no `master`). `google-services.json` passa a estar no projeto e o workflow falha se o APK sair sem ela.
- **Foto:** lápis sobre a foto, com Alterar imagem e Remover imagem.
- **Meus dados na app:** `POST /me/form` e `POST /me/data`. A gravação do site saiu de `handlers/personal.py` para `appgenesis/services/personal_profile_save.py`, usada pelos dois. Spec: `docs/specs/api-app-v1.md`.
- **Correção no site:** uma opção de lista com mais de 30 caracteres (ex.: países) ficava cortada ao gravar Meus dados.
- **Adam:** sem alteração (Meus dados continua manual). **Sem migration nova**; o deploy leva a `supportlinkbig01`.
- **Validação:** testes focados no servidor, em contentor descartável, e CI. Falta o deploy e a validação em produção.

## 2026-12-31 — Adam no app (0.9.0)

- **Etapa:** botão do Adam no cabeçalho do app, ao lado do sino, e ecrã de conversa. Usa o motor, as permissões, as confirmações e o histórico do site. Spec: `docs/specs/adam-app-v1.md`.
- **Fonte única:** rótulos, listas e formulários do Adam saíram de `static/js/adam/adam.js` para `forms.py` e `presentation.py`. `/api/adam/form` substitui `/departments`, `/roles` e `/collaborators`.
- **Ativação:** a mesma do site (Administrativo > Adam e perfil com Menu de origem Adam). Sem interruptor à parte.
- **Sem migration nem mudança de dados.**
- **Testes:** `tests/adam/test_forms_v1.py`, `tests/test_mobile_adam_v1.py`, `tests/adam/test_widget_browser.py` e `npm run check`. Falta o deploy, o APK e a validação num telemóvel.

## 2026-12-31 — Microfone no Adam do app (0.10.0)

- **Etapa:** botão que escreve o que a pessoa diz, com o reconhecimento de voz do telemóvel (`expo-speech-recognition`). O texto fica para rever. Spec: `docs/specs/adam-app-v1.md`.
- **Permissão nova no app:** microfone. O servidor não muda e não recebe áudio. O site fica sem microfone.
- **Sem migration, configuração nem deploy.** **Testes:** `npm run check`. Falta a validação num telemóvel.

## 2026-12-31 — O microfone do app segue a opção do site (0.10.1)

- **Etapa:** o Adam do app só mostra o microfone com «Permitir perguntas por voz» ligada na entidade, a mesma opção do site. `/api/mobile/v1/adam/status` passa a enviar `voice`.
- **Sem migration.** **Ordem:** deploy primeiro, APK depois. O APK 0.10.0 ignora a opção e mostra sempre o microfone.
- **Testes:** `tests/test_mobile_adam_v1.py` e `npm run check`. Falta o deploy e a validação num telemóvel.

## 2026-12-31 — Cálculo das permissões sem cópias repetidas

- **Problema:** cada pergunta ao Adam demorava cerca de 5 s em produção, mesmo "Bom dia". Cerca de 90% do cálculo do contexto era `deepcopy`: `_menu_section_by_key_v1` e `_menu_tab_keys_v1` pediam a configuração inteira dos menus mais de 100 vezes por cálculo, e cada leitura memorizada devolve uma cópia.
- **Etapa:** os dois resumos (sessão e abas de cada menu) passam a ser memorizados no pedido (`access_filter.py`). A memória continua a viver só no pedido e a ser esvaziada depois do bloqueio, por isso a releitura das permissões mantém-se.
- **Medição no servidor, só leitura, administrador da 1001:** "Bom dia" 5,7 s para 1,1 s; explicação do acesso 5,9 s para 1,6 s. Comparados 343 valores de 13 pessoas (menus, ações, abas, âmbito e respostas): iguais.
- **Sem migration nem mudança de dados.** **Testes:** `tests/test_request_cache_v1.py`. **Adam:** sem alteração de regras.

## 2026-12-31 — Livraria: Scanner no Catálogo

- **Etapa:** no telemóvel, fotografar a capa e a contracapa preenche o formulário do livro (título, autor, editora, ISBN, código de barras e capa). Nada se grava antes de Guardar. Autor e editora novos são criados com o livro. Depois de Guardar, o Scanner volta aberto para o seguinte.
- **Serviço externo:** Claude Opus 5.6 (Anthropic), com a dependência nova `anthropic`. Sem `ANTHROPIC_API_KEY` no `.env` do servidor, o botão não aparece.
- **Sem migration.**
- **Testes:** `tests/test_livraria_scanner_v1.py`, com o SDK verdadeiro e uma rede de mentira. Falta medir a leitura e o custo com fotografias de livros reais.

## 2026-12-31 — Livraria no app, etapa 1 (API do POS e da caixa)

- **Etapa:** API `/api/mobile/v1/bookstore/pos/` com o mesmo serviço, regras e acesso do site: estado, venda, abrir, movimento e fechar caixa. Spec: `docs/specs/livraria-pos-v1.md` (secção 6.1).
- **Sem migration nem mudança de dados.** Sem ecrã no app ainda (etapa 2).
- **Testes:** `tests/test_mobile_bookstore_pos_v1.py` (sem token e token falso). Falta o teste com acesso, venda e caixa (etapa 5).

## 2026-12-31 — Livraria no app, etapa 2 (ecrã do ponto de venda)

- Âmbito: `appgenesis-mobile/src/app/(app)/pos.tsx`, `src/pos.ts`, `src/api.ts` (tipos e chamadas do POS), `src/ui.tsx` (`Button` com `disabled`), `src/app/(app)/menu.tsx` (menu `livraria_pos` abre `/pos`). Sem migration nem alteração ao servidor.
- Testes: `tests/pos.test.mjs` (8 testes: desconto, total, stock, código, pesquisa, troco, código da tentativa); `npm run check` verde.
- Validação: pendente de CI da PR e de teste no telemóvel com a entidade 1001 (Livraria ativa).
- Riscos: venda sem ligação fica bloqueada; a tentativa reutiliza o `request_id` após falha de ligação.

## 2027-01-01 — Livraria no app, etapa 4 (catálogo, só leitura)

- Âmbito: `appgenesis/routes/mobile_bookstore_catalog.py` (API de leitura), `appgenesis/app.py` (registo), `appgenesis-mobile/src/app/(app)/catalogo.tsx`, `src/api.ts` (`getCatalog`), `src/pos.ts` (`searchBooks` e `bookByCode` genéricos), `src/app/(app)/menu.tsx` (`livraria_catalogo` abre `/catalogo`). Sem migration.
- Testes: `tests/test_mobile_bookstore_catalogo_v1.py` (sem token e token falso, 401); `npm run check` verde (40 testes).
- Validação: pendente de CI da PR e de teste do scanner no telemóvel.
- Riscos: só leitura; a ficha mostra o stock atual do servidor.

## 2027-01-01 — Livraria no app, etapa 3 (caixa)

- Âmbito: `appgenesis/routes/mobile_bookstore_caixa.py` (API da caixa, menu `livraria_caixa`), `appgenesis/app.py` (registo), `appgenesis-mobile/src/app/(app)/caixa.tsx`, `src/caixa.ts` (contas da contagem), `src/api.ts` (tipos e chamadas da caixa), `src/app/(app)/menu.tsx` (`livraria_caixa` abre `/caixa`). Sem migration.
- Testes: `tests/test_mobile_bookstore_caixa_v1.py` (sem token e token falso, 401); `tests/caixa.test.mjs` (4 testes); `npm run check` verde (44 testes).
- Validação: pendente de CI da PR e de teste no telemóvel com a entidade 1000/1001.
- Riscos: fecho de caixa no app grava dinheiro; só com contagem completa. Sem ligação, não se mexe.

## 2027-01-01 — Livraria no app, Scanner de livros

- **Etapa:** o Catálogo do app passa a criar livros por fotografia: capa, contracapa, confirmar, preço e Guardar. Spec: `docs/specs/livraria-pos-v1.md` (secção 6.5).
- **Porquê:** o dono do projeto procurou o Scanner no app e fotografou um livro no ecrã do Check-in, que só lê QR.
- **Âmbito:** `appgenesis/routes/mobile_bookstore_catalog.py` (`/scanner` e `/livros`, com a leitura e a gravação do site), `appgenesis-mobile/src/app/(app)/scanner.tsx`, `catalogo.tsx`, `checkin.tsx` (texto), `src/api.ts`. App 0.11.0. Sem migration.
- **Testes:** `tests/test_mobile_bookstore_scanner_v1.py` e `appgenesis-mobile/tests/api.test.mjs`. Falta medir a leitura com livros reais no telemóvel.
- **Riscos:** exige instalar o APK novo; o antigo continua a funcionar, sem o Scanner.

## 2027-01-01 — Cantina: ponto de venda do Verbo Café

- Âmbito: módulo novo `cantina` (`appgenesis/modules/canteen/`, `appgenesis/routes/canteen/`, `templates/modules/canteen/`, `static/js/modules/canteen/`), menus em `modules/menus.py`, acesso da Livraria generalizado ao módulo do menu (`routes/bookstore/access.py`), caixa aberta impede desligar (`entity_module_toggles.py`). Especificação: `docs/specs/cantina-pos-v1.md`.
- Migration `cantina01`: 13 tabelas novas, nenhuma existente muda. Instalação: `scripts/modules/setup_canteen.py --activate <Nº>`.
- Testes: `tests/test_cantina_*.py`; `tests/test_cantina_pos_browser.py` corre no job `browser` com servidor e base de dados próprios. A folha real foi simulada e importada em memória: 50 artigos, 5 menus, 53 compras, stock igual à soma dos movimentos e segunda importação sem repetidos. O job `browser` corre os testes da Cantina também em Postgres 16, com vendas simultâneas.
- Riscos: depois de importar é preciso um inventário, porque as vendas antigas não entram.
- Produção, #1276: `625e5281`, migration `cantina01`. Backup antes: `appgenesis-prod-pre-625e5281-20270101-085646.sql.gz`.
- Produção, dados: módulo ativo só na entidade Nº 1000. Importação da folha, com backup `appgenesis-prod-pre-importar-cantina-1000-20270101-085823.sql.gz`: artigos e menus 0 para 55, artigos dos menus 0 para 10, compras 0 para 53, linhas 0 para 67, movimentos de stock 0 para 67, vendas 0. A Livraria ficou igual (260 livros, 148 movimentos). Repetir não acrescenta nada.
- Produção, validação: Catálogo, Menus, Compras, Relatórios, Definições e Ponto de venda abertos no browser, sem erros nos registos. Não se abriu caixa nem se vendeu. Acesso: só a função Administrador (Owner). Falta o inventário antes da primeira venda.

## 2027-01-01 — Cantina: nomes uniformes e artigo repetido

- Âmbito: `save_product` e `save_item` da Cantina (`plain_name`; `proper_name` nas marcas). Sem migration.
- Produção, #1278: `c38ed667`. Backup antes: `appgenesis-prod-pre-c38ed667-20270101-100731.sql.gz`.
- Produção, dados da Nº 1000, ainda sem vendas: «Agua» (nº 48) ficou junta com «ÁGUA» (nº 47), com as duas compras e o custo médio refeito. Artigos e menus 55 para 54; compras (53), linhas (67), movimentos (67) e unidades (2336) iguais. Mudaram 36 nomes ou pesos, três deles com o acento corrigido.
- Testes: suíte do CI com 2922 a passar; o saneamento foi ensaiado antes em memória, com a folha real.
- Riscos: voltar a importar a folha cria outra vez a «Agua» da linha repetida. Retirar antes essa linha da folha.

## 2027-01-01 — Cantina: fotografias dos artigos

- Âmbito: no ponto de venda, o cartão sem imagem mostra o nome uma só vez. Sem migration.
- Produção, #1281: `63969a53`. Backup antes: `appgenesis-prod-pre-63969a53-20270101-103934.sql.gz`.
- Produção, dados da Nº 1000: artigos com imagem de 0 para 49, gravados com `store_cover` no volume `app_bookstore_prod`. Origem: pasta `VC_PRODUTOS_Images` da folha; as imagens não entram no Git. Ficam sem imagem só os 5 menus.
- Cada imagem foi comparada com o artigo. Quatro ficheiros eram capturas de ecrã e foram recortados (cinco artigos); em três usou-se a versão limpa que estava na mesma pasta.
- Validação: 48 imagens no ponto de venda, nenhuma falhada (o 49.º artigo está inativo). Suíte do CI com 2922 a passar.

## 2027-01-01 — Livraria: comprovativo por email

- Âmbito: a loja não tem impressora. O comprovativo segue por email para a pessoa da venda, ou para um endereço escrito no fim da venda; reenvia-se na lista de vendas. O fim da venda deixa de repetir valor, forma de pagamento e livros. Imprimir passa a opção em Caixa > Definições, desligada.
- Migration `livraria10` (revê `cantina01`): coluna `bookstore_settings.receipt_printing`, falsa. Não altera dados.
- Testes: `tests/test_livraria_comprovativo_email_v1.py`; 31 verificações em Chrome headless com um servidor de email de teste (envio sozinho, falha, teclado no ecrã, 390 a 1366 px).
- Riscos: a entrega depende do servidor de email configurado (`SMTP_*`). A Cantina continua a imprimir pelo browser.

## Cantina: combos, grupos, produto final e código de barras (2027-01-01)

- PR [#1284](https://github.com/Geniolle/AppVerboBraga/pull/1284), em produção (`13f6529d`).
- Ponto de venda: botão e cor próprios para os combos; os artigos do mesmo grupo ficam num só cartão; a matéria-prima não aparece nem se vende avulsa.
- Catálogo: lista Grupos, campos Grupo e Produto final, código de barras obrigatório nos artigos e bloqueado depois do primeiro movimento.
- Migration `cantina02` (revê `livraria10`): `canteen_products.is_final` e `group_id`, tipo de lista `group` e regra do código obrigatório. Não altera dados.
- Dados em produção (entidade Nº 1000), com backup antes (`appgenesis-prod-pre-cantina-grupos-20270101-120714.sql.gz`): 6 grupos criados, artigos em grupo 0 → 17, matéria-prima 0 → 2 (nº 49 e 50). Artigos e combos 54, movimentos 67 e unidades 2336 iguais, sem diferenças de stock.
- Testes: suíte com 2944 passed, 15 skipped, 2 xfailed; CI `test` e `browser` verdes. Validado no browser em produção, sem gravar: 40 cartões, 6 grupos, 5 combos.
- Riscos: vender e fechar a caixa ainda não foram testados em produção.

## 2027-01-01 — Cantina: check-in e comprovativo por email

- Âmbito: check-in por QR no ponto de venda da Cantina, só para identificar quem compra; comprovativo por email, com o desenho e o envio da Livraria; lista própria de entidades que compram; impressora como opção, desligada. Especificação: `docs/specs/cantina-pos-v1.md`.
- Migration `cantina03` (revê `cantina02`): `bookstore_checkins.shop`, `canteen_settings.checkin_enabled` e `receipt_printing`, `canteen_sales.checkin_id` e a tabela `canteen_buyer_entities`. Os check-ins existentes ficam da Livraria.
- Testes: `tests/test_cantina_checkin_email_v1.py` (também em Postgres no CI) e o percurso completo em `tests/test_cantina_pos_browser.py`.
- Adam: sem alteração. `docs/adam/COVERAGE.md` já diz que o Adam não explica nem opera os ecrãs da Cantina.
- Riscos: a app instalada ainda fala de pontos na confirmação do check-in; o texto muda na próxima versão.

## 2027-01-01 — Livraria: códigos bloqueados, e visto na oferta da Cantina

- PR [#1288](https://github.com/Geniolle/AppVerboBraga/pull/1288) e [#1289](https://github.com/Geniolle/AppVerboBraga/pull/1289), em produção (`897bb5c5`). Sem migration e sem alterar dados.
- Livraria: depois do primeiro movimento, o ISBN e o código de barras já não mudam, no ecrã e no servidor. Um campo vazio ainda se pode preencher uma vez.
- Cantina: em Registar oferta, o motivo escolhido leva um visto verde.
- Testes: suítes com 2950 e 2949 passed; CI `test` e `browser` verdes nos dois. Validado no browser em produção, sem gravar. Backup `appgenesis-prod-pre-897bb5c5-20270101-130246.sql.gz`.
- Riscos: 8 livros continuam sem ISBN nem código de barras.

## 2027-01-01 — Ponto de venda: tocar na foto só põe o artigo na venda

- PR [#1292](https://github.com/Geniolle/AppVerboBraga/pull/1292), em produção (`92331935`). Sem migration e sem alterar dados.
- Na Cantina e na Livraria, tocar outra vez na foto de um artigo que já está na venda não muda a quantidade: mostra um aviso. A quantidade muda em "+" e "−". Ler outra vez o código continua a somar.
- Testes: suíte com 2964 passed; CI `test` e `browser` verdes. Cantina testada em browser; Livraria também, com um teste à parte que não ficou no repositório. Backup `appgenesis-prod-pre-92331935-20270101-174653.sql.gz`.
- Validação em produção: saúde, erros e ficheiros servidos. O toque não foi experimentado no ecrã de produção, porque a sessão do browser estava numa entidade sem acesso aos pontos de venda.

## 2027-01-01 — Mercadorias, etapa 1: módulo, tabelas, menus e acesso

- Âmbito: base do módulo Mercadorias (cabazes e material de uso ou consumo). Três menus que validam módulo, função e entidade, ainda sem operações. Especificação: `docs/specs/mercadorias-v1.md`.
- Migration `mercadorias01` (revê `cantina03`): `supplies_settings`, `supplies_lists`, `supplies_products`, `supplies_documents` e `supplies_movements`. Só cria tabelas novas.
- Um departamento com saídas registadas em Mercadorias não se elimina, no ecrã e no Adam.
- Testes: `tests/test_mercadorias_base_v1.py` (também em Postgres no CI). Comparado o SQL da migration com os modelos: iguais.
- Produção: por instalar. `scripts/modules/setup_supplies.py` só corre na etapa 6, para o módulo não aparecer antes de estar pronto.
- Riscos: nenhum ecrã foi validado no browser; os menus só aparecem depois da instalação.
- Em produção (`13588927`, PR [#1294](https://github.com/Geniolle/AppVerboBraga/pull/1294)). Migration aplicada e `alembic check` sem diferenças. Backup `appgenesis-prod-pre-13588927-20270101-184929.sql.gz`. O módulo continua por instalar.

## 2027-01-01 — Mercadorias, etapa 2: produtos, listas e definições

- Âmbito: ecrã **Produtos**, com produtos (foto, categoria, stock, mínimo), categorias, motivos de saída e dias de aviso da validade. Sem migration.
- O telemóvel reduz a foto antes de a enviar (`static/js/modules/supplies/photo_v1.js`), porque uma fotografia atual passa o limite de 5 MB.
- Testes: `tests/test_mercadorias_produtos_v1.py` (também em Postgres no CI). Ecrãs vistos em computador e telemóvel, com dados de teste, fora de produção.
- Adam: sem alteração. Não explica nem opera estes ecrãs.
- Riscos: a redução da foto não foi testada num telemóvel real.

## 2027-01-01 — Mercadorias, etapa 3: entradas, saídas, inventário e anulação

- Etapa 2 em `master`: PR [#1295](https://github.com/Geniolle/AppVerboBraga/pull/1295), por publicar.
- Âmbito: ecrã **Movimentos**, com os separadores Entradas, Saídas, Inventário e Histórico. Sem migration.
- Só `appgenesis/modules/supplies/stock.py` escreve o stock, sempre com um movimento na mesma transação. O ecrã avisa se o stock deixar de ser a soma dos movimentos.
- Os registos partilham uma só numeração por entidade: entrada 1, saída 2, contagem 3.
- Testes: `tests/test_mercadorias_movimentos_v1.py`, com saídas ao mesmo tempo em Postgres no CI. Ecrãs vistos em computador e telemóvel, com dados de teste, fora de produção.
- Adam: sem alteração. Não explica nem opera estes ecrãs.

## 2027-01-01 — Mercadorias, etapa 4: relatórios e Excel

- Etapa 3: PR [#1296](https://github.com/Geniolle/AppVerboBraga/pull/1296).
- Âmbito: ecrã **Relatórios**, com Stock atual, Movimentos do período e Falta comprar, todos com Excel. Sem migration.
- Os movimentos contam pela data do registo e sem os anulados. Anular um registo antigo muda, por isso, o relatório desse mês.
- Testes: `tests/test_mercadorias_relatorios_v1.py` (também em Postgres no CI) confirma que os totais são a soma dos movimentos. Ecrãs vistos em computador e telemóvel, com dados de teste, fora de produção.
- Adam: sem alteração.

## 2027-01-01 — Mercadorias, etapa 5: avisos no Home e no sino

- Etapa 4: PR [#1297](https://github.com/Geniolle/AppVerboBraga/pull/1297).
- Âmbito: cartões **Stock abaixo do mínimo** e **Validade dos produtos** no Home e no sino, só para quem tem Editar em Movimentos. Sem migration.
- Calculam-se em cada página e desaparecem quando a situação se resolve. A validade é aproximada: assume que sai primeiro o que expira primeiro.
- Na app Genesis aparecem no Início, sem Abrir, sem contar no sino e sem notificação: a app não tem ecrãs de Mercadorias.
- Testes: `tests/test_mercadorias_avisos_v1.py` (também em Postgres no CI), com a página real do Home.
- Adam: sem alteração.
- Falta a etapa 6: aprovar a lista de produtos, publicar, ativar na entidade 1001, criar os perfis e desativar o menu antigo Stock.

## 2027-01-01 — Mercadorias, etapa 6: produção, ativação na 1001 e dados de teste

- Etapa 5: PR [#1298](https://github.com/Geniolle/AppVerboBraga/pull/1298). Etapas 2 a 5 publicadas em produção (`1a1d58c8`), sem migration. Backup: `appgenesis-prod-pre-1a1d58c8-20270101-211937.sql.gz`.
- Ativação na entidade 1001 com `scripts/modules/setup_supplies.py --activate 1001`. Backup: `appgenesis-prod-pre-ativar-mercadorias-20270101-213035.sql.gz`. Módulos 3 → 4, menus 48 → 51, ativações 4 → 5.
- **Dados de teste, a limpar antes do uso real:** 75 produtos e o histórico da app antiga (402 linhas lidas). Produtos 0 → 75, registos 0 → 107, linhas de movimento 0 → 401, stock final 320, igual ao da app antiga, com os negativos a zero. Backup: `appgenesis-prod-pre-historico-mercadorias-20270101-213514.sql.gz`.
  - A app antiga não indicava origem nem departamento: as entradas ficaram como Compra e as saídas com o Diaconato, com essa nota em cada registo.
  - 5 linhas não entraram: duas com quantidade zero, o par +1 e −1 de Arroz de 04/11/2026 e a linha «Massa espirais , Óleo», que não é um produto.
  - Uma entrada de abertura cobre as saídas que a app antiga aceitou sem stock, e um acerto final repõe os números dela.
- Acesso: perfil e função **Mercadorias (Responsável)**, na configuração da 1001, atribuídos à conta da Livraria.
- Defeitos encontrados a validar no browser e corrigidos no mesmo PR deste registo:
  - Cada gravação demorava cerca de 28 segundos em Mercadorias. O cálculo do acesso não usava a memória do pedido nas gravações. A correção está em `open_menu`, comum à Livraria e à Cantina.
  - Entre 769 e 1240 px de largura, as últimas colunas das listas (Estado, Ações, Stock) ficavam cortadas.
- Por fazer: inventário real, perfis de Compras e Diaconato e desativar o menu antigo Stock.

## 2027-01-02 — Mercadorias, etapa 6: funções e menu Stock

- Backup: `appgenesis-prod-pre-perfis-mercadorias-20270102-061950.sql.gz`.
- **Correção de acesso.** A função Mercadorias (Responsável), criada a 2027-01-01, ficou sem departamento, sem cargo e com perfil de sistema `default`. Uma função assim vale para todos: 99 pessoas da 1001 tinham todas as ações nas Mercadorias. Passou a `super_user`, que só vale para quem a tem atribuída. Pessoas com acesso: 99 → 1. Nesse período só a conta da Livraria registou movimentos.
- Perfis criados: Mercadorias (Consulta), com Exibir nos três menus, e Mercadorias (Registar), com Exibir e Criar em Movimentos.
- Funções criadas: Mercadorias (Compras) e Mercadorias (Diaconato), com os dois perfis e ainda sem pessoas. Como são `super_user`, só o Owner as atribui.
- Menu antigo Stock (`stock`, 0 registos) desativado na 1001, sem apagar a configuração.
- Por fazer: atribuir as funções e fazer o inventário real.

## 2027-01-02 — Mercadorias: função do Diaconato ligada ao departamento

- Backup: `appgenesis-prod-pre-funcao-diaconato-20270102-063100.sql.gz`.
- A função Mercadorias (Diaconato) passou a valer para o departamento Diaconato da 1001, com qualquer cargo. Quem entra ou sai do departamento ganha ou perde o acesso.
- Pessoas com acesso às Mercadorias: 1 → 17 (16 do Diaconato e a conta da Livraria). As 16 veem os três menus e registam entradas e saídas.
- Por fazer: atribuir a função Compras e fazer o inventário real.

## 2027-01-02 — App: campos da lista escolhidos por menu

- Pedido: na lista do Colaborador, no app, mostrar só o nome e o telefone; o email fica no detalhe.
- Opção Aplicativo (Definições > Menu): **Campos na lista do aplicativo**. Guarda os desmarcados em `mobile_app.list_hidden`. A lista do site não muda.
- Sem migration e sem APK novo: o app já usa `in_list`, que vem do servidor.
- Adam: sem alteração.
- Por fazer: depois do deploy, desmarcar o email no menu Colaborador.

## 2027-01-02 — Livraria: Scanner com modelo mais barato

- Âmbito: o Scanner passa de Claude Opus 5.6 para Claude Haiku 5.5 (`book_scan.py`), a pedido do dono do projeto. Sai `fallbacks`, que o Haiku não aceita. Sem migration.
- Comparação: 12 livros do catálogo, com contracapa simulada. Título, autor e ISBN iguais nos dois modelos; custo por livro de 0,018 para 0,0006 dólares; leitura de 1,5 para 2,5 segundos.
- Riscos: falta medir com fotografias reais, com reflexos ou pouca luz. Se ler pior, volta-se atrás mudando `MODEL`.

## 2027-01-02 — App 0.12.0

- Só muda o número da versão. Houve vários APK 0.11.0 com conteúdos diferentes e não se distinguiam pelo número.
- Alterações desde que a 0.11.0 foi definida (`53f4d43a`), já todas no último APK 0.11.0 (`6f31c665`):
  - As fotografias do Scanner cabem no limite de envio.
  - O Scanner procura o livro no site do fornecedor, e a procura arranca sozinha ao escrever o título.
  - Um código lido no Catálogo que não exista abre o Scanner com esse código.
  - Textos do check-in, que também serve o Verbo Café.
- Versões registadas em produção no início de sessão (não mudam ao atualizar a app): 0.11.0 (1), 0.10.1 (2), 0.6.0 (1) e 0.3.0 (1).
- Servidor sem alterações. Adam: sem alteração.
- Por fazer: validar no telemóvel.

## 2027-01-02 — Mercadorias: Scanner na app Genesis

- **Acesso na 1001:** o Diaconato passou a só consultar (Exibir nos três menus). Backup: `appgenesis-prod-pre-diaconato-consulta-20270102-064445.sql.gz`. Pessoas que registam: 17 → 1. Só a pessoa responsável regista.
- Scanner de mercadorias na app (versão 0.13.0): entrada ou saída, fotografias dos produtos, lista para corrigir e confirmar. Regras: `docs/specs/mercadorias-v1.md`, secção 11.
- Migration `mercadorias02`: três colunas em `supplies_settings` com os valores iniciais, editáveis em Produtos > Definições.
- Adam: sem mudança, continua a não explicar nem operar as Mercadorias (`docs/adam/COVERAGE.md`).
- Testes: `tests/test_mercadorias_scanner_v1.py` e `appgenesis-mobile/tests/supplies.test.mjs`.
- Por fazer: experimentar num telemóvel com produtos reais, atribuir a função à pessoa responsável e fazer o inventário real.

## 2027-01-02 — Mercadorias: Scanner em produção

- PR [#1306](https://github.com/Geniolle/AppVerboBraga/pull/1306), deploy `1fe0a115`, migration `mercadorias02`. Backup: `appgenesis-prod-pre-1fe0a115-20270102-084149.sql.gz`.
- Menu Movimentos das Mercadorias ligado à app. Valores iniciais na 1001: Doação, Cabaz e Diaconato. Backup: `appgenesis-prod-pre-scanner-app-20270102-084349.sql.gz`.
- Leitura real com uma imagem desenhada (3 açúcar, 2 arroz, 1 fermento): tudo certo em 4,4 segundos, com 4005 tokens lidos e 285 escritos. Falta medir com fotografias reais.
- API validada com a base de dados de produção: pedido repetido grava uma vez, saída sem stock é recusada. Ficaram dois registos de teste, Entrada 113 e Saída 114, com a nota «TESTE Scanner». O stock do Açúcar voltou a 5.
- Por fazer: instalar a app 0.13.0 e experimentar com produtos reais, atribuir a função à pessoa responsável e fazer o inventário real.

## 2027-01-02 — Mercadorias: pessoa responsável na 1001

- Função Mercadorias (Responsável) atribuída ao ID 99 da 1001, a conta do Diaconato. Backup: `appgenesis-prod-pre-responsavel-mercadorias-20270102-090527.sql.gz`.
- Pessoas com acesso às Mercadorias: 17 → 18. Registam: 1 → 2 (IDs 97 e 99).
- O ID 99 está pendente e sem palavra-passe: só entra depois de concluir o convite.

## 2027-01-02 — Adam: preencher um registo por conversa (site)

- Opção nova por entidade em Administrativo → Adam, desligada por defeito. O Adam pergunta os campos obrigatórios e os de Sim/Não e abre o formulário de criação já preenchido. Só o Guardar da pessoa grava.
- Vale para todos os processos de lista onde a pessoa pode criar registos. Usa os campos, opções, condições e validações oficiais (`mobile_forms`). Regras: `docs/adam/README.md`.
- Sem migration e sem mudança de dados. No app, o pedido continua a receber os passos do menu; a versão do app é a etapa seguinte.
- Testes: `tests/adam/test_record_fill_v1.py` e, com a página real no CI, `tests/adam/test_record_fill_browser.py`.
- PR [#1320](https://github.com/Geniolle/AppVerboBraga/pull/1320), deploy `3a84a5d5`. Backup: `appgenesis-prod-pre-3a84a5d5-20270102-122352.sql.gz`.
- **Opção ligada na 1001:** `fill_records` passou de ausente a `true` na linha `adam`/`settings`; as outras quatro opções ficaram iguais e nenhuma outra entidade a tem. Gravado por script, sem entrada no histórico do Adam. Backup: `appgenesis-prod-pre-adam-registos-1001-20270102-122541.sql.gz`.
- Validado em produção, sem gravar: conversa completa do Reporte Infantil com as permissões reais dos IDs 2, 4 e 9 (1,1 a 1,7 segundos por resposta) e formulário de Ausências a abrir preenchido no browser, com valores de teste. A Resolução do incidente só é perguntada ao ID 2, porque o Objeto do perfil dos colaboradores não a inclui.
- Por fazer: um colaborador do Crianças fazer o percurso completo no ecrã, e a versão do app.

## 2027-01-02 — Cantina: faturas enviadas e lidas, no site e na app

- Âmbito: separador Faturas em Compras e stock (PR 1312) e os mesmos ecrãs na app 0.14.0. Envia-se até 5 fotografias ou um PDF, o serviço Claude lê, a pessoa revê e regista. Nada entra no stock antes de guardar.
- Migration `cantina04`, aditiva: `canteen_invoices`, `canteen_invoice_files` e `canteen_invoice_aliases`. A API da app não tem migration.
- Testes: suíte completa com 3168 passed, 16 skipped, 2 xfailed; envio, revisão e registo num browser, no site e na versão web da app.
- Produção, site: publicado em 2027-01-02 (`b7bc5140`), com backup antes, `healthy` e `alembic check` sem diferenças. 53 compras antes e depois. Leitura real de um talão e de uma fatura de armazém inventados, sem gravar: as linhas somam o total ao cêntimo.
- Produção, API da app: PR 1314, publicado em 2027-01-02 (`89ab0100`), com backup `appgenesis-prod-pre-89ab0100-20270102-104354` antes, `healthy` e `alembic check` sem diferenças. APK 0.14.0 da execução 53284585956.
- Adam: sem capacidades novas; `docs/adam/COVERAGE.md` atualizado.
- Riscos: falta ler faturas reais, com papel amarrotado ou pouca luz, e experimentar a câmara, a galeria e o PDF num telemóvel.

## 2027-01-02 — Livraria: a loja passa da entidade 1000 para a 1001

Só dados em produção, sem código nem deploy, a pedido do dono do projeto.

- **Departamento:** Verbo Shop criado na 1001, com o cargo Assistente de livraria («Só no mesmo departamento»), no campo Cargo que já existia. Departamentos da 1001: 5 para 6. Backups: `appgenesis-prod-pre-departamento-verboshop-20270102-101352.sql.gz` e `appgenesis-prod-pre-cargo-verboshop-20270102-102159.sql.gz`.
- **Acesso:** perfil e função **Livraria (Assistente)** na 1001: Ponto de venda, Exibir e Criar. A função vale para o departamento Verbo Shop, com qualquer cargo. Perfis 30 para 31, funções 19 para 20. Backup: `appgenesis-prod-pre-funcao-assistente-livraria-20270102-104259.sql.gz`.
- **Loja:** backup `appgenesis-prod-pre-loja-para-1001-20270102-110201.sql.gz`; correu primeiro em simulação.

  | | 1000 antes | 1001 depois |
  |---|---|---|
  | Livros, listas, formas de pagamento | 260, 55, 4 | 260, 55, 4 |
  | Compras e linhas | 11 e 148 | 11 e 148 |
  | Movimentos de stock e livros em stock | 149 e 294 | 149 e 294 |
  | Vendas e caixas | 1 e 2 | 1 e 2 |

  Na 1001 apagaram-se duas caixas vazias e as quatro formas de pagamento criadas por omissão. O módulo ficou ativo na 1001 e inativo na 1000.
- **Script:** `move_bookstore_entity.py` não serviu, porque só muda para a Owner, apaga as vendas e levaria os check-ins da Cantina. Usou-se uma versão pontual, que mantém as vendas e deixa na 1000 os check-ins da Cantina.
- **Consequência:** uma loja fora da Owner só vende com check-in a pessoas da própria entidade.
- **Voltar atrás:** repor o backup da loja.

## 2027-01-02 — Convite aceite não deixava voltar a entrar

- Causa: o login lê a conta da entidade (`entity_users`), mas aceitar o convite só gravava a palavra-passe e o estado na conta global (`users`). A primeira sessão abria; depois de sair, "Credenciais inválidas".
- O registo (`/signup`) tinha a mesma falha na palavra-passe. Mudar o Estado no ecrã de utilizadores também não chegava à conta da entidade.
- Correção: `activate_entity_account` e `mirror_account_status` em `appgenesis/services/entity_scoped_sync.py`. A palavra-passe fica só na entidade do convite. Convite de entidade inativa é recusado.
- Testes: `tests/test_conta_ativa_na_entidade_v1.py` (falhavam antes da correção).
- Produção: PR 1313, `a05638c4`, sem migration. Backup `appgenesis-prod-pre-a05638c4-20270102-111731.sql.gz`. Saudável, sem tracebacks.
- Dados: só o ID 99 da 1001 estava ativo na conta global e pendente na entidade. Ativado com a palavra-passe que a pessoa já tinha definido. Logins ativos na 1001: 76 → 77; pendentes: 1 → 0. Falta a pessoa confirmar que volta a entrar.

## 2027-01-02 — Mercadorias visível na 1001

- Causa: o módulo `mercadorias` da 1001 estava `inactive` (alterado às 10:06 UTC, autor não confirmado) e os três menus `mercadorias_*` existiam só na entidade 1000.
- Ação (produção, com backup `appgenesis-prod-pre-mercadorias-1001-20270102-114002.sql.gz`, numa transação):
  - `entity_module_entitlements` (1001, mercadorias): `inactive` → `active`. Contagem: 1 linha alterada.
  - `sidebar_menu_settings`: 3 linhas copiadas da 1000 para a 1001 (`mercadorias_movimentos`, `mercadorias_produtos`, `mercadorias_relatorios`). Contagem na 1001: 0 → 3.
- Verificação: a conta 99 vê Mercadorias > Movimentos na API móvel com criar, editar, eliminar e exibir. Produtos e Relatórios não estão ligados ao app (igual à 1000). Sem tracebacks.

## 2027-01-02 — Livraria: esgotados e livros sem preço no ponto de venda

- **PR 1319** (`9cfb460e`), publicado às 11:51 UTC, sem migration. O ponto de venda mostra todos os livros ativos; os esgotados e os que não têm preço ficam no fim e não se vendem.
- **Dados em produção, 1001:** ativados os 114 livros sem preço e sem stock. Ativos 146 para 260, inativos 114 para 0, stock 294 sem mudança. A folha de origem não tem preço para nenhum deles.
- **Caixa:** fechada a n.º 2, que veio da 1000, com 0,00 € esperado e contado. Backup: `appgenesis-prod-pre-fecho-caixa-livraria-20270102-112045.sql.gz`.
- **Backup:** `appgenesis-prod-pre-9cfb460e-20270102-115119.sql.gz`, antes do deploy e da ativação.
- **Correção a seguir:** sem a etiqueta do preço, o título ficava em cima da estante. A etiqueta passa a guardar o lugar, invisível.
- **Testes:** CI `test` e `browser` verdes. Em produção, confirmados no ecrã e no servidor os livros que o ponto de venda recebe.
- **App:** o texto «sem preço» só aparece numa versão nova; até lá mostra 0,00 €.
