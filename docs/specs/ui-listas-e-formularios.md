# Regras de UI: listas, formulários e botões

Regras em vigor. Resumo no `AGENTS.md`.

## Layout obrigatório para listas configuráveis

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

Nomes de managers existentes:

```text
process_subsequent_fields_manager_v1.js
process_fields_config_manager_v7.js
process_additional_fields_manager_v3.js
```

## Regra obrigatoria para campos lado a lado em abas configuraveis

Quando uma aba configuravel do processo precisar apresentar campos lado a lado, a logica deve seguir o mesmo padrao usado na aba Campos adicionais.

Regra principal:

- O HTML deve definir a estrutura.
- O CSS deve definir o grid.
- O JavaScript deve gerir apenas dados e acoes.

Os campos que ficam lado a lado devem nascer como filhos diretos do mesmo bloco no template HTML.

Exemplo correto em HTML:

```html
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
```

Regra de CSS:

```css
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
```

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

## Regra padrão: blocos separados para registos ativos/criados e inativos

Sempre que existir uma listagem administrativa com estado ativo/inativo, o layout padrão do AppGenesis deve manter os registos em blocos/cards separados:

1. O bloco principal deve listar apenas registos ativos/criados.
2. O bloco de inativos deve ser um card separado, abaixo do bloco principal.
3. Nunca colocar registos inativos dentro do mesmo card/tabela dos registos ativos/criados.
4. O estado deve usar badge visual:
   - Ativo: `entity-status entity-status-active`, com cor verde.
   - Inativo: `entity-status entity-status-inactive`, com cor vermelha.
5. O botão de eliminar deve aparecer apenas no bloco de inativos.
6. O backend também deve validar a regra de eliminação, impedindo eliminar registos ativos. Exceção: menus com "Na app, permitir eliminar registos ativos até a data passar" (`docs/specs/registos-vencidos-v1.md`).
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
5. Tabelas administrativas de utilizadores devem ser reutilizáveis (macro `templates/macros/admin_subprocess.html`); não duplicar HTML.
6. CSS de rodapé, paginação e badges de status deve ficar em módulo reutilizável dentro de `static/css/modules`.
7. Não criar guard JavaScript para reexibir card oculto se a causa puder ser corrigida na lista principal de cards da aba.
8. Se uma nova listagem tiver ativos/inativos, usar cards separados e reutilizar a estrutura existente antes de criar novo HTML duplicado.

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

## Criação de entradas

1. **Subprocessos administrativos** (`AdminSubprocessConfig` com `create_toggle_in_active_header=True`): botão inline no cabeçalho do cartão ativo. Ver `subprocessos-admin.md`.
2. **Processos dinâmicos em lista**: botão **+** no cabeçalho do card de ativos (ver "Regra global para processos dinâmicos listáveis").
3. **Restantes listas**: card/bloco de criação próprio, acima e separado do card da lista.
   - Botão **Criar + nome** à esquerda, centrado na vertical.
   - Aspeto do card igual ao da aba Entidade: fundo cinza claro, borda suave, cantos arredondados; largura 100%, altura mínima 64px, padding 16px, margem inferior 12px.
   - Ao clicar, os campos abrem dentro do mesmo card, com **Guardar** e **Cancelar** à esquerda. Não há segundo par no rodapé da lista.
   - Aberto, o botão oculto não ocupa altura: sem faixa vazia nem linha separadora acima dos campos.
   - Cancelar limpa os campos e fecha o bloco. Guardar valida os obrigatórios antes de gravar.
   - A lista só mostra os registos criados e as respetivas ações.

## Regra global para processos dinâmicos listáveis

Sempre que for criado ou configurado um novo processo dinâmico/listável no AppGenesis:

1. O processo deve usar o layout standard de gestão/listagem, sem HTML específico duplicado por processo.
2. O layout standard deve conter:
   - card de **[plural] ativos**, com o botão **+** ao lado do título para criar (o formulário abre dentro do card);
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
7. Menu novo nasce em lista: `create_sidebar_menu_setting` aplica `apply_default_list_layout` (`appgenesis/dynamic_process_layout.py`), com todos os campos em coluna, mais o Estado. Os menus do sistema (`SIDEBAR_MENU_DEFAULTS`) e os que já têm layout escolhido não mudam.
8. Menu antigo ainda sem lista: `python -m scripts.menu_layout_lista_v1 --menu <chave> --entidade <id> [--gravar]`, com backup antes.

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

## Ordem alfabética nas listas

- Todo campo lista mostra as opções em ordem alfabética A-Z (sem distinguir maiúsculas nem acentos).
- Ficam no topo, na ordem original: a opção vazia ("Selecionar ...") e as especiais com valor `__...` (ex.: "Todos os perfis").
- Dentro de `<optgroup>` ordena-se cada grupo.
- Exceções: `<select data-appgenesis-keep-order>` (ordem com significado) e listas só de números (ex.: entradas por página 5/10/20/50).
- Aplicado no browser a todas as listas, também às preenchidas depois por JS: `static/js/new_user/16_ui_feedback.js` (`APPGENESIS_SELECT_ALPHABETICAL_V1`). Não ordenar à mão no servidor.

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


## Ordem A a Z dos menus e das abas do Administrativo

- Dentro de cada secção da barra lateral (Sistema, Geral, Igreja, Relatórios...), os menus ficam por ordem A a Z do nome visível, sem distinguir maiúsculas nem acentos (`chave_ordem_nome_v1`, `appgenesis/services/nome_ordem.py`). A ordem das secções é a da própria secção.
- Não há ordem manual dos menus: as setas de subir/descer foram retiradas de Definições e do menu Sessões. O campo `display_order` deixou de afetar a ordem.
- As abas do Administrativo (cabeçalhos do processo) ficam por ordem A a Z do nome.
- Implementação: `ordenar_menus_az_v1` (`appgenesis/menu_settings.py`) e `_resolve_administrativo_tabs_v1` (`appgenesis/services/process_tabs.py`). Testes: `tests/test_ordem_az_menus_v1.py`.
