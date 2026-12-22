# Campos subsequentes: efeito Só leitura (v1)

## Objetivo

Impedir a edição de um campo quando outro campo tem um valor gravado. Exemplo: **Resolução do incidente** fica só de leitura quando **Status incidente** é **Concluído**.

## Configuração

Configuração do processo → **Campos subsequentes** → nova regra:

| Campo acionador | Condição | Valor acionador | Aplicar a | Campo subsequente | Efeito |
|---|---|---|---|---|---|
| Status incidente | Igual a | Concluído | Campo | Resolução do incidente | Só leitura |

- **Efeito** `Mostrar campo` (padrão) mantém o comportamento antigo: o campo só aparece quando a regra se cumpre.
- **Efeito** `Só leitura`: o campo aparece sempre e fica bloqueado enquanto a regra se cumprir.
- **Aplicar a = Aba** só aceita `Mostrar campo`.
- Guardado em `menu_config.subsequent_fields[].effect` (`show` | `readonly`); regras antigas sem `effect` são `show`.

## Comportamento

- O bloqueio só existe na edição de um registo gravado. Um registo novo nunca fica bloqueado.
- Bloqueia quando a regra se cumpre no valor **gravado** do acionador **e** no valor **atual** do formulário.
- Para alterar um registo concluído, quem tem acesso muda o Status. O campo liberta na hora e pode ser editado. Volta-se a pôr Concluído para fechar.
- Se o acionador voltar ao valor da regra na mesma edição, o campo bloqueia de novo e repõe o valor gravado.
- Visual: o mesmo cinzento dos campos só de leitura do formulário. O cadeado no rótulo só aparece se a regra tiver **Mostrar cadeado** = Sim (`show_lock`; padrão Não).
- Regras Só leitura nunca ocultam campos e não entram na Limpeza de dados ocultos.

## Implementação

- Config: `normalize_menu_process_subsequent_fields` (campo `effect`), handler `subsequent_effect`, editor `process_subsequent_fields_manager_v1.js` (campos Efeito e Mostrar cadeado; a coluna Efeito indica "com cadeado").
- Regra: `get_readonly_process_targets_from_rules` (`appgenesis/services/profile.py`) e `getReadonlyProcessTargets` (`static/js/new_user/01_state.js`). `normalize_process_subsequent_rules` / `normalizeProcessSubsequentRules` devolvem só as regras `show` por omissão.
- Servidor: `_save_entity_process_record` (processos de registos da entidade) e a edição de registos por utilizador em `update_dynamic_process_profile` mantêm o valor gravado do campo bloqueado.
- Formulário: `applyProcessReadonlyRulesV1` (`static/js/new_user/04_dynamic_process_lists.js`).
- Fora do âmbito: Meus dados e formulários por utilizador sem lista de registos.

## Acionador que o perfil não mostra
Se o utilizador não vê o campo acionador (Objeto do perfil), vale o valor gravado, no servidor e no ecrã. Assim um registo "Concluído" fica fechado também para quem não vê o Status.

## Objeto do perfil: "Só no próprio"
No editor do perfil, cada campo tem Visualizar, Alterar e **Só no próprio** (token `menu.campo:c`): altera nos registos que o próprio criou e só visualiza nos registos de outras pessoas. Ativar/inativar um registo não depende destes campos. O Estado do registo aparece na lista do Objeto quando o processo tem estado ativo.
- Se o registo ficar sem nenhum campo alterável, o formulário não mostra Guardar (só Cancelar).
