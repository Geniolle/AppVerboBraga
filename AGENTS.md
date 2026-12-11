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
| CI | GitHub Actions (`.github/workflows/ci.yml`): job `test` (pytest sem Selenium, pyflakes, `node --check`) e job `browser` (Postgres vazio, `scripts/ci_seed_browser.py`, Chrome headless) | automático em cada PR |
| Produção | servidor **Genesys** (abaixo) | `sudo docker compose -f docker-compose.prod.yml ...` |

### 0.4 Servidores (qual aceder)

**Produção do AppGenesis = só o servidor Genesys.** O domínio `verbodavidabraga.pt` (e `www`) aponta para ele.

| Campo | Valor |
|---|---|
| Nome na Oracle | `Genesys` (hostname `genesys`), Oracle Cloud, região `uk-london-1` (UK South, London), VM.Standard.A1.Flex, Ubuntu 24.04 |
| IP público | `141.147.76.187` |
| SSH | `ssh -i Servidor/ssh-Genesys-chavekey-2026-11-12.key -o IdentitiesOnly=yes ubuntu@141.147.76.187` (utilizador `ubuntu`; `opc` é recusado) |
| Chave | `Servidor/ssh-Genesys-chavekey-2026-11-12.key` no repositório local: **nunca commitar nem copiar para fora**. A outra chave da pasta (`ssh-Genesys-key-...`) não é a de login |
| App | `/opt/appgenesis/app` (clone do `master`), compose `docker-compose.prod.yml` |
| Contentores | `appverbobraga-web-prod` (porta 8000, `GET /health`) e `appverbobraga-db-prod` (Postgres 16, BD `app_igreja`, utilizador `appgenesis`). Docker só com `sudo` |
| Volumes | `app_pg_data_prod` (BD), `app_entities_prod`, `app_profile_photos_prod`, `app_agenda_prod` (uploads e `eventos.json`). Os estáticos do código vêm da imagem |
| Backups | `~/backups/`: `appgenesis-prod-pre-*` (manuais, antes de cada deploy) e `appgenesis-prod-diario-*` (automáticos às 03:00 de Lisboa, últimos 30) |

**Não confundir:**

- `instance-20261013-1004` (`140.238.123.30`, E2.1.Micro Always Free) está na mesma conta Oracle mas **não é do AppGenesis** (é de outro projeto do workspace, provavelmente Tesouraria-SOMA). Nunca fazer deploy do AppGenesis lá.
- IPs antigos **desativados, não usar**: `132.226.134.7` (utilizador `opc`, AppExtrato) e `145.241.202.16`. Os documentos de agosto de 2026 sobre esse servidor (DNS/OVH/AppExtrato) foram apagados em 2026-11-29; ficam só no histórico do Git.

### 0.5 Recursos na Oracle Cloud (conta `Geniolle`, região `uk-london-1`)

- Bucket privado `appgenesis-backups` (namespace `lrytchn6bhcw`): cópia externa dos backups diários em `diario/`, últimos 30.
- Dynamic group `appgenesis-backup-dg` (só a instância Genesys) e policy `appgenesis-backup-policy` (na raiz): `manage objects` só no bucket `appgenesis-backups` e `use ons-topics` só no compartimento `appgenesis-alertas`.
- Compartimento `appgenesis-alertas` com o tópico `appgenesis-backup-alertas` (subscrição por email): avisa quando o backup diário falha.
- O servidor autentica-se como instância (instance principal): não há chaves da Oracle no servidor. CLI em `/home/ubuntu/.oci-cli-venv`.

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
| `docs/specs/`, `docs/features/`, `docs/module-access.md`, `docs/ui-style-guide.md`, `docs/WEBSITE_MODERNIZACAO_2026.md` | atual | especificações e padrões de UI |
| `gsd/` | histórico (até 2026-07) | planeamento GSD: estado, decisões, ADRs, tarefas |
| `AGENT_HANDOFF.md` | histórico (até 2026-07) | notas de passagem entre sessões |
| `PLAN-SANITY.md` | histórico (2026-08) | missão de preparação de produção e landing |

## 1) Objetivo do projeto

O AppGenesis é uma aplicação SaaS modular para igrejas.

A aplicação deve crescer por módulos ativáveis por entidade, por exemplo:

- Núcleo/Base
- Tesouraria
- Eventos
- Escalas
- Cursos
- Relatórios avançados

Novas funcionalidades comerciais devem ser criadas como módulos, não como páginas soltas.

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

Todos os ficheiros de código e templates devem ficar em UTF-8.

Extensões principais:

- `.py`
- `.html`
- `.js`
- `.css`
- `.md`
- `.json`
- `.yml`
- `.yaml`
- `.ini`
- `.toml`

Nunca deixar texto com mojibake no produto final.

Textos errados:

- `ConfiguraÃ§Ã£o`
- `CabeÃ§alho`
- `InformaÃ§Ãµes`
- `AÃ§Ãµes`
- `NÃ£o`
- `Â`
- `�`
- `??` em palavras portuguesas

Textos corretos:

- `Configuração`
- `Cabeçalho`
- `Informações`
- `Ações`
- `Não`

## 4) PowerShell

No PowerShell, comentários são feitos com `#`.

Não usar `//` em comandos PowerShell.

Correto:

```powershell
####################################################################################
# (1) VALIDAR PROJETO
####################################################################################
```

Incorreto em PowerShell:

```powershell
//###################################################################################
```

## 5) Validação obrigatória contra mojibake

Depois de alterar ficheiros `.py`, `.html`, `.js`, `.css` ou `.md`, procurar por caracteres suspeitos:

- `Ã`
- `Â`
- `�`
- `??`

A entrega não deve ser concluída enquanto houver texto corrompido visível na UI.

## 6) Estrutura por blocos

Sempre dividir código em blocos de processo.

Em Python/PowerShell:

```python
# ###################################################################################
# (1) DESCRIÇÃO DO BLOCO
# ###################################################################################
```

Em JavaScript:

```javascript
//###################################################################################
// (1) DESCRIÇÃO DO BLOCO
//###################################################################################
```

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

Evitar criar menus fixos diretamente no HTML.

O menu lateral deve evoluir para ser gerado a partir das tabelas:

- `app_modules`
- `sidebar_menu_items`
- `entity_module_entitlements`

A tabela antiga `sidebar_menu_settings` é compatibilidade temporária.

## 9) Segurança de módulos pagos

Não confiar apenas no frontend para esconder módulos.

Toda rota de módulo pago deve validar acesso no backend.

Exemplo conceitual:

```python
require_module_access(session, entity_id, "tesouraria")
```

Se a entidade não tiver acesso ativo, retornar erro 403.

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

Quando houver lógica JavaScript/Google Apps Script relacionada ao projeto AppGenesis, formatar datas com:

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

<!-- APPGENESIS_CONFIGURABLE_ITEMS_LAYOUT_V1_START -->

## 13) Layout obrigatório para listas configuráveis

Sempre que uma funcionalidade permitir criar múltiplos itens configuráveis, como campos adicionais, listas, regras, abas, sessões, opções, permissões ou estruturas semelhantes, a interface deve seguir obrigatoriamente o padrão abaixo:

1. Um bloco superior para criar ou editar apenas um item por vez.
2. Uma tabela ou lista inferior com os itens já criados.
3. Paginação obrigatória na tabela ou lista.
4. A tabela ou lista visível deve ser a fonte visual principal para o utilizador.
5. Containers antigos podem existir apenas como compatibilidade temporária e devem ficar ocultos.
6. O submit deve reconstruir os inputs no formato esperado pelo backend atual.
7. Não criar formulários longos com todos os itens abertos simultaneamente.
8. A lógica genérica deve ser extraída para um manager reutilizável sempre que houver repetição de comportamento.
9. Os ficheiros de `static/js/new_user/` (antigo `new_user.js`, dividido por domínio e carregado por ordem numerada) devem apenas inicializar managers sempre que possível, evitando concentrar lógica extensa de layout.
10. Cada ajuste relevante em função existente deve criar uma nova função com sufixo sequencial.

Exemplo de versionamento obrigatório:

    setupProcessAdditionalFieldsManagerV2()
    setupProcessAdditionalFieldsManagerV3()

Estrutura recomendada para listas configuráveis:

    Editor superior
    Tabela ou lista paginada inferior
    Container legado oculto, se necessário
    Sincronização dos inputs antes do submit

Exemplos de funcionalidades que devem seguir este padrão:

- Campos adicionais
- Listas do processo
- Campos subsequentes
- Sessões do menu lateral
- Opções configuráveis
- Permissões configuráveis
- Regras administrativas

<!-- APPGENESIS_CONFIGURABLE_ITEMS_LAYOUT_V1_END -->
## 14) Padrão obrigatório para abas configuráveis do processo

Toda nova aba configurável dentro do editor de processo deve seguir o padrão visual e técnico abaixo:

1. A aba deve ter apenas dois blocos visuais principais:
   - bloco superior de criação/edição;
   - bloco inferior com tabela ou lista paginada dos itens criados.

2. Não deve existir um terceiro bloco visual externo envolvendo os dois blocos principais.
   O container principal do manager deve ser apenas estrutural, sem borda, fundo ou padding visual.

3. O bloco superior deve editar apenas um item por vez.

4. A tabela inferior deve ser a fonte visual principal dos itens já criados.

5. As ações da tabela devem usar ícones alinhados lado a lado:
   - editar;
   - subir;
   - descer;
   - remover.

6. Toda aba configurável deve ter um manager JavaScript próprio em `static/js/modules`.

Exemplos de nomes esperados:

```text
process_subsequent_fields_manager_v1.js
process_fields_config_manager_v7.js
process_additional_fields_manager_v3.js


E eu também acrescentaria uma pequena seção operacional:

```markdown
## 15) Validação de alterações em templates e assets

Sempre que alterar `templates/new_user.html` ou assets usados por ele:

1. Não editar cache busters à mão: os assets usam `?v={{ asset_version }}` (gerado no arranque, `appgenesis/services/static_assets.py`). Um deploy/restart atualiza-os automaticamente.
2. Validar JavaScript com:

```bash
for f in static/js/new_user/*.js; do node --check "$f"; done
node --check static/js/modules/<ficheiro_alterado>.js
```

## 16) Regra global para campos adicionais do tipo Lista

Sempre que um campo adicional tiver `field_type = list`, a configuração deve suportar obrigatoriamente duas fontes:

1. **Manual**
2. **Automática**

Regras:

1. A fonte **Manual** reutiliza exclusivamente as listas criadas na aba **Listas** do mesmo processo.
2. A fonte **Automática** deve ler registos reais de um processo/aba/campo configurado, sem hardcode por processo.
3. Toda resolução de opções de lista deve passar por um resolver reutilizável centralizado.
4. A configuração do campo deve persistir os metadados da fonte escolhida junto da definição do campo adicional.
5. Campos antigos que só tenham `list_key` devem continuar compatíveis, assumindo fonte **Manual** por padrão.
6. A resolução automática deve respeitar entidade ativa, permissões, owner, legado e separação multi-tenant já aplicadas ao contexto atual.
7. Se a origem automática ficar incompleta ou apontar para processo/aba/campo removido, a UI não pode quebrar; deve apresentar estado controlado e lista vazia quando necessário.
8. É proibido criar listas automáticas hardcoded para processos específicos como **Perfil de autorização** .

<!-- APPGENESIS_STATIC_GRID_RULE_V1_START -->

## Regra obrigatoria para campos lado a lado em abas configuraveis

Quando uma aba configuravel do processo precisar apresentar campos lado a lado, a logica deve seguir o mesmo padrao usado na aba Campos adicionais.

Regra principal:

- O HTML deve definir a estrutura.
- O CSS deve definir o grid.
- O JavaScript deve gerir apenas dados e acoes.

Os campos que ficam lado a lado devem nascer como filhos diretos do mesmo bloco no template HTML.

Exemplo correto em HTML:

<div data-process-fields-config-editor-block class="configurable-items-editor-grid-v1 process-fields-config-editor-grid-v1">
  <div class="field">
    <label>Nome do campo</label>
    <select></select>
  </div>

  <div class="field">
    <label>Cabecalho do campo</label>
    <select></select>
  </div>

  <div class="form-action-row">
    <button>Guardar</button>
    <button>Cancelar</button>
  </div>
</div>

Regra de CSS:

[data-process-fields-config-editor-block] {
  display: grid;
  grid-template-columns: minmax(260px, 1fr) minmax(260px, 1fr);
  gap: 12px;
  align-items: end;
}

[data-process-fields-config-editor-block] > .field {
  min-width: 0;
  width: 100%;
}

[data-process-fields-config-editor-block] select,
[data-process-fields-config-editor-block] input {
  width: 100%;
  min-height: 38px;
}

[data-process-fields-config-editor-block] .form-action-row {
  grid-column: 1 / -1;
}

Regra de JavaScript:

- Pode ler valores.
- Pode validar duplicados.
- Pode criar hidden inputs.
- Pode renderizar tabela/lista.
- Pode controlar botoes de editar, subir, descer e remover.
- Pode sincronizar o payload antes do submit.

Nao deve:

- criar wrappers visuais para alinhar campos;
- mover campos existentes para outro container;
- duplicar selects ja existentes no HTML;
- criar a segunda coluna por script quando ela pode nascer no template.

Na aba Configuracao dos campos, os campos Nome do campo e Cabecalho do campo devem existir diretamente em templates/new_user.html dentro do bloco data-process-fields-config-editor-block.

Motivo: tentativas de criar o campo Cabecalho do campo por JavaScript causaram duplicacao de campo, conflito entre grid externo e grid interno, campos empilhados, desaparecimento dos botoes Guardar/Cancelar e dificuldade de manutencao.

<!-- APPGENESIS_STATIC_GRID_RULE_V1_END -->

<!-- APPGENESIS_RULE_LAYOUT_ATIVOS_INATIVOS_V1_START -->
## Regra padrão: blocos separados para registos ativos/criados e inativos

Sempre que existir uma listagem administrativa com estado ativo/inativo, o layout padrão do AppGenesis deve manter os registos em blocos/cards separados:

1. O bloco principal deve listar apenas registos ativos/criados.
2. O bloco de inativos deve ser um card separado, abaixo do bloco principal.
3. Nunca colocar registos inativos dentro do mesmo card/tabela dos registos ativos/criados.
4. O estado deve usar badge visual:
   - Ativo: `entity-status entity-status-active`, com cor verde.
   - Inativo: `entity-status entity-status-inactive`, com cor vermelha.
5. O botão de eliminar deve aparecer apenas no bloco de inativos.
6. O backend também deve validar a regra de eliminação, impedindo eliminar registos ativos.
7. O rodapé das tabelas deve seguir o padrão visual da aba Entidade:
   - seletor de entradas por página com espaçamento da linha superior;
   - paginação alinhada à direita;
   - botões de paginação com layout arredondado e consistente.
8. Esta regra aplica-se, no mínimo, aos blocos de Utilizadores, Entidades e qualquer nova listagem com estados ativo/inativo.
9. Quando ajustar uma listagem existente, validar que:
   - o contexto/backend separa ativos e inativos;
   - o template possui sections/cards separados;
   - o CSS mantém o layout padrão;
   - não existe bloco legado misturando ativos e inativos.
<!-- APPGENESIS_RULE_LAYOUT_ATIVOS_INATIVOS_V1_END -->

<!-- APPGENESIS_RULE_USER_STATUS_REFACTOR_V1_START -->
## Regra padrão: reutilização de status e tabelas administrativas

Sempre que houver listagens administrativas com status de utilizador:

1. A normalização e tradução visual do status do utilizador devem ficar em `appgenesis/services/user_status.py`.
2. Não duplicar lógica de status diretamente em `page.py`, handlers ou templates.
3. O banco deve guardar valores canónicos em inglês:
   - `active`
   - `inactive`
   - `pending`
   - `blocked`
4. O português deve ser apenas label visual:
   - `Ativo`
   - `Inativo`
   - `Pendente`
   - `Bloqueado`
5. Tabelas administrativas de utilizadores devem usar partial reutilizável em `templates/partials/admin_user_table_v1.html`.
6. CSS de rodapé, paginação e badges de status deve ficar em módulo reutilizável dentro de `static/css/modules`.
7. Não criar guard JavaScript para reexibir card oculto se a causa puder ser corrigida na lista principal de cards da aba.
8. Se uma nova listagem tiver ativos/inativos, usar cards separados e reutilizar a estrutura existente antes de criar novo HTML duplicado.
<!-- APPGENESIS_RULE_USER_STATUS_REFACTOR_V1_END -->

<!-- APPGENESIS_SAVE_CANCEL_BUTTON_RULE_V1_START -->
## Regra geral para botões Guardar e Cancelar

Sempre que existir um par de botões **Guardar** e **Cancelar** no projeto AppGenesis:

1. Os botões devem ficar sempre no lado esquerdo da tela ou do bloco/formulário.
2. Os dois botões devem ter a mesma largura, altura, padding e alinhamento vertical.
3. A ordem visual deve ser sempre: **Guardar** primeiro e **Cancelar** depois.
4. O texto do botão principal deve ser **Guardar**.
5. O texto do botão secundário deve ser **Cancelar**.
6. Não usar textos alternativos como "Gravar alterações", "Salvar", "Voltar" ou "Fechar" para esse par padrão, exceto quando existir regra funcional específica documentada.
7. Em formulários administrativos, rodapés de tabelas, subprocessos e telas dinâmicas, usar as classes globais existentes `action-btn` e `action-btn-cancel` sempre que possível.
8. Não posicionar Guardar/Cancelar no lado direito da tela, salvo exceção explícita aprovada.
<!-- APPGENESIS_SAVE_CANCEL_BUTTON_RULE_V1_END -->

<!-- APPGENESIS_GLOBAL_CANCEL_CONTROLLER_RULE_V1_START -->
## Regra global para o botão Cancelar

Todo botão **Cancelar** do AppGenesis deve usar obrigatoriamente o controller global `static/js/modules/appgenesis_cancel_controller_v1.js`.

Regras:

1. É proibido criar `onclick` inline para **Cancelar**.
2. É proibido criar lógica de cancelamento específica por processo quando o controller global já resolver o caso.
3. Novos processos, cards, editores e formulários devem usar `data-appgenesis-cancel="1"`.
4. Quando existir um alvo explícito, usar `data-appgenesis-cancel-target` e, se necessário, `data-appgenesis-cancel-return-target`.
5. Botões **Cancelar** criados dinamicamente por JavaScript também devem receber `data-appgenesis-cancel="1"`.
6. Managers específicos não devem controlar o clique diretamente; quando precisarem limpar estado interno, devem reagir ao evento `appgenesis:cancelled`.
7. O cancelamento deve fechar ou resetar apenas o contexto visual local.
8. É proibido usar `window.location.assign`, `window.location.href`, `window.location.replace`, `href` de ação, `onclick` inline ou `POST` para implementar **Cancelar**.
9. A regra aplica-se a processos atuais e futuros.
<!-- APPGENESIS_GLOBAL_CANCEL_CONTROLLER_RULE_V1_END -->

<!-- APPGENESIS_CREATE_ENTRY_BLOCK_RULE_V1_START -->
## Regra global para criação de entradas em abas/subprocessos

Sempre que uma aba, subprocesso ou lista administrativa tiver a opção de criar uma nova entrada relacionada ao processo atual:

1. Deve existir um bloco separado acima da tabela/lista principal.
2. Dentro desse bloco, o botão inicial deve ficar no lado esquerdo e seguir o padrão: **Criar + nome da aba/processo**.
   - Exemplos: **Criar entidade**, **Criar utilizador**, **Criar sessão**, **Criar menu**.
3. O botão de criação não deve ficar no lado direito do cabeçalho da tabela/lista.
4. Ao clicar em **Criar + nome**, o bloco deve expandir/apresentar os campos necessários para preencher a nova entrada.
5. Os botões **Guardar** e **Cancelar** devem ficar dentro desse mesmo bloco de criação.
6. Os botões **Guardar** e **Cancelar** devem ficar sempre alinhados à esquerda, com o mesmo tamanho e dimensão em todo o projeto.
7. A ordem visual deve ser sempre: **Guardar** primeiro e **Cancelar** depois.
8. A tabela/lista inferior deve permanecer separada, exibindo apenas os registos já criados e as ações de cada registo.
9. Quando a entrada for cancelada, limpar os campos do bloco e fechar/ocultar a área de preenchimento.
10. Quando a entrada for guardada, validar os campos obrigatórios antes de inserir/gravar.
<!-- APPGENESIS_CREATE_ENTRY_BLOCK_RULE_V1_END -->

<!-- APPGENESIS_CREATE_ENTRY_SEPARATE_BLOCK_RULE_V2_START -->
## Regra global para bloco separado de criação

Sempre que uma aba, subprocesso ou lista administrativa tiver ação para criar uma nova entrada do processo atual:

1. A opção **Criar + nome da aba/processo** deve ficar em um bloco/card separado acima da tabela/lista.
2. Esse bloco deve ficar visualmente separado da tabela/lista principal, com margem inferior e borda própria.
3. O botão **Criar + nome** deve ficar sempre à esquerda dentro desse bloco.
4. Ao clicar no botão **Criar + nome**, os campos de preenchimento devem aparecer dentro do mesmo bloco separado.
5. Os botões **Guardar** e **Cancelar** devem ficar dentro desse mesmo bloco separado, sempre à esquerda, com o mesmo tamanho e dimensão.
6. A tabela/lista inferior deve exibir somente os registos já criados e as ações da listagem.
7. Não colocar botão de criação no lado direito do cabeçalho da tabela/lista.
8. Não misturar o formulário de criação dentro da área visual da tabela/lista, exceto quando tecnicamente necessário, mantendo sempre separação visual clara.
<!-- APPGENESIS_CREATE_ENTRY_SEPARATE_BLOCK_RULE_V2_END -->

<!-- APPGENESIS_CREATE_ENTRY_SEPARATE_CARD_RULE_V3_START -->
## Regra global para card separado de criação

Sempre que uma aba/subprocesso tiver uma opção de criar nova entrada:

1. O botão **Criar + nome da aba/processo** deve ficar em um **card/bloco próprio**, separado visualmente do card da tabela/lista.
2. O card de criação deve ficar acima do card da tabela/lista, no mesmo padrão visual usado na aba **Entidade**.
3. O botão de criação deve ficar no lado esquerdo do card de criação.
4. Ao clicar no botão de criação, os campos devem abrir dentro desse mesmo card de criação.
5. Os botões **Guardar** e **Cancelar** do formulário de criação devem ficar dentro do card de criação, sempre à esquerda e com o mesmo tamanho.
6. A tabela/lista deve ficar em outro card separado, exibindo apenas os registos já criados e as ações da listagem.
7. Não colocar o bloco de criação dentro do mesmo card da lista quando o layout de referência separar criação e listagem.
<!-- APPGENESIS_CREATE_ENTRY_SEPARATE_CARD_RULE_V3_END -->

<!-- APPGENESIS_CREATE_CARD_STANDARD_RULE_V4_START -->
## Regra global para card/bloco de criação

Sempre que uma aba, subprocesso ou lista administrativa tiver a opção de criar uma nova entrada:

1. O botão **Criar + nome da aba/processo** deve ficar em um card/bloco separado acima da tabela/lista.
2. Esse card/bloco deve seguir o padrão visual da aba **Entidade**:
   - fundo cinza claro;
   - borda suave;
   - cantos arredondados;
   - altura mínima padronizada;
   - botão alinhado à esquerda e centralizado verticalmente.
3. O tamanho padrão do card/bloco de criação deve ser:
   - largura: 100% do container;
   - altura mínima: 64px;
   - padding horizontal e vertical: 16px;
   - margem inferior: 12px.
4. O botão **Criar + nome** deve ficar sempre à esquerda.
5. Ao clicar no botão, os campos de criação devem abrir dentro do mesmo card/bloco.
6. Os botões **Guardar** e **Cancelar** devem ficar dentro do mesmo card/bloco, sempre à esquerda e com o mesmo tamanho.
7. A tabela/lista inferior deve ficar em outro card separado, exibindo apenas os registos já criados.
8. Este padrão é global e deve ser reaproveitado em todas as abas que tenham ação de criação.
<!-- APPGENESIS_CREATE_CARD_STANDARD_RULE_V4_END -->

<!-- APPGENESIS_DYNAMIC_LIST_PROCESS_STANDARD_RULE_V1_START -->
## Regra global para processos dinâmicos listáveis

Sempre que for criado ou configurado um novo processo dinâmico/listável no AppGenesis:

1. O processo deve usar o layout standard de gestão/listagem, sem HTML específico duplicado por processo.
2. O layout standard deve conter:
   - card/bloco de ação com botão **Criar [singular]**;
   - card de **[plural] ativos**;
   - card de **[plural] inativos**;
   - pesquisa;
   - tabela com cabeçalho e colunas;
   - paginação;
   - seletor de entradas por página e contador/rodapé;
   - estado persistido no registo;
   - ações reutilizáveis de editar, ativar/inativar e, quando aplicável, eliminar.
3. A definição de que um processo é listável deve ficar numa configuração central reutilizável, por exemplo `process_layout: "list"`, ou equivalente já suportado pelo projeto.
4. Os labels singular/plural devem nascer da configuração central do processo, com fallback genérico apenas quando não existir label específico.
5. É proibido criar hacks visuais, `MutationObserver`, scripts externos ou branches soltas só para um processo quando o comportamento esperado for standard.
6. O backend e o frontend devem reutilizar a mesma definição central do processo listável.
<!-- APPGENESIS_DYNAMIC_LIST_PROCESS_STANDARD_RULE_V1_END -->

<!-- APPGENESIS_SUBPROCESS_DYNAMIC_FIELDS_RULE_V1_START -->
## Regra de campos em subprocessos admin (AdminSubprocessConfig)

Apenas os processos **Administrativo** e **Estruturas** (sessoes) podem ter campos hardcoded em `AdminSubprocessConfig.fields`.

Todos os outros subprocessos dinâmicos (ex: Perfil de autorização) **devem** ler os seus campos de conteúdo da configuração do processo:

1. Definir `uses_dynamic_fields=True` em `AdminSubprocessConfig`.
2. Definir `dynamic_fields_menu_key` com a chave do processo pai (ex: `"perfil_de_autorizacao"`).
3. Definir `dynamic_fields_section_header_key` com a chave do header configurado (ex: `"custom_perfil"`).
4. O resolver reutilizável é `resolve_subprocess_section_fields_v1` em `appgenesis/services/process_tabs.py` — filtra `process_visible_field_rows` por `header_key` e retorna os campos configurados.
5. A função centralizadora de exceção é `is_system_hardcoded_process(menu_key)` em `appgenesis/services/process_tabs.py` — retorna `True` apenas para `{"administrativo"}`.
6. Os campos técnicos (Sistema, Estado) ficam em `fields=` do config. Os campos de conteúdo vêm de `resolved_dynamic_fields` no estado.
7. O formulário Jinja2 renderiza `state.resolved_dynamic_fields` (com `name="process_field__<key>"`) antes dos campos técnicos de `state.config.fields`.
8. O save handler lê `process_field__*` do formulário e passa `dynamic_values` ao repositório.
9. O repositório armazena os campos dinâmicos nos seus próprios keys, mais o label canónico do subprocesso para compatibilidade.
10. É proibido adicionar campos de conteúdo hardcoded num subprocesso dinâmico — os campos devem vir sempre de `Configuração dos campos`.
<!-- APPGENESIS_SUBPROCESS_DYNAMIC_FIELDS_RULE_V1_END -->

## Regra global: edição abre logo abaixo da linha clicada (menus com lista)

Quando o utilizador clica numa linha de uma lista de um processo de menu (Campos adicionais, Perfil de autorização, Funções administrativas, e os restantes subprocessos com edição), o formulário de **edição** abre **por baixo da linha clicada**, nunca no topo da lista.

1. Padrão de referência: Editar processo › **Campos adicionais** (Meus dados). É o comportamento a copiar.
2. Em `AdminSubprocessConfig`, ativar `row_click_edit=True`. Com a flag ativa:
   - a `<tr>` recebe `data-row-edit-href` (mesmo destino do botão Editar) e a classe `admin-subprocess-row-clickable-v1`;
   - a `<table>` recebe `data-admin-inline-edit-param`, `data-admin-inline-tab` e `data-admin-inline-card-id`;
   - o card do formulário recebe `data-admin-inline-edit-form="1"`.
3. Módulo reutilizável: `static/js/modules/admin_subprocess_inline_editor_v1.js` (incluído em `templates/new_user.html`). Move o card do formulário para uma `<tr class="admin-subprocess-inline-editor-row">` logo abaixo da linha com o parâmetro de edição na URL.
4. Segundo clique na mesma linha: sem alterações fecha o editor e repõe `admin_tab` e a âncora da tabela na URL; com alterações não faz nada e não navega.
5. Cliques em links, botões, campos e `.table-actions` mantêm a ação própria (não abrem nem fecham o editor).
6. O título interno "Editar ..." do card fica oculto no editor inline (`.admin-subprocess-inline-editor-row [data-admin-inline-edit-form="1"] > h2`).
7. É proibido voltar a abrir a edição no topo da lista para subprocessos com `row_click_edit=True`.
8. Editor de Perfil de autorização (`auth_profile_inline_editor_v1.js`) segue a mesma regra e é o exemplo de código a seguir quando um subprocesso precisar de lógica específica.

<!-- APPGENESIS_LIST_FIELD_RESOLUTION_RULE_V1_START -->
## Regra de resolução de opções para campos dinâmicos do tipo Lista

Quando um campo de subprocesso dinâmico (`uses_dynamic_fields=True`) tem `field_type = list`, as opções do select devem ser resolvidas pela cadeia abaixo. Estas regras são obrigatórias para qualquer novo campo, processo ou funcionalidade.

1. **Campo lista sempre renderiza select.** Um campo com `field_type = list` deve produzir `input_type = "select"` — independentemente de ter ou não opções resolvidas. Um select vazio é estado válido e não deve bloquear o formulário.

2. **Renderização e resolução de opções são responsabilidades separadas.** O template Jinja2 renderiza o select com base em `field.input_type`. O resolver (`resolve_field_list_options_v1`) é chamado no backend antes do render; o template nunca faz resolução em runtime.

3. **Listas manuais vêm exclusivamente da aba Listas do processo atual.** O campo deve ter `list_source_type = "manual"` e `manual_list_key` com a chave da lista. O resolver lê `sidebar_menu_settings` do processo `current_menu_key`, localiza a entrada com `key == manual_list_key` nos dados de lista, e retorna os itens. Campos legados com apenas `list_key` são tratados como fonte manual com `manual_list_key = list_key`.

4. **Listas automáticas vêm de registos reais da origem configurada.** O campo deve ter `list_source_type = "automatic"`, `automatic_source_process_key`, `automatic_source_section_key` e `automatic_source_field_key`. O resolver busca `menu_process_history_map[automatic_source_process_key]`, filtra os registos pelo campo configurado e, se `automatic_only_active = True`, exclui registos inativos.

5. **O cabeçalho é agrupador, não fonte de dados.** `dynamic_fields_section_header_key` serve apenas para filtrar quais campos pertencem à secção. O campo de origem de uma lista automática é `automatic_source_field_key`, não o header.

6. **Toda resolução deve respeitar entidade ativa, owner, legado e multi-tenant.** Os parâmetros `active_entity_id`, `visible_sidebar_menu_keys` e `menu_process_history_map` são obrigatórios na assinatura dos resolvers e devem ser propagados até ao nível mais baixo sem omissão.

7. **Nenhum processo ou campo pode ser hardcoded nos resolvers.** `resolve_field_list_options_v1` e `_build_render_field_meta_map_v1` devem funcionar para qualquer combinação de `menu_key`, `manual_list_key` e `automatic_source_*` — sem `if menu_key == "perfil_de_autorizacao"` ou similar.

### Três fontes válidas de lista

| `list_source_type` | Descrição | Campos obrigatórios |
|---|---|---|
| `manual` | Itens de uma lista criada na aba **Listas** | `manual_list_key` |
| `automatic` | Valores reais de registos de outro processo | `automatic_source_process_key`, `automatic_source_section_key`, `automatic_source_field_key` |
| `field_list` | Opções herdadas de outro campo do tipo Lista | `automatic_source_process_key`, `automatic_source_field_key` (usa os mesmos campos de armazenamento que `automatic`) |

Regras adicionais para `field_list`:
- O campo de origem identificado por `automatic_source_field_key` **deve** ter `field_type = list`; caso contrário, o resolver retorna `[]`.
- O resolver usa detecção de ciclo via `_visited: frozenset[tuple[str, str]]`; se campo A aponta para B e B aponta para A, ambos retornam `[]`.
- `automatic_only_active` não se aplica a `field_list` e não é armazenado nem emitido.
- É proibido criar hardcode de processo/campo na detecção de ciclo ou no resolver.

### Cadeia de normalização obrigatória para metadados de campos lista

Sempre que `normalize_menu_process_additional_fields` processar um campo com `field_type = list`, deve propagar **todos** os campos abaixo para o item normalizado:

| Campo | Fonte canónica |
|---|---|
| `list_source_type` | `"manual"` \| `"automatic"` \| `"field_list"` (inferido se ausente) |
| `manual_list_key` | `manual_list_key` → `list_key` → vazio |
| `list_key` | Mesmo valor que `manual_list_key` |
| `automatic_source_process_key` | campo homónimo na definição raw (usado por `automatic` e `field_list`) |
| `automatic_source_section_key` | campo homónimo (usado por `automatic` e `field_list`) |
| `automatic_source_field_key` | campo homónimo (usado por `automatic` e `field_list`) |
| `automatic_only_active` | booleano — **apenas** para `list_source_type = "automatic"` |

A versão atual desta normalização é `normalize_menu_process_additional_fields_v3` em `appgenesis/menu_settings.py`. Não reverter para v2.

### Como o resolver diferencia cabeçalho e campo de valor

`buildProcessSourceSections_v1` (em `process_field_options_resolver_v1.js`) exclui explicitamente campos do tipo `"header"` ao construir as secções disponíveis. Quando `list_source_type = "field_list"`, `refreshAutomaticSourceOptions_v3` filtra ainda mais para exibir **apenas** campos com `fieldType === "list"` no seletor "Campo de origem". Um cabeçalho com o mesmo rótulo que um campo de valor (ex: "Perfil") nunca aparece nessa lista filtrada, eliminando a colisão.
<!-- APPGENESIS_LIST_FIELD_RESOLUTION_RULE_V1_END -->

<!-- APPGENESIS_SESSOES_DB_FIELDS_CREATE_RULE_V4_START -->
## Regra para campos de criação baseados na edição/BD

Sempre que existir um botão **Criar + nome da aba/processo**:

1. Os botões **Guardar** e **Cancelar** devem existir apenas dentro do bloco/card de criação.
2. Não deve existir outro par **Guardar/Cancelar** no rodapé da tabela/lista para a mesma ação de criação.
3. Ao clicar em **Criar + nome**, devem aparecer todos os campos necessários que existem na edição ou na configuração persistida no BD.
4. Para sessões do sidebar, o formulário de criação deve permitir preencher:
   - Nome da sessão;
   - Chave da sessão;
   - Visibilidade/Sistema.
5. Campos derivados podem ser gravados como hidden, mas os campos editáveis principais devem estar visíveis no bloco de criação.
6. A tabela/lista inferior deve ficar apenas com a listagem e ações por linha.
<!-- APPGENESIS_SESSOES_DB_FIELDS_CREATE_RULE_V4_END -->

<!-- APPGENESIS_SESSOES_CREATE_FIELDS_NOME_SISTEMA_ESTADO_V5_START -->
## Regra para criação de sessões do sidebar

Na aba **Sessões**, ao clicar em **Criar sessão**, os campos visíveis disponíveis para preenchimento devem ser exatamente:

1. **Nome da sessão**;
2. **Sistema**;
3. **Estado**.

A chave técnica da sessão deve continuar a existir para gravação no BD, mas deve ser gerada automaticamente a partir do Nome da sessão e não deve aparecer como campo visível no bloco de criação.

O campo **Sistema** deve gravar a visibilidade/sistema da sessão.

O campo **Estado** deve gravar se a sessão está ativa ou inativa.

Os botões **Guardar** e **Cancelar** devem existir apenas no bloco de criação, nunca no rodapé da listagem.
<!-- APPGENESIS_SESSOES_CREATE_FIELDS_NOME_SISTEMA_ESTADO_V5_END -->

<!-- APPGENESIS_SESSOES_REIDRATAR_BD_V6_START -->
## Regra para reidratação das Sessões pelo BD

Na aba **Sessões**, a lista inferior deve sempre ser reidratada a partir do BD/configuração persistida.

1. O bloco **Criar sessão** é apenas o formulário de criação.
2. A listagem **Sessões do sidebar** deve mostrar todas as sessões existentes no BD.
3. Se o JavaScript principal falhar ou montar a tela sem linhas, deve existir recuperação consultando o endpoint de dados das sessões.
4. Os campos visíveis de criação devem permanecer:
   - Nome da sessão;
   - Sistema;
   - Estado.
5. A chave técnica continua oculta e gerada automaticamente.
6. Os botões Guardar/Cancelar devem ficar apenas no bloco de criação.
7. A hierarquia da tabela deve ser gravada conforme a ordem das linhas renderizadas.
<!-- APPGENESIS_SESSOES_REIDRATAR_BD_V6_END -->

<!-- APPGENESIS_CREATE_CARD_NO_EMPTY_TOP_SPACE_V7_START -->
## Regra para evitar espaço vazio no bloco/card de criação

Quando o botão **Criar + nome** abre o formulário dentro do bloco/card de criação:

1. O espaço reservado ao botão oculto não deve continuar ocupando altura.
2. Os campos do formulário devem começar no topo útil do bloco/card.
3. Não deve existir faixa vazia acima dos campos.
4. Não deve existir borda/linha horizontal separando uma toolbar vazia dos campos.
5. Quando o formulário estiver fechado, o botão **Criar + nome** deve continuar alinhado à esquerda e centralizado verticalmente.
6. Quando o formulário estiver aberto, apenas os campos e os botões **Guardar** e **Cancelar** devem ocupar o bloco/card.
<!-- APPGENESIS_CREATE_CARD_NO_EMPTY_TOP_SPACE_V7_END -->

<!-- APPGENESIS_SESSOES_EDIT_INLINE_V8_START -->
## Regra para edição de Sessões

Na aba **Sessões**, o botão de editar da coluna **Ações** deve abrir edição diretamente na linha, sem usar `alert`.

Campos editáveis da linha:

1. **Nome da sessão**;
2. **Sistema**;
3. **Estado**.

A chave técnica da sessão deve continuar oculta e preservada, para não quebrar vínculos existentes dos menus/processos.

Durante a edição da linha:

1. Substituir os ícones de ação por **Guardar** e **Cancelar**.
2. **Guardar** atualiza os campos ocultos, grava a ordem atual e submete o formulário.
3. **Cancelar** restaura os valores anteriores sem gravar.
4. Não mostrar mensagens temporárias do tipo "edição será ajustada no próximo passo".
<!-- APPGENESIS_SESSOES_EDIT_INLINE_V8_END -->

<!-- APPGENESIS_SESSOES_ESTADO_BLOCOS_V9_START -->
## Regra para Estado das Sessões e blocos Ativo/Inativo

Na aba **Sessões**:

1. O campo **Estado** deve ser assumido corretamente ao criar ou editar uma sessão.
2. Quando o estado for **Ativo**, a sessão deve aparecer no bloco principal da lista.
3. Quando o estado for diferente de **Ativo**, a sessão deve aparecer em um bloco separado abaixo, chamado **Sessões inativas**.
4. A alteração do estado deve persistir no BD através do campo `section_status`.
5. A alteração de estado durante a edição deve mover automaticamente a linha para o bloco correto.
6. O botão de edição não deve usar `alert`; deve editar Nome da sessão, Sistema e Estado diretamente na linha.
7. A chave técnica da sessão deve continuar oculta e preservada.
<!-- APPGENESIS_SESSOES_ESTADO_BLOCOS_V9_END -->

<!-- APPGENESIS_SESSOES_SCOPE_GUARD_V11_START -->
## Regra de escopo para subprocessos dinâmicos

Scripts de um subprocesso/aba não podem criar, mover ou exibir blocos fora da própria aba ativa.

Para a aba **Sessões**:

1. O bloco **Criar sessão** só pode aparecer quando a aba **Sessões** estiver ativa.
2. O card **Sessões inativas** só pode aparecer quando a aba **Sessões** estiver ativa.
3. Se a aba ativa for **Entidade**, **Utilizador**, **Menu** ou qualquer outra, o JavaScript de Sessões deve remover qualquer bloco órfão de Sessões.
4. A validação de escopo deve verificar aba ativa, visibilidade do card e contexto da URL/hash.
5. Nenhum bloco de Sessões pode aparecer no fim da aba Entidade ou fora do card correto do subprocesso.
<!-- APPGENESIS_SESSOES_SCOPE_GUARD_V11_END -->

<!-- APPGENESIS_SESSOES_SCOPE_CORRETO_V12_START -->
## Regra correta de escopo da aba Sessões

O botão **Criar sessão** pertence ao subprocesso/aba **Sessões** e deve aparecer sempre dentro dessa aba.

Regras:

1. Quando a aba ativa for **Sessões**, o card **Criar sessão** deve estar visível acima da lista de sessões.
2. Quando a aba ativa não for **Sessões**, qualquer card órfão de Sessões deve ser removido.
3. O card **Criar sessão** não pode aparecer no final da aba **Entidade** ou fora do subprocesso **Sessões**.
4. O card **Sessões inativas** também pertence somente ao subprocesso **Sessões**.
5. A validação deve considerar o botão/tab ativo pelo texto **Sessões**, classes de estado ativo e visibilidade real do card de sessões.
6. Não usar apenas URL/hash como critério, porque a URL pode manter hash de outro card mesmo com a aba Sessões ativa.
<!-- APPGENESIS_SESSOES_SCOPE_CORRETO_V12_END -->

<!-- APPGENESIS_SESSOES_RELOAD_ON_RETURN_V13_START -->
## Regra para retorno à aba Sessões

Na área administrativa, ao navegar entre as abas do subprocesso e voltar para **Sessões**:

1. O card **Criar sessão** deve reaparecer automaticamente dentro da aba **Sessões**.
2. O card **Sessões inativas** deve reaparecer automaticamente dentro da aba **Sessões**.
3. A lista de sessões deve ser reidratada novamente a partir do BD/configuração.
4. Blocos de Sessões continuam proibidos fora da aba **Sessões**.
5. Ao sair para **Entidade**, **Utilizador** ou **Menu**, qualquer bloco órfão de Sessões deve ser removido.
6. Ao retornar para **Sessões**, a montagem da aba deve ser executada novamente mesmo sem reload da página.
<!-- APPGENESIS_SESSOES_RELOAD_ON_RETURN_V13_END -->

<!-- APPGENESIS_SESSOES_RECREATE_CREATE_CARD_V14_START -->
## Regra de recriação do card Criar sessão

Na aba **Sessões**, o card **Criar sessão** deve ser resiliente à navegação entre abas.

1. Ao entrar inicialmente em **Sessões**, o card **Criar sessão** deve aparecer acima da listagem.
2. Ao sair de **Sessões**, o card pode ser removido para não aparecer em outras abas.
3. Ao retornar para **Sessões**, o card **Criar sessão** deve ser recriado automaticamente.
4. Nenhum guard antigo pode remover o card **Criar sessão** quando a aba **Sessões** estiver ativa.
5. A detecção de aba ativa deve usar o botão/tab ativo pelo texto **Sessões** e a visibilidade real do card de sessões.
6. A URL/hash não deve ser usada como único critério, pois pode continuar apontando para outro card.
7. O card deve continuar permitindo criar com os campos: Nome da sessão, Sistema e Estado.
<!-- APPGENESIS_SESSOES_RECREATE_CREATE_CARD_V14_END -->

<!-- APPGENESIS_SESSOES_INATIVAS_CARD_FORA_V15_START -->
## Regra visual para Sessões inativas

Na aba **Sessões**, a área **Sessões inativas** deve ficar sempre em card/bloco próprio, separado abaixo do card **Sessões do sidebar**.

Regras:

1. **Sessões do sidebar** deve conter somente a listagem das sessões ativas.
2. **Sessões inativas** deve ficar em outro card abaixo, com borda, fundo e espaçamento iguais ao padrão de **Entidades inativas**.
3. Quando não houver sessões inativas, o card deve permanecer visível com a mensagem **Sem sessões inativas.**
4. O bloco de inativas não pode ficar dentro do mesmo card visual das sessões ativas.
5. Ao retornar para a aba **Sessões**, a separação em cards deve ser reaplicada automaticamente.
<!-- APPGENESIS_SESSOES_INATIVAS_CARD_FORA_V15_END -->

<!-- APPGENESIS_SESSOES_FLUXO_IGUAL_ENTIDADE_V16_START -->
## Regra do subprocesso Sessões igual ao fluxo da Entidade

Na aba **Sessões**, a ação **Editar** deve seguir o mesmo padrão funcional da aba **Entidade**.

Regras:

1. O botão **Editar** da linha não deve editar inline.
2. Ao clicar em **Editar**, deve navegar/recarregar para a aba **Sessões** com o parâmetro técnico da sessão em edição.
3. Após o reload, o bloco superior da aba deve abrir em modo **Editar sessão**, com os campos preenchidos.
4. Os campos editáveis são:
   - **Nome da sessão**;
   - **Sistema**;
   - **Estado**.
5. O botão **Guardar** deve submeter um formulário dedicado para backend, semelhante ao fluxo de atualização da Entidade.
6. O botão **Cancelar** deve sair do modo edição e retornar para a lista da aba **Sessões**.
7. O botão **Criar sessão** continua pertencendo ao bloco superior da aba **Sessões**.
8. O bloco **Sessões inativas** deve permanecer separado abaixo, como card próprio.
9. A chave técnica da sessão deve ser preservada na edição.
<!-- APPGENESIS_SESSOES_FLUXO_IGUAL_ENTIDADE_V16_END -->

<!-- APPGENESIS_SESSOES_EDITAR_NAO_SALTAR_MENU_V17_START -->
## Regra para editar Sessões sem saltar para Menu

Na aba **Sessões**, a ação **Editar** deve permanecer sempre no subprocesso **Sessões**.

Regras:

1. O clique em **Editar** deve usar a URL atual como base.
2. Deve adicionar apenas o parâmetro técnico `sidebar_section_edit_key`.
3. Não deve adicionar `settings_edit_key`, `settings_action` ou `settings_tab`, porque esses parâmetros pertencem ao fluxo de Menu e podem abrir o subprocesso errado.
4. O botão **Cancelar** deve remover apenas `sidebar_section_edit_key` e retornar para a própria aba Sessões.
5. Após **Guardar**, o backend deve redirecionar para a URL de retorno enviada pelo formulário, preservando a aba Sessões.
6. A edição deve abrir o bloco superior como **Editar sessão**, com Nome da sessão, Sistema e Estado preenchidos.
<!-- APPGENESIS_SESSOES_EDITAR_NAO_SALTAR_MENU_V17_END -->

<!-- APPGENESIS_SESSOES_PADRAO_ENTIDADE_V18_START -->
## Regra definitiva do subprocesso Sessões no padrão Entidade

O subprocesso **Sessões** deve seguir o mesmo padrão funcional do subprocesso **Entidade**.

Regras:

1. O botão **Editar** da linha não deve editar inline.
2. Ao clicar em **Editar**, a página deve navegar/recarregar para a mesma aba **Sessões** com o parâmetro `sidebar_section_edit_key`.
3. Depois do reload, o bloco superior deve abrir em modo **Editar sessão**, com os campos preenchidos.
4. Os campos editáveis são:
   - **Nome da sessão**;
   - **Sistema**;
   - **Estado**.
5. O botão **Guardar** deve enviar um formulário dedicado para o backend.
6. O botão **Cancelar** deve remover o modo edição e voltar para a lista da aba **Sessões**.
7. O botão **Criar sessão** permanece no mesmo bloco superior, quando não houver sessão em edição.
8. O endpoint dedicado deve gravar somente a sessão criada/editada, preservando as demais sessões existentes.
9. Não usar `settings_edit_key`, `settings_action` ou `settings_tab` para editar Sessões, pois esses parâmetros pertencem ao fluxo do subprocesso Menu.
10. A listagem de ativos e o card de **Sessões inativas** continuam separados.
<!-- APPGENESIS_SESSOES_PADRAO_ENTIDADE_V18_END -->

<!-- APPGENESIS_SESSOES_PERSISTIR_ESTADO_V19_START -->
## Regra para persistência do Estado em Sessões

Na aba **Sessões**, quando o campo **Estado** for alterado em modo criação ou edição:

1. O valor selecionado deve ser enviado explicitamente ao backend.
2. O backend deve gravar `status`, `is_active` e `status_label` na configuração da sessão.
3. Ao gravar **Inativo**, a sessão deve voltar como **Inativo** após o reload.
4. Ao gravar **Ativo**, a sessão deve voltar como **Ativo** após o reload.
5. O endpoint dedicado de Sessões deve ser único para `/settings/menu/sidebar-section-save`.
6. A gravação não pode cair no fluxo antigo em lote nem no fluxo do subprocesso Menu.
7. A sessão editada deve preservar a chave técnica original.
<!-- APPGENESIS_SESSOES_PERSISTIR_ESTADO_V19_END -->

<!-- APPGENESIS_SESSOES_INATIVAS_RENDER_BD_V20_START -->
## Regra para renderização das Sessões inativas a partir do BD

Na aba **Sessões**:

1. O card **Sessões inativas** deve ser montado a partir dos dados reais retornados por `/settings/menu/sidebar-sections-data`.
2. Toda sessão com `status` diferente de **ativo** deve aparecer no card **Sessões inativas**.
3. Toda sessão com `is_active` igual a `false` deve aparecer no card **Sessões inativas**.
4. Após alterar uma sessão de **Ativo** para **Inativo** e gravar, ela deve aparecer no card inferior após o reload.
5. O card deve permanecer visível mesmo quando não houver inativas, mostrando **Sem sessões inativas.**
6. O botão **Editar** dentro do card de inativas deve continuar usando o fluxo padrão Entidade da aba Sessões.
7. O card **Sessões inativas** não pode aparecer fora da aba **Sessões**.
<!-- APPGENESIS_SESSOES_INATIVAS_RENDER_BD_V20_END -->

<!-- APPGENESIS_SESSOES_LIMPAR_DYNAMIC_ENTIDADE_V21_START -->
## Regra para não contaminar Sessões com contexto da Entidade

Na aba **Sessões**:

1. A URL não pode manter `dynamic_process_section=field:entidade`.
2. Ao editar, guardar, cancelar ou retornar para **Sessões**, remover sempre:
   - `dynamic_process_section`;
   - `settings_edit_key`;
   - `settings_action`;
   - `settings_tab`;
   - `sidebar_section_return_url`;
   - `appgenesis_after_save`.
3. O backend de `/settings/menu/sidebar-section-save` também não pode preservar `dynamic_process_section` no redirect.
4. O card **Sessões inativas** deve ser renderizado pelo BD sempre que `admin_tab=sessoes` ou `sidebar_sections_tab=sessoes`.
5. Uma sessão com `status=inativo` ou `is_active=false` deve aparecer no card **Sessões inativas**.
<!-- APPGENESIS_SESSOES_LIMPAR_DYNAMIC_ENTIDADE_V21_END -->

<!-- APPGENESIS_SESSOES_BACKEND_SPLIT_ENTIDADE_V22_START -->
## Regra definitiva para Sessões no padrão Entidade

A aba **Sessões** deve tratar itens **Ativos** e **Inativos** no mesmo padrão do subprocesso **Entidade**.

Regras:

1. A separação entre ativos e inativos deve acontecer no backend/contexto da página.
2. A página deve receber:
   - `active_sidebar_sections`;
   - `inactive_sidebar_sections`;
   - `sidebar_section_edit_key`;
   - `sidebar_section_edit_data`.
3. O `admin_tab=sessoes` deve ser aceito no page handler, sem cair para `entidade`.
4. Quando `admin_tab=sessoes`, o target inicial deve ser `#admin-sidebar-sections-card`.
5. Quando `admin_tab=sessoes`, limpar qualquer `dynamic_process_section`, especialmente `field:entidade`.
6. A sessão com `status=inativo` ou `is_active=false` deve aparecer em **Sessões inativas**.
7. A sessão inativa não pode aparecer na lista principal **Sessões do sidebar**.
8. O card **Sessões inativas** deve existir mesmo vazio, mostrando **Sem sessões inativas.**
9. A ação **Editar** deve permanecer no fluxo dedicado de Sessões, com `sidebar_section_edit_key`, sem usar parâmetros do subprocesso Menu.
10. O backend de gravação não deve preservar `dynamic_process_section`, `settings_edit_key`, `settings_action` ou `settings_tab`.
<!-- APPGENESIS_SESSOES_BACKEND_SPLIT_ENTIDADE_V22_END -->

<!-- APPGENESIS_SESSOES_CONTROLADOR_UNICO_V23_START -->
## Regra definitiva para Sessões sem piscar

A aba **Sessões** deve ter apenas um controlador visual ativo.

Regras:

1. Não usar `MutationObserver` para renderizar continuamente os cards de Sessões.
2. Não reescrever `innerHTML` repetidamente se os dados não mudaram.
3. Não forçar a URL para `admin_tab=sessoes` quando o utilizador clicar noutro subprocesso.
4. O renderizador de Sessões só pode atuar quando a aba **Sessões** estiver realmente ativa.
5. O split ativo/inativo deve vir do backend, igual ao padrão da Entidade.
6. O card **Sessões do sidebar** deve renderizar apenas sessões ativas.
7. O card **Sessões inativas** deve renderizar apenas sessões inativas.
8. O card **Sessões inativas** deve permanecer visível mesmo vazio.
9. Os blocos antigos V15, V18, V20, V21 e V22 não podem continuar a observar/mexer no DOM.
10. A ação **Editar** deve usar `sidebar_section_edit_key`, sem `dynamic_process_section`.
<!-- APPGENESIS_SESSOES_CONTROLADOR_UNICO_V23_END -->

<!-- APPGENESIS_SESSOES_INATIVAS_ACOES_VISIVEIS_V24_START -->
## Regra para ações visíveis nas Sessões inativas

Na aba **Sessões**:

1. O bloco **Sessões inativas** deve mostrar ações visíveis.
2. Cada linha inativa deve apresentar, no mínimo:
   - ação **Visualizar**;
   - ação **Editar**.
3. Os botões não podem aparecer vazios.
4. As ações de inativas devem usar o mesmo padrão visual das ações de ativas.
5. O botão **Editar** de uma sessão inativa deve continuar usando `sidebar_section_edit_key`.
6. Não usar `dynamic_process_section` nas ações da aba Sessões.
<!-- APPGENESIS_SESSOES_INATIVAS_ACOES_VISIVEIS_V24_END -->

<!-- APPGENESIS_SESSOES_SERVER_RENDER_IGUAL_ENTIDADE_V25_START -->
## Regra definitiva: Sessões igual ao subprocesso Entidade

A aba **Sessões** deve seguir o mesmo procedimento do subprocesso **Entidade**.

Fluxo obrigatório:

1. A ação **Editar** navega para `/users/new` com:
   - `menu=administrativo`;
   - `admin_tab=sessoes`;
   - `sidebar_sections_tab=sessoes`;
   - `sidebar_section_edit_key=<key>`.
2. O `page_handler.py` carrega `sidebar_section_edit_data` no backend.
3. O template `new_user.html` renderiza o formulário de edição diretamente no HTML, como acontece com `entity_edit_data`.
4. O formulário envia para `/settings/menu/sidebar-section-save`.
5. O backend grava no BD/JSON `sidebar_menu_settings.menu_config.sidebar_sections`.
6. Depois do commit, redireciona para a aba **Sessões**.
7. O backend separa e entrega:
   - `active_sidebar_sections`;
   - `inactive_sidebar_sections`.
8. O template renderiza diretamente:
   - card de criar/editar sessão;
   - card **Sessões do sidebar**;
   - card **Sessões inativas**.
9. JavaScript não pode reconstruir listas nem formulários de Sessões.
10. JavaScript só pode atuar em comportamento auxiliar, como visualizar detalhes ou controlar visibilidade da aba.
<!-- APPGENESIS_SESSOES_SERVER_RENDER_IGUAL_ENTIDADE_V25_END -->

<!-- APPGENESIS_SESSOES_CORRIGIR_ATIVOS_SPLIT_BACKEND_V26_START -->
## Correção do split backend das Sessões

Na aba **Sessões**, as listas devem ser separadas no backend antes do template.

Regras:

1. Recalcular sempre `active_sidebar_sections` e `inactive_sidebar_sections` a partir da configuração normalizada.
2. Uma sessão deve ser considerada inativa quando:
   - `is_active` for `false`; ou
   - `status` for `inativo`.
3. Uma sessão deve ser considerada ativa quando:
   - `is_active` for `true`; ou
   - `status` for `ativo`; ou
   - não existir estado explícito de inativo.
4. O template não deve depender de JavaScript para reconstruir as linhas.
5. O card **Sessões do sidebar** deve mostrar todas as sessões ativas.
6. O card **Sessões inativas** deve mostrar apenas as sessões inativas.
<!-- APPGENESIS_SESSOES_CORRIGIR_ATIVOS_SPLIT_BACKEND_V26_END -->

<!-- APPGENESIS_SESSOES_REEXIBIR_CRIAR_AO_RETORNAR_V27_START -->
## Regra de persistência visual do card Criar sessão

Na aba **Sessões**:

1. O card de criação/edição `admin-sidebar-sections-form-card` deve permanecer visível sempre que a aba **Sessões** estiver ativa.
2. Ao alternar para Entidade, Utilizador ou Menu, os cards de Sessões podem ser ocultados.
3. Ao retornar para Sessões, devem reaparecer juntos:
   - `admin-sidebar-sections-form-card`;
   - `admin-sidebar-sections-card`;
   - `admin-sidebar-sections-inactive-card`.
4. O card de criação não deve depender de reconstrução por JavaScript.
5. O JavaScript só pode controlar visibilidade, sem recriar listas, formulários ou linhas.
6. Não usar `MutationObserver` para este comportamento.
<!-- APPGENESIS_SESSOES_REEXIBIR_CRIAR_AO_RETORNAR_V27_END -->

<!-- APPGENESIS_SESSOES_FLUXO_NATIVO_IGUAL_ENTIDADE_V30_START -->
## Regra definitiva: Sessões no fluxo nativo igual ao subprocesso Entidade

A aba **Sessões** deve seguir o mesmo padrão de renderização da aba **Entidade**.

Regras obrigatórias:

1. O template só deve renderizar os cards de Sessões quando `admin_tab == "sessoes"`.
2. Não usar `data-admin-tab-pane="sessoes"` como mecanismo paralelo de visibilidade.
3. Não usar JavaScript para forçar aparecer/desaparecer o card **Criar sessão**.
4. O card **Criar sessão** deve existir no HTML apenas quando a aba Sessões for carregada pelo backend.
5. Ao navegar para Entidade/Menu/Utilizador, os cards de Sessões não devem existir no HTML da resposta.
6. Ao voltar para Sessões, o backend deve renderizar novamente:
   - `admin-sidebar-sections-form-card`;
   - `admin-sidebar-sections-card`;
   - `admin-sidebar-sections-inactive-card`.
7. O JavaScript de Sessões só pode tratar ação auxiliar de visualizar detalhes.
8. As listas de sessões ativas e inativas devem ser renderizadas pelo template com dados do backend.
9. A ação **Editar** deve navegar com `sidebar_section_edit_key`, igual ao fluxo da Entidade com `entity_edit_id`.
10. Não usar `MutationObserver` no subprocesso Sessões.
<!-- APPGENESIS_SESSOES_FLUXO_NATIVO_IGUAL_ENTIDADE_V30_END -->

<!-- APPGENESIS_SESSOES_NOVA_SESSAO_HEADER_TOGGLE_V31_START -->
## Regra definitiva: componente reutilizável do botão inline de criação no cabeçalho do cartão ativo

Mockup aprovado pelo utilizador para o subprocesso Sessões (botão
`+ Nova sessão`) e generalizado como componente `app_shell` reutilizável por
qualquer subprocesso administrativo. Esta regra **substitui, apenas para os
subprocessos que ativam `create_toggle_in_active_header=True`**, qualquer
regra anterior que exija o botão de criação numa faixa/card isolado acima das
tabelas (inclui, entre outras, `APPGENESIS_CREATE_ENTRY_BLOCK_RULE_V1`,
`APPGENESIS_CREATE_CARD_STANDARD_V4` e o item 3 de
`APPGENESIS_SESSOES_FLUXO_NATIVO_IGUAL_ENTIDADE_V30`, que proíbe JavaScript
para mostrar/esconder o card Criar). Todas essas regras **continuam válidas
para os subprocessos que não ativam o campo** — hoje: Entidade, Utilizador e
Contas (ver mapeamento de compatibilidade abaixo).

Arquivos do componente (pasta dedicada, sem lógica de negócio):

- `templates/macros/app_shell/admin_subprocess_inline_create_v1.html` —
  macro `render_admin_subprocess_inline_create_button(config)`, sem hardcode
  de subprocesso; lê `key` e `create_title` do próprio `AdminSubprocessConfig`.
- `static/css/modules/app_shell/admin_subprocess_inline_create_v1.css` —
  estilos do botão e das regras de layout do cabeçalho, com seletor opt-in
  `[data-admin-subprocess-inline-create-enabled="1"]` (nunca
  `[data-admin-subprocess="<key>"]` fixo).
- `static/js/modules/app_shell/admin_subprocess_inline_create_v1.js` —
  `instalarAdminSubprocessInlineCreateV1()`, delegado em `document`,
  idempotente, lê a `key` do próprio botão clicado; se o `<summary>` original
  não existir, regista um `console.warn` controlado e não quebra a página.

Regras obrigatórias:

1. O card isolado de criação (`render_admin_subprocess_form`, `<section
   data-admin-subprocess="{{ key }}" data-admin-subprocess-role="form">`)
   continua a existir no DOM e a conter o `<details
   class="admin-subprocess-create-collapse-v1">`/`<summary>`/`<form>`
   originais, sem nenhuma lógica duplicada.
2. Quando esse `<details>` está fechado, o card isolado fica com
   `display: none !important`, sem ocupar espaço vazio no topo — regra CSS
   com seletor
   `[data-admin-subprocess-inline-create-enabled="1"].appgenesis-process-action-card-v1:has(.admin-subprocess-create-collapse-v1:not([open]))`.
   O atributo `data-admin-subprocess-inline-create-enabled="1"` só é
   renderizado (em ambos os cards, form e active-table) quando
   `state.config.create_toggle_in_active_header` é `True`.
3. O gatilho visível é um botão `admin-subprocess-inline-create-btn-v1`
   (macro `render_admin_subprocess_inline_create_button`) renderizado dentro
   do cabeçalho do cartão ativo (`render_admin_subprocess_table`), ao lado do
   título, controlado por `AdminSubprocessConfig.create_toggle_in_active_header`.
   O texto do botão vem sempre de `config.create_title` — nunca hardcoded no
   template ou no JS.
4. Esse botão **não implementa um mecanismo de visibilidade paralelo**: ele
   apenas sintetiza um clique (`summary.click()`) no `<summary>` nativo já
   existente, delegando ao mesmo `<details>`/`<summary>` a decisão de abrir
   ou fechar — por isso não conflita com a proibição de "forçar
   aparecer/desaparecer via JavaScript" de regras anteriores, que visava
   impedir mecanismos paralelos (classes no `<body>`, `MutationObserver`,
   reconstrução de DOM), não a delegação de clique ao próprio elemento nativo.
5. Este comportamento é ativado exclusivamente por
   `create_toggle_in_active_header=True` em `AdminSubprocessConfig`
   (`appgenesis/admin_subprocesses/registry.py`), por subprocesso. Configs
   atuais com o campo ativo: `sessoes`, `menu`, `perfil_de_autorizacao`,
   `utilizador`. Não ativos (e porquê):
   - `entidade`: o card de criação ainda é HTML legado (`create-entity-card`
     em `templates/new_user.html`), sem `data-admin-subprocess`/
     `admin-subprocess-create-collapse-v1` — o botão inline não encontraria o
     `<summary>` original. Requer migrar o card de criação para o macro
     genérico antes de ativar o campo.
   - `contas`: `enabled=False`, `migration_status="legacy_pending"`, sem
     `save_endpoint` — subprocesso desativado.
   - `utilizador`: card de criação (`create-user-card`) continua HTML legado
     (não usa `render_admin_subprocess_form`), mas recebeu manualmente
     `data-admin-subprocess="utilizador"`, `data-admin-subprocess-role="form"`
     e a classe `admin-subprocess-create-collapse-v1` no `<details
     id="create-user-collapse">`, o suficiente para o botão inline e o gatilho
     `summary.click()` funcionarem sem migrar o card inteiro para o macro
     genérico. Ver regra `APPGENESIS_UTILIZADOR_INVITE_LINK_HEADER_V1` abaixo
     para a ação inline adicional específica deste subprocesso.
6. Não criar novo endpoint, nova rota ou nova lógica de submissão — o
   `<form>`/`save_endpoint` original permanece inalterado.
7. Continua proibido `MutationObserver` para este comportamento.
8. **Crítico:** no macro (`render_admin_subprocess_table`), o `<h2>` e o
   `<button data-admin-subprocess-inline-create>` devem ser renderizados como
   filhos diretos irmãos do `<section data-admin-subprocess="{{ key }}">` —
   **nunca envolvidos juntos num `<div>` wrapper**. A função genérica
   `resolveDirectCardTitle` (`static/js/modules/process_shell_runtime_v1.js`)
   só reconhece o título quando o `<h2>` é filho direto do card; envolvê-lo
   num wrapper quebra a deteção, o que por sua vez impede
   `enhanceSearchableTableCards` de construir o cabeçalho/pesquisa para esse
   card. `ensureCardHeaderStructure` (subprocess-agnostic) localiza o botão
   inline (via `data-admin-subprocess-inline-create`) como filho direto do
   card e reposiciona-o dentro do `.appgenesis-card-header-v1` construído em
   runtime, logo depois do título — mantendo o título sem `flex-grow`
   (regra CSS `[data-admin-subprocess-inline-create-enabled="1"] >
   .appgenesis-card-header-v1 h2`) e usando `margin-right: auto` no botão
   para empurrar a pesquisa para a direita.
9. Novos subprocessos compatíveis (card de criação já no macro genérico, com
   `data-admin-subprocess`/`admin-subprocess-create-collapse-v1`) podem
   ativar o padrão apenas definindo `create_toggle_in_active_header=True` no
   respetivo `AdminSubprocessConfig` — nenhuma alteração de template, CSS ou
   JS é necessária por subprocesso.
<!-- APPGENESIS_SESSOES_NOVA_SESSAO_HEADER_TOGGLE_V31_END -->

<!-- APPGENESIS_ADMIN_SUBPROCESS_STATUS_DOT_V1_START -->
## Regra definitiva: indicador global (ponto verde/vermelho) nos cartões ativos/inativos

Padrão visual global e automático para todo cartão de tabela de subprocesso
administrativo, **não específico de nenhum subprocesso**. Nasceu no
subprocesso Sessões e foi generalizado nesta regra.

1. `render_admin_subprocess_table` (`templates/macros/admin_subprocess.html`)
   já renderiza, incondicionalmente, `data-admin-subprocess-status="{{
   status_value }}"` no `<section>` de qualquer cartão de tabela — não é um
   campo opt-in, logo o indicador visual se aplica automaticamente a
   qualquer subprocesso que reutilize esse macro, inclusive futuros.
2. O indicador é implementado em CSS puro (`h2::before`) em
   `static/css/modules/app_shell/shell_layout_v1.css`, com seletor **global**
   `.admin-subprocess-table-card-v1[data-admin-subprocess-status="..."]
   h2::before` — nunca `[data-admin-subprocess="<key>"]`. Não recriar regras
   específicas por subprocesso para este ponto; qualquer novo subprocesso
   deve ser coberto apenas por já reutilizar o macro/classe existentes.
3. `AdminSubprocessConfig.active_value`/`inactive_value`
   (`appgenesis/admin_subprocesses/models.py`) tem dois vocabulários em uso:
   `"ativo"`/`"inativo"` (maioria dos subprocessos) e `"active"`/`"inactive"`
   (Entidade, Utilizador). O seletor CSS cobre ambos os valores — ao criar
   um novo subprocesso, reutilizar um destes dois vocabulários já cobertos
   em vez de introduzir um terceiro valor sem atualizar o CSS.
4. Cores vêm dos tokens já existentes `--app-shell-success-v1` (ativo) e
   `--app-shell-danger-v1` (inativo) — não hardcodar valores de cor novos.
5. O `<h2>` continua filho direto do `<section>` do cartão (ver regra do
   botão inline acima); o `::before` vive dentro do próprio `<h2>`, portanto
   não é afetado por `ensureCardHeaderStructure` reposicionar o `<h2>`
   dentro de `.appgenesis-card-header-v1` em runtime, nem conflita com o
   botão inline de criação (que fica ao lado do título, nunca antes dele).
<!-- APPGENESIS_ADMIN_SUBPROCESS_STATUS_DOT_V1_END -->

<!-- APPGENESIS_UTILIZADOR_INVITE_LINK_HEADER_V1_START -->
## Regra definitiva: ações inline adicionais no cabeçalho do card ativo (genérico) + botão "Gerar link de convite" do Utilizador

Subprocessos administrativos podem ter, além do botão "+ Criar X", outras
ações inline adicionais no cabeçalho do card ativo, reaproveitando um
mecanismo genérico — sem duplicar endpoint/regra de negócio da ação movida.

1. Marcador genérico e reutilizável: qualquer filho direto do `<section>`
   do card marcado com `data-admin-subprocess-inline-action="1"` é
   reposicionado por `ensureCardHeaderStructure`
   (`static/js/modules/process_shell_runtime_v1.js`) para dentro de
   `.appgenesis-card-header-v1`, logo após o botão de criação inline (ou
   após o `<h2>`, se não houver botão de criação) e antes da área de
   pesquisa. Não define comportamento de clique — só reposiciona
   visualmente; a lógica de clique de cada ação continua onde já estava.
2. Este marcador é **genérico e opt-in por elemento**, não por
   `AdminSubprocessConfig` — não foi adicionado nenhum novo campo ao
   dataclass. Um subprocesso só o usa se, e apenas se, tiver de fato uma
   ação inline adicional própria; não é um contrato que todo subprocesso
   precisa preencher.
3. Primeiro (e até agora único) consumidor: botão "Gerar link de convite"
   do subprocesso Utilizador. Este botão já existia (endpoint/lógica 100%
   client-side, sem fetch — ver `setupCreateUserGenerateLinkShortcut` em
   `static/js/new_user.js`) dentro de `#create-user-card`. Não foi criado
   nenhum endpoint nem regra de negócio nova; apenas reposicionado.
4. Por quê a relocação física (e não apenas um botão-proxy que dispara
   `.click()` no original, ao contrário do padrão usado para "+ Criar"):
   `#create-user-card` recebeu `data-admin-subprocess-inline-create-enabled="1"`
   (necessário para esconder a faixa isolada de criação, mesmo padrão de
   Sessões/Menu) e por isso fica `display:none !important` sempre que o
   `<details id="create-user-collapse">` estiver fechado (regra genérica em
   `admin_subprocess_inline_create_v1.css`). Um proxy que apenas clicasse no
   botão original não resolveria isso: o botão real (e o slot de saída do
   link gerado) continuariam fisicamente dentro de um ancestral escondido
   por padrão. Por isso o botão e o slot foram *movidos* (não clonados) para
   fora de `#create-user-card`.
5. Mecanismo: o botão e o slot de saída (`.entity-create-link-slot`) nascem
   no HTML (`templates/new_user.html`) logo após
   `{{ render_admin_subprocess_tables(admin_subprocess_user_state) }}`,
   ocultos (`hidden`) para evitar flash de posição errada. Duas funções
   idempotentes em `static/js/new_user/11_admin_users.js`
   (`relocateUtilizadorInviteLinkButtonV1`/`relocateUtilizadorInviteLinkSlotV1`)
   os movem como filhos diretos de `#admin-users-created-card` (o card ativo
   de Utilizador) e removem o `hidden`: o botão antes de
   `enhanceProcessShellTables(document)` rodar (para `ensureCardHeaderStructure`
   já o encontrar com `data-admin-subprocess-inline-action="1"`), o slot
   depois (para ser inserido logo após o `.appgenesis-card-header-v1` já
   construído). `setupCreateUserGenerateLinkShortcut()` continua sendo a
   única função dona do clique/lógica — nada foi duplicado.
6. Estilo: a classe `.admin-subprocess-inline-action-btn-v1`
   (`static/css/modules/app_shell/admin_subprocess_inline_create_v1.css`)
   é genérica/reutilizável (forma pill, hover, `focus-visible`) e se soma —
   não substitui — à classe já existente `.entity-create-link-shortcut`
   (`static/css/new_user/01_base_layout.css`, dona de altura/padding/borda). A classe
   `.action-btn-secondary` (preenchimento cinza sólido) foi removida deste
   botão especificamente para obter o visual "outline" pedido; o botão
   "Copiar" dentro do slot mantém `.action-btn-secondary` normalmente.
7. Regras antigas que dependiam da posição anterior do botão dentro de
   `#create-user-card`/`.appgenesis-process-action-toolbar-v1` foram
   removidas (não deixadas como código morto): seletor
   `#create-user-card .entity-create-link-shortcut`/`.action-btn-secondary`
   e o bloco `APPGENESIS_USER_CREATE_HIDE_LINK_BUTTON_V1` em
   `process_shell_runtime_v1.css`, e o seletor de sibling
   `.entity-create-toolbar .entity-create-collapse[open] + .entity-create-link-shortcut`
   em `new_user.css`. Consequência aceita e intencional: o botão "Gerar link
   de convite" deixa de se esconder quando o formulário de criação está
   aberto — no cabeçalho ele é uma ação permanente, igual ao "+ Criar
   utilizador", que também nunca se esconde nesse estado.
<!-- APPGENESIS_UTILIZADOR_INVITE_LINK_HEADER_V1_END -->

<!-- APPGENESIS_ADMIN_SUBPROCESS_CONFIG_BASE_V1_START -->
## Motor reutilizável de subprocessos administrativos

A partir desta configuração, todo subprocesso administrativo deve seguir o contrato comum `AdminSubprocess`.

Arquivos principais:

- `appgenesis/admin_subprocesses/models.py`
- `appgenesis/admin_subprocesses/registry.py`
- `appgenesis/admin_subprocesses/service.py`
- `appgenesis/admin_subprocesses/repositories/base.py`
- `templates/macros/admin_subprocess.html`
- `static/css/modules/admin_subprocesses_v1.css`
- `static/js/modules/admin_subprocesses_v1.js`

Configurações atribuídas inicialmente:

- `entidade`: subprocesso de referência, mantendo o padrão atual server-render.
- `sessoes`: próximo subprocesso a migrar para o padrão nativo reutilizável.
- `utilizador`, `menu` e `contas`: registados como `legacy_pending` para migração posterior.

Regras obrigatórias:

1. URL define `admin_tab` e o parâmetro de edição.
2. Registry identifica a configuração do subprocesso.
3. Repository carrega dados da origem correta.
4. Service monta `AdminSubprocessState`.
5. Template/macro renderiza criar, editar, ativos e inativos.
6. Endpoint grava e redireciona para o `admin_tab` correto.
7. JavaScript não renderiza listas, formulários ou cards.
8. JavaScript só pode executar ações auxiliares.
9. Novos subprocessos devem ser criados adicionando uma configuração no registry e, quando necessário, um repository.
<!-- APPGENESIS_ADMIN_SUBPROCESS_CONFIG_BASE_V1_END -->

<!-- APPGENESIS_CORRIGIR_ORDEM_ABAS_SESSOES_ADMIN_SUBPROCESS_V4_START -->
## Ordem definitiva da aba Sessões

Na aba **Sessões**, a ordem visual correta é:

1. Primeiro o card central de ABAS (`menu-tabs-card`);
2. Depois o bloco do subprocesso renderizado por `render_admin_subprocess_state(admin_subprocess_state)`;
3. Nenhum bloco de Sessões pode ficar antes do card de ABAS;
4. Não devem existir sections manuais antigas com:
   - `admin-sidebar-sections-form-card`;
   - `admin-sidebar-sections-card`;
   - `admin-sidebar-sections-inactive-card`;
   - classes `appgenesis-sessoes-*`;
5. A renderização de Sessões deve depender de `admin_tab == "sessoes"` e `admin_subprocess_state`.
<!-- APPGENESIS_CORRIGIR_ORDEM_ABAS_SESSOES_ADMIN_SUBPROCESS_V4_END -->

<!-- APPGENESIS_CORRIGIR_ORDEM_ABAS_SESSOES_ADMIN_SUBPROCESS_V5_START -->
## Ordem definitiva da aba Sessões

Na aba **Sessões**, a ordem visual correta é:

1. Primeiro o card central de ABAS (`menu-tabs-card`);
2. Depois o bloco do subprocesso renderizado por `render_admin_subprocess_state(admin_subprocess_state)`;
3. Nenhum bloco manual antigo de Sessões pode ficar antes do card de ABAS;
4. Não devem existir sections manuais antigas com:
   - `admin-sidebar-sections-form-card`;
   - `admin-sidebar-sections-card`;
   - `admin-sidebar-sections-inactive-card`;
   - classes `appgenesis-sessoes-*`;
5. A renderização de Sessões deve depender de `admin_tab == "sessoes"` e `admin_subprocess_state`.
<!-- APPGENESIS_CORRIGIR_ORDEM_ABAS_SESSOES_ADMIN_SUBPROCESS_V5_END -->

<!-- APPGENESIS_UNIFIED_SUBMENU_TABS_V1_START -->
## Regra definitiva: Abas e Cards Orientados pelo Backend

Todo processo ou menu que possui abas superiores deve seguir obrigatoriamente a arquitetura unificada orientada pelo backend:

1. As abas do menu ativo devem ser resolvidas pelo backend (usando `resolve_process_tabs_v1`) e renderizadas diretamente no Jinja2 template dentro do elemento `#submenu-items`.
2. O JavaScript não deve destruir ou recriar os elementos do menu sob `#submenu-items` se eles já vierem renderizados do backend e corresponderem às abas configuradas.
3. A visibilidade inicial dos cards e tabelas na primeira pintura (first paint) deve ser definida pelo backend usando o atributo `style="display: none;"` baseado no parâmetro `initial_menu_target`.
4. Os cards dinâmicos do processo (`#dynamic-process-card`, `#dynamic-process-active-card`, `#dynamic-process-inactive-card`) e os cards nativos do subprocesso só devem ser exibidos se fizerem parte da aba atualmente ativa.
5. Após ações de guardar ou eliminar dados de processos dinâmicos ou nativos, o redirecionamento pós-save deve conter os parâmetros corretos (`menu`, `target`, `dynamic_process_section`) para retornar o utilizador à aba exata em que se encontrava, preservando a coerência visual e evitando dupla navegação.
<!-- APPGENESIS_UNIFIED_SUBMENU_TABS_V1_END -->

<!-- APPGENESIS_SUBPROCESS_GROUP_VISIBILITY_V1_START -->
## Regra definitiva: Agrupamento de Cards de Subprocesso Nativo

Todo subprocesso nativo que usa o macro `render_admin_subprocess_state` deve ter os seus cards (formulário, tabela ativa, tabela inativa) tratados como **grupo** pelo JavaScript:

1. **`process_tabs.py`**: A aba principal do subprocesso deve apontar para o `default_target` do `AdminSubprocessConfig` (ex: `#auth-profile-card`), não para o card da tabela ativa (ex: `#auth-profile-active-card`). O `default_target` é o card que contém o accordion de criação.

2. **`getAdminSubprocessKeyByTargetV1`** em `static/js/new_user/07_navigation.js`: Todos os targets nativos do subprocesso (card principal, form-card, active-card, inactive-card) devem estar no `targetMap`, retornando a `key` do `AdminSubprocessConfig` (ex: `"perfil_de_autorizacao"`). Para subprocessos dentro do mesmo menu (como `sessoes` e `menu`), cada um tem a sua própria chave para que o JS possa distingui-los.

3. **`supportsStructuredAdminGroups`** em `applyContentForMenuTarget`: O `menuKey` do subprocesso (o menu pai, ex: `"perfil_de_autorizacao"`) deve estar incluído nesta condição. Subprocessos filhos no mesmo menu partilham o mesmo `menuKey` mas têm `data-admin-subprocess` distintos.

4. **`normalizeSubmenuTargetAlias`** em `static/js/new_user/07_navigation.js`: Os targets de tabela (active-card, inactive-card) e de edição (form-card) devem ser alias do `default_target` para que a aba correta fique ativa no submenu quando qualquer um desses cards é visível.

5. **`menuConfig`**: Se o subprocesso é nativo (não está em `sidebarMenuSettings`), o `menuConfig` deve ser inicializado explicitamente após `mergeDynamicProcessMenus()` verificando `visibleSidebarMenuKeys` ou a presença dos cards no DOM.

6. **`_build_*_return_url`** no backend: A URL de retorno pós-save deve apontar para o `default_target` do subprocesso, não para o card da tabela ativa. Isso garante que a aba principal é seleccionada após guardar.

### Subprocessos nativos actuais e os seus targets:

| Subprocesso (config key) | `default_target` | `menu_scope` | `menuConfig` key |
|---|---|---|---|
| `sessoes` | `admin-sidebar-sections-card` | `administrativo,sessoes` | `sessoes` (via sidebarMenuSettings) |
| `perfil_de_autorizacao` | `auth-profile-card` | `perfil_de_autorizacao` | inicializado por APPGENESIS_AUTH_PROFILE_MENUCONFIG_INIT_V1 |
| `menu` | `menu-subprocess-card` | `administrativo,sessoes` | `sessoes` (via sidebarMenuSettings) |
| `entidade` | `create-entity-card` | `administrativo` | `administrativo` (via sidebarMenuSettings) |

**Nota:** Quando dois subprocessos partilham o mesmo `menu_scope` (ex: `sessoes` e `menu`), o macro `admin_subprocess.html` usa a lista de targets do config (`default_target`, `edit_target`, `active_card_id`, `inactive_card_id`) para determinar se o subprocesso está activo. Apenas os cards do subprocesso cujos targets correspondem ao `initial_menu_target` ficam visíveis no servidor. O JavaScript usa o `data-admin-subprocess` (= `config.key`) para o agrupamento correcto.

### Proibido:
- Apontar a aba principal para `*-active-card` ou `*-inactive-card` (reservados para as tabelas).
- Usar `_build_*_return_url` para forçar o redirect para `*-active-card` quando o `default_target` é suficiente.
- Criar patches visuais específicos por processo quando a regra de agrupamento padrão resolve.
<!-- APPGENESIS_SUBPROCESS_GROUP_VISIBILITY_V1_END -->

<!-- APPGENESIS_UI_DIALOG_AND_FIELD_SOURCE_RULE_V1_START -->
## Regra global: validações UI e fonte única de campos configuráveis

Sempre que uma validação ou mensagem de erro precisar ser mostrada na UI do AppGenesis:

1. Não usar `alert()` nem `window.alert()` no fluxo final entregue ao utilizador.
2. Usar um dialog/modal reutilizável do sistema, preferencialmente via módulo partilhado.
3. O dialog deve abrir centrado, bloquear a interação de fundo e ter pelo menos título, mensagem e botão de confirmação.
4. A regra vale para managers de listas configuráveis, abas configuráveis do processo e subprocessos administrativos.

Sempre que uma área depender de “campos disponíveis” derivados de “Campos adicionais”:

1. A fonte de verdade deve ser única e partir da configuração persistida do próprio processo.
2. É proibido manter listas paralelas desalinhadas entre:
   - `Campos criados`;
   - selects de `campos disponíveis`;
   - `process_visible_fields`;
   - `process_visible_field_rows`;
   - renderização final do processo.
3. Depois de criar, editar, remover ou reordenar um campo adicional, os consumidores dependentes devem reconstruir as opções a partir do resolver partilhado.
4. A correção deve ser reutilizável para processos atuais e futuros, sem branch específica por menu.
<!-- APPGENESIS_UI_DIALOG_AND_FIELD_SOURCE_RULE_V1_END -->

<!-- APPGENESIS_DYNAMIC_RENDER_FIELDS_RULE_V1_START -->
## Regra para renderização de campos dinâmicos configurados

Nos processos dinâmicos e subprocessos admin que renderizam campos vindos de configuração:

1. O renderer não pode decidir o tipo do campo apenas por `label`, `field_key` ou fallback visual.
2. Todo campo configurado em `process_visible_field_rows` deve ser enriquecido com os metadados completos de `Campos adicionais`.
3. O enriquecimento deve incluir, no mínimo:
   - `field_type`
   - `required`
   - `size`
   - `list_source_type`
   - `manual_list_key`
   - `automatic_source_process_key`
   - `automatic_source_section_key`
   - `automatic_source_field_key`
   - `automatic_only_active`
   - `options` resolvidas
4. Campo com `field_type = list` deve renderizar sempre como `select`, mesmo quando ainda não existirem opções.
5. É proibido fazer fallback para `input text` quando o campo está configurado como lista.
6. Listas manuais e automáticas devem usar resolver reutilizável central, sem hardcode por processo ou por campo.
7. Se a definição completa do campo existir em `Campos adicionais`, o renderer deve respeitá-la antes de qualquer fallback legado.
<!-- APPGENESIS_DYNAMIC_RENDER_FIELDS_RULE_V1_END -->

## Estratégia proporcional de validação

Os testes devem ser proporcionais ao risco e ao escopo da alteração.

### Durante a implementação

1. Executar primeiro verificações estáticas:
   - node --check para JavaScript;
   - python -m py_compile para Python;
   - git diff --check.

2. Executar somente os testes diretamente relacionados com os ficheiros e fluxos alterados.

3. Durante a correção, usar `pytest -x` para parar na primeira falha.

4. Depois da correção, executar o conjunto focado completo sem `-x`.

5. Não executar a suíte completa a cada subetapa.

### Navegador

Executar Selenium somente quando houver alteração em:

- comportamento JavaScript;
- HTML;
- navegação;
- abertura/fecho de componentes;
- layout ou responsividade.

Não repetir Selenium quando o código funcional relacionado não mudou.

Para mudanças funcionais sem layout, usar um viewport desktop representativo.

Para mudanças visuais, validar desktop e mobile.

Usar quatro breakpoints somente na conclusão de uma refatoração visual ampla.

### Suíte completa

Executar a suíte completa somente:

- no final de uma etapa grande;
- antes de preparar commit/release;
- após alterações em core compartilhado;
- após alterações de navegação, autenticação, permissões ou multi-tenant.

### Testes preexistentes ou instáveis

Não investigar repetidamente testes conhecidos como preexistentes e fora do escopo.

Registar:

- nome do teste;
- erro;
- ficheiro envolvido;
- motivo pelo qual não está relacionado com o diff.

Não corrigir nem bloquear a tarefa sem relação comprovada.

### Processos presos

- Não deixar pytest ou Selenium executar indefinidamente.
- Verificar o progresso quando ultrapassar o tempo habitual do grupo.
- Encerrar somente o processo pertencente à tarefa quando estiver comprovadamente preso.
- Não executar grupos de integração/Selenium em paralelo quando compartilham banco ou navegador.

### Critério de parada

Quando os testes focados, verificações estáticas e a validação necessária do navegador passarem:

- atualizar AGENT_HANDOFF.md;
- apresentar o relatório;
- parar.

Não continuar criando testes ou investigando áreas fora do escopo sem autorização.

## 17) Premissa: abas e campos de Meus dados são configuráveis (não fixos)

Decisão do projeto (validada pelo utilizador):

1. As abas de **Igreja › Meus dados** (ex.: Dados pessoais, Dados de morada, Dados de treinamento) NÃO devem ser fixas no código. Devem ser criadas na configuração do processo:
   - Editor do processo: `Igreja › Sessões › Menu › Editar processo: Meus dados`.
   - Aba **Campos adicionais**: criar campo com `Tipo do campo = Cabeçalho (aba)`. Cada cabeçalho é uma aba.
   - Aba **Configuração dos campos**: atribuir o cabeçalho a cada campo via `Cabeçalho do campo`.
2. Os cabeçalhos configurados chegam ao front-end como `profilePersonalSections` (já existe). A lista de abas e os blocos devem sair daí.
3. Não acrescentar abas hardcoded em `process_menu_config_builder_v1.js` (ex.: `Dados de morada`, `Dados de Treinamento`). Remover as que existirem quando a configuração estiver completa.
4. Antes de remover uma aba fixa, garantir que os seus campos existem como campos configuráveis do processo `meu_perfil` (`MENU_MEU_PERFIL_FIELD_OPTIONS` em `appgenesis/services/process_settings/normalizers.py`). Hoje morada (morada, cidade, freguesia, código postal) e treinamento NÃO são campos configuráveis; enquanto não forem, a remoção quebra o acesso a esses dados.
5. Campos de Dados pessoais devem respeitar a ordem da configuração. Estado atual: Nome, Telefone, Email, Data de nascimento, Género (ver `static/css/new_user/08_admin_forms_buttons.css`, regra `.personal-grid > .field` com `order`).

### Fases (ordem obrigatória)
- Fase 1 (concluída): tornar morada e treinamento campos configuráveis do processo `meu_perfil` (backend `profile_handlers.py` + `services/profile.py` + opções em `normalizers.py`).
- Fase 2 (concluída): renderizar abas e blocos a partir de `profilePersonalSections` (cabeçalhos configurados), com cada bloco a conter os campos atribuídos ao cabeçalho.
- Fase 3 (concluída): removidas as abas fixas de morada/treinamento em `process_menu_config_builder_v1.js`, os cartões `perfil-morada-card` e `dados-treinamento-card` de `new_user.html`, as rotas `/users/profile/address` e `/users/profile/training` (e o domínio associado). Morada e treinamento são gravados pelo formulário `/users/profile/personal`.

### Proibido
- Adicionar nova aba fixa de Meus dados sem passar pela configuração de Cabeçalho (aba).
- Remover cartões de morada/treinamento antes da Fase 1 estar concluída.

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

## Regra de acesso: funções administrativas (sempre ligada, para todos)

> **Nomes das abas trocados (só texto).** Em Administrativo, a aba com chave `perfil_de_autorizacao` (perfis: menu, ações, Condição, Objeto; dados em `authorization_profile_fields`) mostra **"Funções administrativas"**, e a aba com chave `funcoes_administrativas` (funções: grupos de perfis atribuídos ao utilizador; dados em `authorization_functions`) mostra **"Perfil de autorização"**. Chaves, dados, código e o resto desta secção continuam com os nomes técnicos antigos. Textos: `services/process_tabs.py` e `static/js/modules/process_menu_config_builder_v1.js`. O interior das abas (títulos do `registry.py`, campos, mensagens) ainda usa os nomes antigos.

- **Todo o acesso passa por função, sem exceções.** A variável `APPGENESIS_ACCESS_FILTER_V1` foi retirada: o filtro está sempre ligado. O Owner também passa por função (a "Administrador (Owner)"); sem função atribuída não vê menus nem tem ações. Sem entidade selecionada, nada.
- **Só valem as funções atribuídas ao utilizador** (Administrativo › Utilizador › Funções administrativas, +/−), mais as funções automáticas (Dados Básicos). Ficam guardadas em cada função (`user_ids`) nos dados da entidade.
- O **Perfil no sistema** do utilizador já não atribui funções (sem funções atribuídas, o utilizador só tem Dados Básicos). Continua a decidir quem pode ser administrador de entidade: só `owner` ou `legado` com o menu Administrativo dado por função nessa entidade (`default` nunca).
- A função dá os **Perfis de autorização**; cada perfil dá um menu (ou "Todos os menus" de uma sessão) e as ações.
- Perfis Default criados pela 1000 (visibilidade "todas as entidades") valem nas outras entidades através das funções, mas **não aparecem** na lista Perfil de autorização dessas entidades (só na da 1000).
- **Função "Administrador (Owner)"** (`administrador_owner`, marcador `all_menus`): dá todos os menus da entidade onde está guardada, com todas as ações, só dentro dessa entidade (não é herdada). Criada pela migração `owneradmin01` e atribuída aos Owners com vínculo ativo. Não pode ser eliminada. **Owner novo:** a interface ainda não atribui a função; correr `python scripts/criar_funcao_administrador_owner_v1.py` (idempotente; serviço `services/owner_admin_function.py`).
- Admin de entidade (não owner) só vê, atribui e retira funções de membros (Perfil no sistema User) e só cria funções de membros. As funções de administrador guardadas na própria entidade (ex.: LEGADO) são responsabilidade dela: pode desativá-las, retirar-lhes perfis e removê-las; acrescentar perfis a uma função de administrador continua só do Owner. Funções herdadas do Owner, automáticas e `all_menus` não se removem.
- **Owner (entidade 1000) é o administrador de todo o sistema.** Cria e mantém as funções de sistema (SISTEMA Default), visíveis a todas as entidades.
- **Função "Dados Básicos"** (`dados_basicos`, marcador `base`; guardada na entidade 1000, SISTEMA Default): dá acesso aos dados básicos e pessoais do próprio utilizador (Meus dados, menu `meu_perfil`). É **automática**: vale para todos os utilizadores de todas as entidades sem atribuição (não usa `user_ids`, nunca aparece nas funções atribuíveis; na ficha do utilizador surge bloqueada, só leitura). Nas outras entidades aparece herdada (só leitura). Não pode ser eliminada nem gerida fora da 1000.
  - Criação/marcação: `ensure_dados_basicos_v1` em `services/dados_basicos.py` (idempotente). Se a 1000 já tem a função "Dados Básicos", só a marca como `base`, ativa e Default, mantendo os perfis; se não, cria-a com um perfil ativo Default de `meu_perfil` (reutiliza um existente ou cria "Dados Básicos" com Exibir + Editar). Não há migração nem script que a chame: corre-se à mão no servidor.
  - Código: `BASE_FUNCTION_KEY_V1` e `list_base_functions_v1` (`functions_repository.py`), `functions_for_user_v1` (`services/access_filter.py`).
  - *Pendente:* "só visualização para o Legado" ainda não está implementado (o perfil criado dá Exibir + Editar a todos).
- Funções por entidade (ex.: LEGADO da 1001) são criadas e mantidas pelo Owner ou pelo administrador da própria entidade, conforme a permissão.
- Código: `services/access_filter.py` (`functions_for_user_v1`), `functions_repository.py` (`list_assignable_functions_v1`, `get_user_function_keys_v1`, `set_user_function_keys_v1`).

## Campo preenchido com o utilizador logado (`auto_fill`)

- Campo adicional de texto com `"auto_fill": "utilizador_logado"` na `menu_config` do processo: o formulário mostra o nome do utilizador logado e o campo fica só leitura.
- O servidor grava sempre o nome do utilizador logado (ignora o valor enviado), nos processos por membro e nos registos por entidade.
- Uso atual: Geral › Ausências › Ausência › Nome do colaborador.
- Configura-se nos dados (ainda não há opção no editor do processo).

## Regra global: listas (campos `<select>`) em ordem alfabética A-Z

- Todo campo lista mostra as opções em ordem alfabética A-Z (sem distinguir maiúsculas nem acentos).
- Ficam no topo, na ordem original: a opção vazia ("Selecionar ...") e as especiais com valor `__...` (ex.: "Todos os perfis").
- Dentro de `<optgroup>` ordena-se cada grupo.
- Exceções: `<select data-appgenesis-keep-order>` (ordem com significado) e listas só de números (ex.: entradas por página 5/10/20/50).
- Aplicado no browser a todas as listas, também às preenchidas depois por JS: `static/js/new_user/16_ui_feedback.js` (`APPGENESIS_SELECT_ALPHABETICAL_V1`). Não ordenar à mão no servidor.

## Regra global: rodapé de paginação "Mais / Menos"

- Toda tabela ou lista paginada (administrativa, lista de processo ou editor de configuração) usa o rodapé "Mais / Menos": seletor 5/10/20/50 à esquerda, "Mais" e `[ visíveis / total ]` no centro, "Menos" à direita.
- Não criar paginação própria (setas, anterior/seguinte, números de página) nem sobrepor o CSS do rodapé por cartão.
- Nunca apagar o conteúdo do rodapé (`innerHTML = ""`); depois de redesenhar linhas, chamar `enhanceProcessShellTables(cartão)`.
- Especificação completa: `docs/specs/rodape-paginacao-mais-menos.md`.

## Regra global: Ocupação da linha nos formulários de processo

- Todo formulário de edição de processo (existente ou futuro, Meus dados incluído) distribui os campos pela **Ocupação da linha** da Configuração dos campos: grelha de 12 colunas; Padrão = 3 por linha; Linha N = linha N; cada linha divide a largura pelos campos visíveis dela (2 campos = metade cada).
- Só contam campos visíveis (aba ativa, sem os ocultos por Campos subsequentes). Não fixar `grid-template-columns` de 3 colunas num formulário de processo.
- Implementação única: `relayoutProcessGridV1` (`static/js/new_user/06_dynamic_process_card.js`). Especificação: `docs/specs/ocupacao-da-linha-v1.md`.

## Regra global: ID do utilizador por entidade

- O ID do utilizador mostrado no ecrã é sempre o da entidade ativa (`entity_users.id`, sequencial por entidade, repete-se entre entidades). `users.id` é só interno e nunca se mostra.
- Usar `current_user.entity_user_id` / `get_entity_user_number` e, em listas, a chave `entity_user_id`. Especificação: `docs/specs/id-utilizador-por-entidade-v1.md`.

## Regra global: Campos subsequentes com efeito Só leitura

- Cada regra de Campos subsequentes tem **Efeito**: `Mostrar campo` (padrão, mostra/oculta) ou `Só leitura` (o campo continua visível e não se edita). Aba só aceita Mostrar campo.
- Só leitura bloqueia quando a regra se cumpre no valor **gravado** e no valor **atual** do acionador. Para alterar, muda-se o acionador (ex.: Status sai de Concluído) e o campo liberta; voltar ao valor da regra bloqueia de novo e repõe o valor gravado. Registo novo nunca fica bloqueado.
- O servidor mantém sempre o valor gravado de um campo bloqueado (`get_readonly_process_targets_from_rules`). Regras Só leitura nunca ocultam campos nem apagam dados (Limpeza de dados ocultos ignora-as). Especificação: `docs/specs/regra-so-leitura-v1.md`.

## Regra global: Grupos de campos dentro da aba

- Para dividir uma aba em secções (ex.: Dados pessoais), cria-se em Campos adicionais um item do tipo **Grupo (dentro da aba)** e escolhe-se o **Grupo do campo** na Configuração dos campos (vazio = campo solto). Vale para todos os processos e para Meus dados.
- O formulário mostra uma barra de título com o chevron dos blocos recolhíveis da configuração antes dos campos do grupo, **fechada por defeito** (o utilizador clica no chevron para ver os dados; um campo obrigatório inválido abre o grupo). Recolher só esconde visualmente: os campos continuam no envio, não contam como ocultos e não são apagados pela Limpeza de dados ocultos.
- O Grupo nunca é campo de dados (não entra em `process_visible_fields`, listas de campos nem regras). Implementação única: `applyProcessFieldGroupsV1` (`static/js/new_user/06_dynamic_process_card.js`). Especificação: `docs/specs/grupos-de-campos-v1.md`.

## Regra global: Exibir na lista vem da Configuração dos campos

- As colunas da lista de um processo tipo lista escolhem-se em cada campo (Configuração dos campos → **Exibir na lista**). Nunca fixar colunas no código nem por script.
- Ordem das colunas = ordem dos campos; Estado é automático. Spec: `docs/specs/exibir-na-lista-v1.md`.

## Regra global: Contactos é view de Meus dados (uma só fonte)

- A mesma informação não fica em dois lugares. Os dados pessoais de cada pessoa vivem só em Meus dados (`entity_members`: colunas da pessoa + `profile_custom_fields`), editados só pelo próprio utilizador.
- Contactos (menu `membresia`) é view dessas pessoas para o administrador: lista as pessoas da entidade (sem a conta de suporte) e mostra os grupos de Meus dados só para exibição. Não se criam pessoas em Contactos (entram por conta ou convite).
- Só o administrador grava em Contactos, e só os campos do administrador e o Estado (chaves `contactos__*` na pessoa, que Meus dados não mostra nem apaga). Campo do administrador = campo da configuração de Contactos que não existe em Meus dados (nunca lista fixa no código); a chave interna nunca deriva da descrição do campo.
- Implementação: `appgenesis/services/contactos_view.py` (ligado em `process_records_service`). Especificação: `docs/specs/contactos-view-meus-dados-v1.md`.

## Regra global: mudar o nome de um menu sincroniza os textos

- Ao gravar um novo nome de menu, os textos visíveis iguais ao nome antigo mudam no mesmo momento: rótulos singular/plural da lista, cabeçalhos com esse nome e nomes dos perfis de autorização com esse menu de origem. Chaves internas (`menu_key`, `__key`, campos) nunca mudam.
- Implementação: `appgenesis/services/process_settings/menu_rename_sync.py`, chamada em `update_sidebar_menu_label`. Especificação: `docs/specs/sincronizar-nome-menu-v1.md`.

## Regra global: ícone para ocultar/exibir (recolher/expandir)

- Qualquer pedido de ocultar/exibir, mostrar/esconder ou recolher/expandir uma secção, grupo ou bloco usa **sempre** o chevron dos blocos recolhíveis da configuração (ex.: "Layout do campo" na Configuração dos campos): seta num quadrado com borda (28×28, `border: 1px solid #cbd5e1`, `border-radius: 6px`, cor `#64748b`), à **esquerda** do título.
- Fechado: seta para baixo. Aberto: seta rodada 180° (para cima).
- Reutilizar a classe `process-field-layout-chevron-v1` com o SVG `<path d="M6 9l6 6 6-6">` (como em `templates/new_user.html` e `applyProcessFieldGroupsV1`). **Nunca** usar ícone de olho, setas soltas, +/- ou outro ícone para este fim, nem sugerir alternativas.
- O botão da barra não pode herdar o azul do `button` global: fundo transparente, hover cinza claro e `user-select: none`.
