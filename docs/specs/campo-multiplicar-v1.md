# Campo Multiplicar (Ocupação = Multiplicar) — v1

Regra de layout e comportamento do campo com **Ocupação = Multiplicar** nos formulários de processo (ex.: Departamento na Agenda).

## Layout de referência

Padrão de referência: **Administrativo › Funções administrativas › Perfil de autorização** (linhas de select com `-` e `+`).

- Um único rótulo do campo, acima do select (ex.: `Departamento *`). Sem título do bloco nem "Item N".
- Select ocupa a largura total do item.
- Botão `−` (30 px) à direita, na mesma linha do select. Remove aquele item.
- Botão `+` (30 px) embaixo, alinhado à esquerda. Adiciona um item.

Não copiar as classes `admin-profile-multi-*` para o formulário de processo: são do módulo Administrativo. O formulário de processo usa:

| Elemento | Classe / arquivo |
|---|---|
| Linha do item (campo + `−`) | `.dynamic-process-quantity-item-row-v1` (`static/css/new_user/11_process_lists_agenda.css`) |
| Botão `−` | `.dynamic-process-row-remove-v1` |
| Botão `+` | `.dynamic-process-row-add-v1` dentro de `.dynamic-process-quantity-multiply-toolbar` |
| Render dos itens | `renderDynamicProcessQuantityGroups` em `static/js/new_user/05_dynamic_process_quantity.js` |

## Comportamento

- Campo com Multiplicar vira regra interna `mult_<campo>` (`mode: multiply`, sem campo origem), gerida em `_sync_multiply_quantity_rule_v1` (`appgenesis/services/process_settings/additional_field_service.py`).
- Itens ficam em JSON por registro (Agenda) ou por entidade; `+` e `−` alteram só os blocos da regra.
- Campo oculto por regra de Campos subsequentes: o bloco não aparece e os itens não são gravados (`process_data.py`), igual aos campos ocultos.
- Exceção: bloco de departamentos em Meus dados (`read_only_source = contactos_departamentos`). Só o 1.º campo (Departamento) esconde o bloco inteiro; qualquer outro campo oculto (ex.: Ligação de escala para quem é solteiro) esconde apenas a sua coluna, na leitura e na edição. O servidor mantém o valor gravado do campo oculto: limpar a ligação mudaria também a linha da outra pessoa.
- Ao o bloco passar de oculto para visível, começa com 1 item vazio.

## Subprocessos administrativos (Departamentos)

- O formulário de Definições > Departamentos segue a mesma regra: campo do cabeçalho Departamentos com Ocupação = Multiplicar abre com linhas `−` / `+`. Uso previsto: os cargos de cada departamento (ex.: Crianças: Professor(a) e Monitor(a)). Os cargos são dados de cada departamento, nunca lista fixa no código.
- Vale também para grupo de campos (uma linha com vários campos), Chave única, Multiplicar com opções únicas e o máximo da regra, validados no servidor (`appgenesis/admin_subprocesses/multiply_fields.py`).
- Linha com vários campos: cada coluna mostra o seu título por cima, com o rótulo do campo (ex.: Cargo e Acumula no mesmo dia?). Com um só campo, o título é o do bloco.
- Só leitura, Fonte Contactos e campo de quantidade não se aplicam aqui.
- As linhas ficam em `departments.dynamic_values`, chave `quantity__sessoes__<regra>`. Pedido que não envia o bloco (ex.: Adam) mantém as linhas gravadas.
- Outro subprocesso só ativa com `supports_multiply_fields=True` no registry, e só se o repositório gravar essas chaves.

## Testes

- `tests/test_departamentos_multiplicar_v1.py`
- `tests/test_multiplicar_runtime_v1.py`
- `tests/test_multiplicar_subsequent_rule_v1.py`
- `tests/test_meu_perfil_multiply_subsequent_v1.py`
- `tests/test_departamento_disponibilidade_escala_v1.py`
- `tests/test_subsequent_fields_inline_form_v1.py`
