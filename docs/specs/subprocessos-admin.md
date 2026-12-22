# Subprocessos administrativos (`AdminSubprocess`)

Regras em vigor. O histórico das versões antigas das Sessões está no Git.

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

O estado de cada subprocesso (`enabled`, `migration_status`) está no `registry.py`.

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

## Regra definitiva: componente reutilizável do botão inline de criação no cabeçalho do cartão ativo

Mockup aprovado pelo utilizador (botão `+ Nova sessão`) e generalizado como
componente `app_shell` reutilizável.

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
   aparecer/desaparecer via JavaScript" das Sessões, que visa
   impedir mecanismos paralelos (classes no `<body>`, `MutationObserver`,
   reconstrução de DOM), não a delegação de clique ao próprio elemento nativo.
5. Este comportamento é ativado exclusivamente por
   `create_toggle_in_active_header=True` em `AdminSubprocessConfig`
   (`appgenesis/admin_subprocesses/registry.py`), por subprocesso. A lista de
   quem ativa está no registry (`contas` está desativado). `utilizador` mantém
   o card de criação em HTML legado (`create-user-card`), com
   `data-admin-subprocess`, `data-admin-subprocess-role="form"` e a classe
   `admin-subprocess-create-collapse-v1` postos à mão.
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
   `static/js/new_user/11_admin_users.js`) dentro de `#create-user-card`. Não foi criado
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
   no CSS antigo. Consequência aceita e intencional: o botão "Gerar link
   de convite" deixa de se esconder quando o formulário de criação está
   aberto — no cabeçalho ele é uma ação permanente, igual ao "+ Criar
   utilizador", que também nunca se esconde nesse estado.

## Regra definitiva: Abas e Cards Orientados pelo Backend

Todo processo ou menu que possui abas superiores deve seguir obrigatoriamente a arquitetura unificada orientada pelo backend:

1. As abas do menu ativo devem ser resolvidas pelo backend (usando `resolve_process_tabs_v1`) e renderizadas diretamente no Jinja2 template dentro do elemento `#submenu-items`.
2. O JavaScript não deve destruir ou recriar os elementos do menu sob `#submenu-items` se eles já vierem renderizados do backend e corresponderem às abas configuradas.
3. A visibilidade inicial dos cards e tabelas na primeira pintura (first paint) deve ser definida pelo backend usando o atributo `style="display: none;"` baseado no parâmetro `initial_menu_target`.
4. Os cards dinâmicos do processo (`#dynamic-process-card`, `#dynamic-process-active-card`, `#dynamic-process-inactive-card`) e os cards nativos do subprocesso só devem ser exibidos se fizerem parte da aba atualmente ativa.
5. Após ações de guardar ou eliminar dados de processos dinâmicos ou nativos, o redirecionamento pós-save deve conter os parâmetros corretos (`menu`, `target`, `dynamic_process_section`) para retornar o utilizador à aba exata em que se encontrava, preservando a coerência visual e evitando dupla navegação.

## Regra definitiva: Agrupamento de Cards de Subprocesso Nativo

Todo subprocesso nativo que usa o macro `render_admin_subprocess_state` deve ter os seus cards (formulário, tabela ativa, tabela inativa) tratados como **grupo** pelo JavaScript:

1. **`process_tabs.py`**: A aba principal do subprocesso deve apontar para o `default_target` do `AdminSubprocessConfig` (ex: `#auth-profile-card`), não para o card da tabela ativa (ex: `#auth-profile-active-card`). O `default_target` é o card que contém o accordion de criação.

2. **`getAdminSubprocessKeyByTargetV1`** em `static/js/new_user/07_navigation.js`: Todos os targets nativos do subprocesso (card principal, form-card, active-card, inactive-card) devem estar no `targetMap`, retornando a `key` do `AdminSubprocessConfig` (ex: `"perfil_de_autorizacao"`). Para subprocessos dentro do mesmo menu (como `sessoes` e `menu`), cada um tem a sua própria chave para que o JS possa distingui-los.

3. **`supportsStructuredAdminGroups`** em `applyContentForMenuTarget`: O `menuKey` do subprocesso (o menu pai, ex: `"perfil_de_autorizacao"`) deve estar incluído nesta condição. Subprocessos filhos no mesmo menu partilham o mesmo `menuKey` mas têm `data-admin-subprocess` distintos.

4. **`normalizeSubmenuTargetAlias`** em `static/js/new_user/07_navigation.js`: Os targets de tabela (active-card, inactive-card) e de edição (form-card) devem ser alias do `default_target` para que a aba correta fique ativa no submenu quando qualquer um desses cards é visível.

5. **`menuConfig`**: Se o subprocesso é nativo (não está em `sidebarMenuSettings`), o `menuConfig` deve ser inicializado explicitamente após `mergeDynamicProcessMenus()` verificando `visibleSidebarMenuKeys` ou a presença dos cards no DOM.

6. **`_build_*_return_url`** no backend: A URL de retorno pós-save deve apontar para o `default_target` do subprocesso, não para o card da tabela ativa. Isso garante que a aba principal é seleccionada após guardar.

### Subprocessos nativos actuais e os seus targets:

O `default_target` e o `menu_scope` de cada subprocesso estão em `appgenesis/admin_subprocesses/registry.py` (fonte única; não copiar para aqui).

**Nota:** Quando dois subprocessos partilham o mesmo `menu_scope` (ex: `sessoes` e `menu`), o macro `admin_subprocess.html` usa a lista de targets do config (`default_target`, `edit_target`, `active_card_id`, `inactive_card_id`) para determinar se o subprocesso está activo. Apenas os cards do subprocesso cujos targets correspondem ao `initial_menu_target` ficam visíveis no servidor. O JavaScript usa o `data-admin-subprocess` (= `config.key`) para o agrupamento correcto.

### Proibido:
- Apontar a aba principal para `*-active-card` ou `*-inactive-card` (reservados para as tabelas).
- Usar `_build_*_return_url` para forçar o redirect para `*-active-card` quando o `default_target` é suficiente.
- Criar patches visuais específicos por processo quando a regra de agrupamento padrão resolve.

## Sessões do sidebar (subprocesso `sessoes`)

1. Render no servidor pelo motor `AdminSubprocess`, como Entidade: formulário, **Sessões ativas** e **Sessões inativas** (visível mesmo vazio). O backend separa ativos e inativos; inativa = `is_active=false` ou `status=inativo`.
2. JavaScript não constrói listas, formulários nem cards, e não usa `MutationObserver`. O runtime antigo em `sidebar_sections_layout_v1.js` fica desligado pelo guard quando há render nativo.
3. Ordem visual: card de abas (`menu-tabs-card`), depois o subprocesso. Sem blocos fora da aba Sessões.
4. Campos de criação/edição: o nome da sessão e restantes campos de conteúdo vêm do cabeçalho `custom_sessao` do processo `sessoes`; os técnicos (**Estado**, **Nº da entidade**, **Sistema**) vêm de `SIDEBAR_SECTION_FIELDS` no `registry.py`. A chave técnica é gerada do nome, fica oculta e não muda na edição.
5. Editar navega com `sidebar_section_edit_key` (`row_click_edit=True`: o formulário abre por baixo da linha). Nunca usar `settings_edit_key`, `settings_action`, `settings_tab` (são do subprocesso Menu).
6. Ao editar, guardar ou cancelar, remover da URL `dynamic_process_section`, `settings_edit_key`, `settings_action`, `settings_tab`, `sidebar_section_return_url`, `appgenesis_after_save`.
7. Grava em `/settings/menu/sidebar-section-save` só a sessão criada/editada (`status`, `is_active`, `status_label`), em `sidebar_menu_settings.menu_config.sidebar_sections`, e volta à aba Sessões.
8. As linhas, ativas e inativas, têm ações visíveis (no mínimo Visualizar e Editar).
