# Gravação de registos de processo (v1)

As regras para criar, editar, mudar o estado e eliminar registos partilhados por entidade estão num serviço, separado do
formulário do site. O site e o app usam o mesmo. Nenhuma regra se escreve duas vezes.

## Onde está cada parte

| Ficheiro | O que faz |
|---|---|
| `appgenesis/services/process_field_rules.py` | Regras de cada campo (tipo, obrigatório, linhas, número, data, estado). Sem base de dados |
| `appgenesis/services/process_record_save.py` | Acesso à aba e à ação, regras do registo e gravação. Devolve `SaveResult` |
| `appgenesis/routes/profile/handlers/process_data.py` | Lê o formulário, valida a permissão no menu, chama o serviço e redireciona |
| `appgenesis/services/mobile_forms.py` | O mesmo para o app: junta os valores que o app não mostra e chama o serviço |

Os serviços não importam FastAPI nem nada de `appgenesis/routes`.

## Como se chama

1. **Permissão no menu:** `required_action_v1(ação)` diz qual é exigida (`criar`, `editar` ou `eliminar`). Quem chama valida-a
   com `resolve_menu_actions_v1`. O serviço não repete esta verificação.
2. **Contexto:** `prepare_process_save_v1(...)` aplica as regras da função, recusa abas sem acesso e ações desligadas, e devolve
   os campos da aba (`SaveContext`) ou a recusa (`SaveResult`).
3. **Gravar:** `save_process_record_v1(...)` com o `process_setting`, a ação e os campos do contexto. `submitted` pode ser o
   formulário ou um dicionário com os mesmos nomes (`process_field__<campo>`, `process_quantity_payload__<regra>`,
   `process_state`, `history_record_state`).

`SaveResult` tem `ok`, `message` (texto para a pessoa) e `record_id` (o registo gravado; vazio quando é recusado).
O serviço faz o `commit` quando grava.

Um registo sem nenhum valor é recusado com "Preencha pelo menos um campo.", ao criar e ao editar.

## Fora do serviço

Os processos guardados na ficha da pessoa (sem registos partilhados), como "Meus dados", continuam na rota do site.

## Testes

`tests/test_gravacao_registos_v1.py`, mais os testes de cada regra, que já existiam.
