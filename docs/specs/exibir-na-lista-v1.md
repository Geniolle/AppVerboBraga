# Exibir na lista (v1)

As colunas da lista de um processo do tipo lista (ex.: Contactos) vêm da **Configuração dos campos**, nunca do código.

## Regra

- Cada campo de dados tem a opção **Exibir na lista** (Sim/Não) no editor da Configuração dos campos. A opção só aparece em processos do tipo lista.
- A ordem das colunas é a ordem dos campos na configuração.
- A coluna **Estado** continua automática (aparece quando o processo tem estado ativo).
- Ao abrir o editor, a opção mostra o que a lista mostra hoje: as colunas configuradas, ou as do padrão (primeiro campo) num processo ainda sem colunas configuradas.
- Gravar sem mudar a opção não altera as colunas. Nada muda em produção sem alguém gravar.
- Desligar todas as colunas volta ao padrão: o primeiro campo ou, nos menus criados já em lista (`include_remaining_fields`), todos os campos.
- Campo repetido (Multiplicar) também pode ser coluna: a célula junta os valores desse campo em todos os itens, sem repetidos, separados por vírgula ("Infantil, Louvor"); sem itens mostra "-". Se o registo já traz o valor do próprio campo (o Colaborador traz pares "Departamento — Cargo", ver `contactos-view-meus-dados-v1.md`), mostra esse. Pesquisa e ordenação usam o texto da célula.

## Onde fica

- Gravação: `process_list_config.columns` do `menu_config` (`_sync_list_column_v1` em `appgenesis/services/process_settings/additional_field_service.py`).
- Editor: `layout_list_column` em `templates/new_user.html`, `process_fields_config_manager_v7.js`.
- Coluna de campo repetido: `repeatedFields` em `getDynamicProcessLayoutConfig` (`01_state.js`), `formatRepeatedFieldForListV1` (`04_dynamic_process_lists.js`).
- Estado do editor: `list_column` em `process_field_layout_map` (`appgenesis/routes/profile/page_handler.py`).

## Badge com condição (2026-12-16)

- Cada regra de badge de um campo lista pode ter uma condição opcional: "quando [campo] = [valor]" (campo flag ou lista do mesmo processo). A regra só pinta a célula nos registos em que a condição se cumpre.
- Campo flag: o valor é Sim ou Não. Sem condição, a regra vale para todos os registos, como antes.
- Guardado em `list_badge_rules` (`condition_field_key`, `condition_value`, `condition_field_type`, `condition_field_label`). Avaliado em `findDynamicProcessBadgeRuleV1` (`04_dynamic_process_lists.js`).
- Exemplo de configuração (Reporte Infantil): Status incidente, "Diferente de Concluído" → amarelo, quando Informar incidente = Sim.
