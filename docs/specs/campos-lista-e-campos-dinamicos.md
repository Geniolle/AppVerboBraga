# Campos do tipo Lista e campos dinâmicos

Regras em vigor.

## Regra global para campos adicionais do tipo Lista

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

As fontes `department_members` (**Pessoas do mesmo departamento**) e `department_roles` (**Cargos do departamento**) num registo filtram pelo departamento escolhido: `docs/specs/pessoas-do-departamento-v1.md`.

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

A versão atual desta normalização é `normalize_menu_process_additional_fields` em `appgenesis/services/process_settings/additional_field_service.py` (exportada por `appgenesis/menu_settings.py`).

### Como o resolver diferencia cabeçalho e campo de valor

`buildProcessSourceSections_v1` (em `process_field_options_resolver_v1.js`) exclui explicitamente campos do tipo `"header"` ao construir as secções disponíveis. Quando `list_source_type = "field_list"`, `refreshAutomaticSourceOptions_v3` filtra ainda mais para exibir **apenas** campos com `fieldType === "list"` no seletor "Campo de origem". Um cabeçalho com o mesmo rótulo que um campo de valor (ex: "Perfil") nunca aparece nessa lista filtrada, eliminando a colisão.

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

## Campo preenchido com o utilizador logado (`auto_fill`)

- Campo adicional de texto com `"auto_fill": "utilizador_logado"` na `menu_config` do processo: o formulário mostra o nome do utilizador logado e o campo fica só leitura.
- O servidor grava sempre o nome do utilizador logado (ignora o valor enviado), nos processos por membro e nos registos por entidade.
- Uso atual: Geral › Ausências › Ausência › Nome do colaborador.
- Configura-se em Definições > Menu, no campo: **Preencher automaticamente**.

### Campo herdado (`"auto_fill": "herdado"`)

- Só em campos do tipo Lista, em processos com lista de registos. Uso atual: Escala de trabalho › Departamento.
- **Ao criar:** com uma só opção vem preenchido e bloqueado; com várias, escolhe-se.
- **Depois de gravado:** não muda. O servidor mantém o valor, no site e no app, mesmo que venha outro. Um registo antigo sem valor ainda se pode preencher.
