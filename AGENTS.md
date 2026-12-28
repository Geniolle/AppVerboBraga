# AGENTS.md - Regras Locais do Projeto AppGenesis

Estas regras são obrigatórias para qualquer alteração no projeto AppGenesis.

## 0) Base de conhecimento (ler primeiro)

Resumo do projeto e de onde ele corre. Manter esta secção atualizada sempre que mudar servidor, domínio, stack ou estrutura. Os detalhes de operação ficam em `docs/operations/production-deploy.md`.

### 0.1 O que é

- **AppGenesis** (repositório `Geniolle/AppVerboBraga`, branch `master`): SaaS modular para igrejas, multi-entidade (cada igreja é uma entidade, identificada pelo **Nº da entidade**, `entity_number`; o `id` é interno).
- **Site público** `https://verbodavidabraga.pt`: landing da Igreja Verbo da Vida Braga, departamentos (`/departamentos/<slug>`), Verbo Shop, dízimos e agenda (`/api/eventos-agenda`).
- **Painel** (`/login` e depois `/users/new?menu=...`): Meus dados, Agenda, processos dinâmicos configuráveis (formulários e listas definidos em Administrativo > Menu), Administrativo (entidades, utilizadores, perfis de autorização, dados da empresa), Definições (sessões, menus, departamentos).
- **Módulos pagos** por entidade: `app_modules` + `entity_module_entitlements` (ver secção 9 e `docs/module-access.md`). Código em `appgenesis/modules/` (`core/`, `treasury/`).

### 0.2 Stack e estrutura

- Python 3.12, FastAPI, SQLAlchemy 2, Alembic (`migrations/`), Jinja2 (`templates/`), PostgreSQL 16, JavaScript sem framework (`static/js/new_user/*.js` carregados por ordem + `static/js/modules/`), CSS em `static/css/new_user/` (a ordem importa).
- Entrypoint: `appgenesis.web_app:app` (`uvicorn appgenesis.web_app:app`); fábrica em `appgenesis/app.py`.
- Código: `appgenesis/` (`config/`, `db/`, `models/`, `routes/`, `services/`, `repositories/`, `domains/`, `admin_subprocesses/`, `process_settings/`, `modules/`, `web/`, `i18n/`). Scripts em `scripts/` (ver `docs/operations/scripts-runbook.md`). Testes em `tests/`.
- Configuração por variáveis de ambiente (`appgenesis/config/settings.py`): `DATABASE_URL`, `APP_SECRET_KEY`, `ADMIN_LOGIN_EMAIL`/`ADMIN_LOGIN_PASSWORD`, WhatsApp, OAuth. **Nunca usar o `.env` local**: aponta para uma BD remota (Neon). Para testar localmente, usar uma BD local descartável.
- Assets versionados por `ASSET_VERSION` (`appgenesis/services/static_assets.py`, hora de arranque do servidor).

### 0.3 Ambientes

| Ambiente | Onde | Como correr |
|---|---|---|
| Local (dev) | PC, `docker compose up -d --build` | `docker compose exec web ...` (secção 2) |
| CI | GitHub Actions (`.github/workflows/ci.yml`): job `test` (pytest sem Selenium, pyflakes, `node --check`) e job `browser` (Postgres vazio, `scripts/ci_seed_browser.py`, Chrome headless) | automático em cada PR; no `master`, `test` após o merge e os dois uma vez por dia. PR só de documentação ou do app salta os testes do site (`scripts/ci_scope.py`) |
| Staging (testes) | servidor **Genesys**, `https://staging.verbodavidabraga.pt`, clone `/opt/appgenesis/staging`, BD própria sem dados pessoais | `sudo docker compose -p appgenesis-staging -f docker-compose.staging.yml ...` |
| Produção | servidor **Genesys** (abaixo) | `sudo docker compose -f docker-compose.prod.yml ...` |

**Estado da produção (indicado pelo dono do projeto em 2026-12-23):** a produção ainda está em fase de testes. Não há entidades ativas e todas as entidades e dados são fictícios. Os testes por perfil (administrador, líder, colaborador) fazem-se diretamente em produção, com contas próprias para isso; credenciais só em variáveis do ambiente da sessão, nunca no Git nem no chat. Quando a primeira entidade real for ativada, atualizar esta nota e rever ou desativar essas contas.

**Contas de teste nas sessões de nuvem do Claude Code:**

- Existem no ambiente de nuvem `AppVerboBraga` (escolhê-lo ao criar a conversa, não o `Default`), nas variáveis `APPGENESIS_URL`, `APPGENESIS_{ADMIN,LIDER,COLABORADOR}_EMAIL` e `APPGENESIS_{ADMIN,LIDER,COLABORADOR}_PASSWORD`. As três contas são da entidade 1001.
- Ler os valores só em tempo de execução. Nunca os mostrar em comandos, scripts, capturas, Git ou chat; verificar apenas se existem.
- Por omissão, só leitura: login, navegação e logout. Criar, alterar ou eliminar dados exige autorização do utilizador para esse teste; no fim, eliminar os registos criados.
- Se um login falhar, no máximo duas tentativas e nunca usar a recuperação de palavra-passe.
- Se faltarem variáveis, pedir ao utilizador que abra a conversa nesse ambiente; nunca pedir palavras-passe no chat.

Fluxo de qualquer alteração: testar em staging → merge → deploy em produção → validar em produção. Detalhe em `docs/operations/production-deploy.md` (secção "Ambiente de testes").

### 0.4 Servidores (qual aceder)

**Produção do AppGenesis = só o servidor Genesys.** O domínio `verbodavidabraga.pt` (e `www`) aponta para ele.

| Campo | Valor |
|---|---|
| Nome na Oracle | `Genesys` (hostname `genesys`), Oracle Cloud, região `uk-london-1` (UK South, London), VM.Standard.A1.Flex, Ubuntu 24.04 |
| IP público | `141.147.76.187` |
| SSH | `ssh -i Servidor/ssh-Genesys-chavekey-2026-11-12.key -o IdentitiesOnly=yes ubuntu@141.147.76.187` (utilizador `ubuntu`; `opc` é recusado) |
| Chave | `Servidor/ssh-Genesys-chavekey-2026-11-12.key` no repositório local: **nunca commitar nem copiar para fora**. A outra chave da pasta (`ssh-rsa-Genesys-key-...`) não é a de login |
| App | `/opt/appgenesis/app` (clone do `master`), compose `docker-compose.prod.yml` |
| Contentores | `appverbobraga-web-prod` (porta 8000, `GET /health`) e `appverbobraga-db-prod` (Postgres 16, BD `app_igreja`, utilizador `appgenesis`). Docker só com `sudo` |
| Volumes | `app_pg_data_prod` (BD), `app_entities_prod`, `app_profile_photos_prod`, `app_agenda_prod`, `app_bookstore_prod` (uploads, capas da Livraria e `eventos.json`). Os estáticos do código vêm da imagem |
| Backups | `~/backups/`: `appgenesis-prod-pre-*` (manuais, antes de cada deploy) e `appgenesis-prod-diario-*` (automáticos às 03:00 de Lisboa, últimos 30) |

**Não confundir:**

- `instance-20261013-1004` (`140.238.123.30`, E2.1.Micro Always Free) está na mesma conta Oracle mas **não é do AppGenesis** (é de outro projeto do workspace, provavelmente Tesouraria-SOMA). Nunca fazer deploy do AppGenesis lá.
- IPs antigos **desativados, não usar**: `132.226.134.7` (utilizador `opc`, AppExtrato) e `145.241.202.16`.

### 0.5 Recursos na Oracle Cloud (conta `Geniolle`, região `uk-london-1`)

Bucket privado `appgenesis-backups` (cópia externa dos backups) e alerta por email quando o backup diário falha. O servidor autentica-se como instância: não há chaves da Oracle no servidor. Detalhe (bucket, policy, tópico, CLI) em `docs/operations/production-deploy.md`.

### 0.6 Operação (resumo)

- **Deploy**: backup da BD, `git pull --ff-only` em `/opt/appgenesis/app`, `sudo docker compose -f docker-compose.prod.yml build web` e `up -d web`; depois confirmar `GET /health` 200, login 200, contentor `healthy` e logs sem erros. Detalhe em `docs/operations/production-deploy.md`.
- **Backup diário**: timer systemd `appgenesis-backup-diario.timer` corre `scripts/operations/prod_daily_backup.sh` (local + bucket); se falhar, `appgenesis-backup-alerta.service` envia email.
- **Dados em produção**: alterações pontuais só com backup antes e registo no PR/roadmap. Seeds só com estrutura, nunca dados pessoais. Nunca imprimir passwords.

### 0.7 Mapa da documentação

| Documento | Estado | Para quê |
|---|---|---|
| `AGENTS.md` | atual | regras do projeto (este ficheiro) |
| `README.md` | atual | estrutura e arranque local |
| `docs/operations/production-deploy.md` | atual | servidor, deploy, backups, alertas, certificados |
| `docs/operations/scripts-runbook.md` | atual | scripts operacionais |
| `docs/refactor-roadmap.md` | atual | etapas de refatoração e registo de execução |
| `docs/documentacao-tecnica-plano-refatoracao.md`, `docs/architecture-guidelines.md`, `docs/refactoring/` | atual / histórico | arquitetura e histórico das refatorações |
| `docs/specs/` (índice na secção 13), `docs/features/`, `docs/module-access.md`, `docs/ui-style-guide.md`, `docs/WEBSITE_MODERNIZACAO_2026.md` | atual | especificações e padrões de UI |
| `gsd/` | histórico (até 2026-07) | planeamento GSD: estado, decisões, ADRs, tarefas |
| `AGENT_HANDOFF.md` | histórico (até 2026-07) | notas de passagem entre sessões |
| `PLAN-SANITY.md` | histórico (2026-08) | missão de preparação de produção e landing |

## 1) Objetivo do projeto

O AppGenesis é uma aplicação SaaS modular para igrejas, que cresce por módulos ativáveis por entidade (Núcleo, Tesouraria, Eventos, Escalas, Cursos, Relatórios avançados). Funcionalidade comercial nova é um módulo, não uma página solta.

## 2) Docker-first

Este projeto usa Docker.

Sempre que a tarefa envolver banco de dados, Alembic, migrations, validação de models ou execução da aplicação, usar o container `web`.

Comandos corretos:

```bash
docker compose exec web python -m alembic current
docker compose exec web python -m alembic heads
docker compose exec web python -m alembic check
docker compose exec web python -m alembic upgrade head
```

Evitar executar Alembic no ambiente local `.venv` quando o banco real usado pela aplicação estiver no Docker.

## 3) Codificação de texto

Ficheiros de código, templates, documentação e configuração ficam em UTF-8. Nunca deixar mojibake no produto final: escrever `Configuração` e `Não`, nunca `ConfiguraÃ§Ã£o` e `NÃ£o`.

## 4) PowerShell

No PowerShell, comentários são feitos com `#`, nunca com `//`.

## 5) Validação obrigatória contra mojibake

Depois de alterar ficheiros `.py`, `.html`, `.js`, `.css` ou `.md`, procurar `Ã`, `Â`, `�` e `??` dentro de texto (em JavaScript o operador `??` é válido). A entrega não se conclui com texto corrompido visível na UI.

## 6) Estrutura por blocos

Dividir o código em blocos de processo, cada um com título numerado `(1) DESCRIÇÃO DO BLOCO` entre duas linhas de `#` (Python, PowerShell) ou de `//` (JavaScript).

## 7) Arquitetura modular

As tabelas principais da nova arquitetura modular são:

- `app_modules`
- `sidebar_menu_items`
- `entity_module_entitlements`

Regra:

- Módulos core aparecem por padrão.
- Módulos pagos só aparecem se a entidade tiver `entity_module_entitlements.status = active`.

Exemplo:

```text
module_key = tesouraria
status = active
```

Se o módulo estiver `inactive`, ele não deve aparecer no menu e não deve permitir acesso direto por URL.

## 8) Menu lateral

Não criar menus fixos no HTML. O menu evolui para ser gerado a partir das tabelas da secção 7; `sidebar_menu_settings` é compatibilidade temporária.

## 9) Segurança de módulos pagos

Não confiar no frontend para esconder módulos. Toda rota de módulo pago valida o acesso no backend (`require_module_access(session, entity_id, "tesouraria")`) e responde 403 sem acesso ativo.

## 10) Migrations

Não criar alterações estruturais no banco sem migration Alembic.

Qualquer nova tabela, coluna, índice ou constraint deve passar por migration.

Após criar ou alterar models, validar:

```bash
docker compose exec web python -m alembic check
```

Resultado esperado:

```text
No new upgrade operations detected.
```

## 11) Regras para datas

Quando houver lógica Google Apps Script relacionada ao projeto AppGenesis, formatar datas com:

```javascript
const dataFormatada = Utilities.formatDate(new Date(dataTexto), "GMT+1", "dd/MM/yyyy");
```

## 12) Regra final

Antes de concluir qualquer alteração, validar:

- aplicação sobe no Docker;
- logs sem traceback;
- texto sem mojibake;
- migrations sincronizadas;
- menu não quebrou;
- módulos pagos continuam protegidos.

## 13) Regras de ecrã e de domínio (ler antes de mexer na área)

| Se vai mexer em | Ler |
|---|---|
| Listas, formulários, abas configuráveis, Guardar/Cancelar, criação, ativos/inativos, diálogos | `docs/specs/ui-listas-e-formularios.md` |
| Subprocessos administrativos, abas do backend, Sessões do sidebar | `docs/specs/subprocessos-admin.md` |
| Campos do tipo Lista, campos dinâmicos, `auto_fill` | `docs/specs/campos-lista-e-campos-dinamicos.md` |
| Escolher uma pessoa ou uma função do departamento num registo | `docs/specs/pessoas-do-departamento-v1.md` |
| Mostrar a cada pessoa só os registos que lhe estão atribuídos e deixá-la responder | `docs/specs/minhas-escalas-v1.md` |
| Gravar registos de processo (site e app) | `docs/specs/gravacao-registos-v1.md` |
| Permissões, funções, perfis de autorização | `docs/specs/acesso-por-funcoes.md` |
| Meus dados (abas e campos) | `docs/specs/meus-dados-abas-configuraveis.md` |

## 14) Regras que valem sempre na UI

- **Guardar** antes de **Cancelar**, à esquerda, mesmo tamanho. Cancelar usa só `data-appgenesis-cancel="1"` (`appgenesis_cancel_controller_v1.js`).
- Ativos e inativos em cards separados; eliminar só nos inativos, validado também no backend.
- Editar uma linha abre o formulário por baixo dela.
- Sem `alert()`; usar o diálogo do sistema.
- Listas (`<select>`) em ordem A-Z, aplicada no browser.
- Reutilizar componentes existentes; sem HTML, CSS ou JS específico por processo.
- Cada ajuste relevante em função JavaScript existente de listas configuráveis cria uma nova função com sufixo sequencial (`...V2`, `...V3`).
- Não editar cache busters à mão (`?v={{ asset_version }}`); validar JS com `node --check`.
- Botão novo criado em JS ou HTML usa a classe de botão neutro do projeto (fundo claro, texto `#334155`). Nunca fica azul escuro ao clicar, focar ou passar o rato: definir `:hover`, `:focus-visible` e `:active` na própria classe, como em `.process-simulate-btn-v1`.

## 15) Acesso e multi-entidade

- Todo o acesso passa por função, sem exceções (Owner incluído). Detalhe em `docs/specs/acesso-por-funcoes.md`.
- **Menus da secção Geral são do Owner.** Criam-se na entidade Owner, com visibilidade Default, para aparecerem em todas as entidades do tenant, e o acesso vai na função que todos têm (Dados Básicos). Referência: Agenda, Ausências, Minhas Escalas.
- Entidade identifica-se pelo Nº (`entity_number`); `id` é interno. Toda a consulta respeita a entidade ativa, owner e legado.

## 16) Testes

1. Durante a implementação: `node --check`, `python -m py_compile`, `git diff --check` e só os testes ligados ao que mudou (`pytest -x` a corrigir; no fim o grupo focado sem `-x`).
2. Selenium só quando mudar JavaScript, HTML, navegação, componentes ou layout (funcional sem layout: um viewport desktop; visual: desktop e mobile; quatro breakpoints só no fim de uma refatoração visual ampla).
3. Suíte completa do CI: antes de cada commit, no fim de etapa grande e após mexer em core, navegação, autenticação, permissões ou multi-tenant.
4. Teste preexistente a falhar fora do âmbito: registar nome, erro, ficheiro e motivo; não investigar repetidamente.
5. Não deixar pytest/Selenium presos; não correr em paralelo grupos que partilham BD ou browser. Encerrar só o processo da própria tarefa, e só quando comprovadamente preso.
6. Com tudo verde: reportar e parar. Não alargar o âmbito sem autorização.

## Regra obrigatória: commits, push e Pull Requests

1. Nunca fazer push direto para o `master`.
2. Para cada alteração, criar um ramo a partir do `master` atualizado:
   - `git checkout master && git pull`
   - `git checkout -b <tipo>/<descricao-curta>` (ex.: `fix/hero-padding`, `feat/eventos-carrossel`)
3. Antes de cada commit, correr os testes com o mesmo comando do CI (passo "Run tests" em `.github/workflows/ci.yml`, com todos os `--ignore` dos testes Selenium).
4. Se um teste falhar:
   - se for um bug, corrigir o código;
   - se o comportamento mudou de propósito, atualizar o teste no mesmo commit e explicar porquê na mensagem.
5. Nunca fazer commit nem push com testes a falhar.
6. Fazer push do ramo (`git push -u origin <ramo>`) e abrir um Pull Request para o `master`, com uma descrição do que mudou e porquê.
7. Esperar que o check `CI / test` fique verde no PR. Se falhar, corrigir no mesmo ramo antes de pedir merge.
8. O merge para o `master` só é feito depois do CI passar e com aprovação do utilizador.

## 17) Refatoração por etapas (obrigatório)

Sempre que o trabalho for uma refatoração ou correção em várias partes, seguir este processo sem exceção:

1. Ler antes de alterar: `docs/architecture-guidelines.md`, `docs/refactor-roadmap.md` e a secção "Registo de execução" desse roadmap.
2. Dividir o trabalho em etapas pequenas e reversíveis. Cada etapa deve caber num PR.
3. Para cada etapa, por esta ordem, sem saltar para a seguinte antes de concluir a anterior:
   - alterar só o que a etapa cobre;
   - adicionar ou atualizar testes do que mudou;
   - correr a suíte CI (comando do workflow, sem testes Selenium) e `pyflakes`/`node --check` nos ficheiros alterados;
   - validar no dev (página real, logs sem traceback, sem mojibake);
   - registar o resultado no "Registo de execução" do roadmap (etapa, PR, testes, validação, riscos);
   - abrir PR para `master`, esperar CI verde, fazer merge e só então avançar.
4. Deploy em prd só depois do merge, com backup da BD antes (ver `docs/operations/production-deploy.md`).
5. Não avançar com etapa em aberto, teste vermelho ou validação por fazer. Se uma etapa ficar bloqueada, parar e registar o motivo no roadmap.
6. Não criar documentos novos para o mesmo assunto; atualizar os existentes.
7. Mudanças de dados em produção (SQL pontual) devem ser registadas no PR e no roadmap, com contagem antes e depois.

### Tudo o que for configuração é configurável (sem hardcode)

- Qualquer texto, opção, lista, rótulo, visibilidade ou ordem que o admin possa querer mudar vem da configuração (Definições > Menu ou Administrativo), nunca de texto ou lista fixa no código, HTML ou JS.
- Chaves internas (ex.: `segunda`, `calendario_ativo`) são fixas; rótulos são editáveis. Não se criam opções novas no código para contornar a configuração.
- Se a funcionalidade exigir um valor fixo, parar e perguntar antes de implementar.

## 18) Regras globais com spec própria

### Registos sempre em lista (criar já no padrão)

- Todo o processo novo que guarda registos é criado logo em lista (`process_layout: "list"`), sem esperar que o utilizador peça a correção. Referência visual: menu **Ensaio**.
- O ecrã tem dois cards, **[aba] ativos** (com o botão **+**) e **[aba] inativos**, cada um com pesquisa, tabela de uma linha por registo, colunas dos campos, **Estado**, **Ações** (⋮) e rodapé Mais / Menos. Clicar numa linha abre o conteúdo por baixo dela.
- **Proibido** num processo de registos: card fixo com os campos a "-" e o botão **Editar** no topo (`process_layout: "single"`). Esse layout é só para ecrãs de ficha única (ex.: Meus dados, Empresa).
- `create_sidebar_menu_setting` já cria assim. Scripts e seeds que escrevem `menu_config` têm de manter `process_layout` e `process_list_config`.
- Quem vê, cria ou altera registos decide-se em **funções e perfis de autorização** (ações, Condição, Objeto, Ocultar). Nunca escrever no código nomes de cargos, pessoas ou menus para dar ou tirar acesso. Acesso só do líder do departamento: `docs/specs/condicao-departamento-da-funcao-v1.md`.
- Antes de entregar um ecrã novo, compará-lo com um menu equivalente já existente e corrigir as diferenças. Especificação: `docs/specs/ui-listas-e-formularios.md` ("Regra global para processos dinâmicos listáveis").

### Rodapé de paginação "Mais / Menos"

- Toda tabela ou lista paginada (administrativa, lista de processo ou editor de configuração) usa o rodapé "Mais / Menos": seletor 5/10/20/50 à esquerda, "Mais" e `[ visíveis / total ]` no centro, "Menos" à direita.
- Lista dentro de um card do Home: 3 linhas e "Ver mais (N)" (`see_more`, `docs/specs/home-lider-v1.md`). Um card nunca cresce com a quantidade de dados nem estica os outros.
- Não criar paginação própria (setas, anterior/seguinte, números de página) nem sobrepor o CSS do rodapé por cartão.
- Nunca apagar o conteúdo do rodapé (`innerHTML = ""`); depois de redesenhar linhas, chamar `enhanceProcessShellTables(cartão)`.
- Especificação completa: `docs/specs/rodape-paginacao-mais-menos.md`.

### Ocupação da linha nos formulários de processo

- Todo formulário de edição e a visualização de processo (existentes ou futuros, Meus dados incluído) distribuem os campos pela **Ocupação da linha** da Configuração dos campos: grelha de 12 colunas; Padrão = 3 por linha; Linha N = linha N; cada linha divide a largura pelos campos visíveis dela (2 campos = metade cada).
- Só contam campos visíveis (aba ativa, sem os ocultos por Campos subsequentes). Não fixar `grid-template-columns` de 3 colunas num formulário de processo.
- Implementação única: `relayoutProcessGridV1` (`static/js/new_user/06_dynamic_process_card.js`). Especificação: `docs/specs/ocupacao-da-linha-v1.md`.

### ID do utilizador por entidade

- O ID do utilizador mostrado no ecrã é sempre o da entidade ativa (`entity_users.id`, sequencial por entidade, repete-se entre entidades). `users.id` é só interno e nunca se mostra.
- Usar `current_user.entity_user_id` / `get_entity_user_number` e, em listas, a chave `entity_user_id`. Especificação: `docs/specs/id-utilizador-por-entidade-v1.md`.

### Campos subsequentes com efeito Só leitura

- Cada regra de Campos subsequentes tem **Efeito**: `Mostrar campo` (padrão, mostra/oculta) ou `Só leitura` (o campo continua visível e não se edita). Aba só aceita Mostrar campo.
- Só leitura bloqueia quando a regra se cumpre no valor **gravado** e no valor **atual** do acionador. Para alterar, muda-se o acionador (ex.: Status sai de Concluído) e o campo liberta; voltar ao valor da regra bloqueia de novo e repõe o valor gravado. Registo novo nunca fica bloqueado.
- O servidor mantém sempre o valor gravado de um campo bloqueado (`get_readonly_process_targets_from_rules`). Regras Só leitura nunca ocultam campos nem apagam dados (Limpeza de dados ocultos ignora-as). Especificação: `docs/specs/regra-so-leitura-v1.md`.

### Grupos de campos dentro da aba

- Para dividir uma aba em secções (ex.: Dados pessoais), cria-se em Campos adicionais um item do tipo **Grupo (dentro da aba)** e escolhe-se o **Grupo do campo** na Configuração dos campos (vazio = campo solto). Vale para todos os processos e para Meus dados.
- O formulário mostra uma barra de título com o chevron dos blocos recolhíveis da configuração antes dos campos do grupo, **fechada por defeito** (o utilizador clica no chevron para ver os dados; um campo obrigatório inválido abre o grupo). Recolher só esconde visualmente: os campos continuam no envio, não contam como ocultos e não são apagados pela Limpeza de dados ocultos.
- O Grupo nunca é campo de dados (não entra em `process_visible_fields`, listas de campos nem regras). Implementação única: `applyProcessFieldGroupsV1` (`static/js/new_user/06_dynamic_process_card.js`). Especificação: `docs/specs/grupos-de-campos-v1.md`.

### Multiplicar ligado a um campo de quantidade

- Opcional, na Ocupação = Multiplicar: o número indicado no campo escolhido manda no número de linhas (sem "+"/"−"). Baixar o número com dados nas linhas a mais é recusado; nunca se apaga sem o utilizador limpar. Especificação: `docs/specs/multiplicar-campo-quantidade-v1.md`.

### Exibir na lista vem da Configuração dos campos

- As colunas da lista de um processo tipo lista escolhem-se em cada campo (Configuração dos campos → **Exibir na lista**). Nunca fixar colunas no código nem por script.
- Ordem das colunas = ordem dos campos; Estado é automático. Spec: `docs/specs/exibir-na-lista-v1.md`.

### Contactos é view de Meus dados (uma só fonte)

- A mesma informação não fica em dois lugares. Os dados pessoais de cada pessoa vivem só em Meus dados (`entity_members`: colunas da pessoa + `profile_custom_fields`), editados só pelo próprio utilizador.
- Contactos (menu `membresia`) é view dessas pessoas para o administrador: lista as pessoas da entidade (sem a conta de suporte) e mostra os grupos de Meus dados só para exibição. Não se criam pessoas em Contactos (entram por conta ou convite).
- Só o administrador grava em Contactos, e só os campos do administrador e o Estado (chaves `contactos__*` na pessoa, que Meus dados não mostra nem apaga). Campo do administrador = campo da configuração de Contactos que não existe em Meus dados (nunca lista fixa no código); a chave interna nunca deriva da descrição do campo.
- Implementação: `appgenesis/services/contactos_view.py` (ligado em `process_records_service`). Especificação: `docs/specs/contactos-view-meus-dados-v1.md`.

### Mudar o nome de um menu sincroniza os textos

- Ao gravar um novo nome de menu, os textos visíveis iguais ao nome antigo mudam no mesmo momento: rótulos singular/plural da lista, cabeçalhos com esse nome e nomes dos perfis de autorização com esse menu de origem. Chaves internas (`menu_key`, `__key`, campos) nunca mudam.
- Implementação: `appgenesis/services/process_settings/menu_rename_sync.py`, chamada em `update_sidebar_menu_label`. Especificação: `docs/specs/sincronizar-nome-menu-v1.md`.

### Ícone para ocultar/exibir (recolher/expandir)

- Qualquer pedido de ocultar/exibir, mostrar/esconder ou recolher/expandir uma secção, grupo ou bloco usa **sempre** o chevron dos blocos recolhíveis da configuração (ex.: "Layout do campo" na Configuração dos campos): seta num quadrado com borda (28×28, `border: 1px solid #cbd5e1`, `border-radius: 6px`, cor `#64748b`), à **esquerda** do título.
- Fechado: seta para baixo. Aberto: seta rodada 180° (para cima).
- Reutilizar a classe `process-field-layout-chevron-v1` com o SVG `<path d="M6 9l6 6 6-6">` (como em `templates/new_user.html` e `applyProcessFieldGroupsV1`). **Nunca** usar ícone de olho, setas soltas, +/- ou outro ícone para este fim, nem sugerir alternativas.
- O botão da barra não pode herdar o azul do `button` global: fundo transparente, hover cinza claro e `user-select: none`.

### Pendências no Home e no sino

- A regra de pendência é configuração do processo (Campos Subsequentes → Pendências no Home e no sino); quem recebe sai das permissões sobre o campo que a fecha. Especificação: `docs/specs/pendencias-home-sino-v1.md`.

## 19) Manutenção do Adam

Sempre que uma funcionalidade configurável for criada, alterada ou removida, avaliar a integração com o Adam. Atualizar, quando aplicável, o catálogo, conhecimento, workflows, dependências, diagnósticos, internacionalização, testes e matriz de cobertura (docs/adam/). Usar exclusivamente os serviços e casos de uso oficiais. Nunca duplicar regras de negócio nem disponibilizar operações que contornem autorizações. Manter as verificações de chaves únicas e referências válidas no catálogo e no conhecimento.

## 20) Trabalho em paralelo (várias sessões ou pessoas)

Cada sessão do agente não vê as outras. A coordenação passa só pelo git e pelos ficheiros do repositório.

1. **Um worktree e um ramo por sessão.** Nunca trocar de ramo numa pasta usada por outra sessão. Criar o worktree a partir do `master` atualizado: `git worktree add ..\AppVerboBraga-<nome> -b <tipo>/<descricao-curta> origin/master`.
2. **Declarar o âmbito no início.** Antes de editar, indicar o ramo e as áreas/ficheiros que vai tocar. Se houver sobreposição com outro ramo aberto (`git worktree list`, PRs abertos), coordenar antes.
3. **Migrations.** Antes de criar uma migration, correr `docker compose exec web python -m alembic heads`: tem de existir um único head. Se outro ramo já tiver migration não mergeada, usar o seu head como `down_revision`. O teste `tests/test_alembic_single_head.py` bloqueia dois heads no CI.
4. **Ficheiros partilhados.** `docs/refactor-roadmap.md` (Registo de execução) e `AGENTS.md` só se atualizam no último commit do PR. Antes do PR, fazer `git fetch` e `git rebase origin/master` (ou merge do `master`) e resolver conflitos no próprio ramo.
5. **Dados e runtime.** Não correr testes ou a app contra a mesma BD em duas sessões ao mesmo tempo (ver secção 16, item 5).
6. **Um PR por alteração.** Mesmo ramo, mesmo PR: não juntar alterações de processos diferentes no mesmo commit.
