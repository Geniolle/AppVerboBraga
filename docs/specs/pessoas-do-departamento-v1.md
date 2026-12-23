# Pessoas e funções do departamento num registo (v1)

Campo de lista que escolhe uma pessoa ou uma função entre as do departamento do mesmo registo (ex.: escalar um colaborador como Monitor). Tudo por configuração: o código não conhece nomes de menus nem de campos.

## Configurar

No processo (Definições > Menu > Configuração dos campos), com um campo de departamento já criado:

1. Campo do tipo **Lista**, com a fonte **Pessoas do mesmo departamento** ou **Cargos do departamento**.
2. Obrigatório, Exibir na lista e ordem: como em qualquer outro campo.

## Regras

- Vale nos processos com registos partilhados (`shared_records`), em campos fora de um grupo Multiplicar. Em Meus dados e nos grupos Multiplicar nada muda.
- Sem departamento escolhido, a lista fica vazia. Ao trocar de departamento, a pessoa que não serve no novo é limpa.
- Inclui quem está a preencher (um líder pode escalar-se). Fora: pessoas eliminadas, inativas em Contactos e a conta de suporte.
- Com a Condição **Registos do departamento da função**, só saem do servidor as pessoas desses departamentos. Quem não vê o menu não recebe nenhum nome.
- O servidor recusa uma pessoa que não serve no departamento do registo.
- Se a pessoa sair do departamento, o registo antigo mantém o nome e continua editável enquanto a pessoa e o departamento não mudarem.
- Grava-se o nome, como nas outras listas: mudar o nome da pessoa não altera registos antigos, e duas pessoas com o mesmo nome aparecem uma só vez.
- No menu do rascunho da escala, onde a função da linha é fixa, a lista mostra só as pessoas que têm essa função no departamento (`draft_role_field_keys`). Ver `docs/specs/escala-automatica-v1.md`.
- Lista em checkbox: o ecrã não filtra por departamento, mas o servidor valida.

### Funções do departamento (fonte `department_roles`)

- As opções são as registadas em Definições > Departamentos, só as do departamento escolhido. Seguem as mesmas regras: lista vazia sem departamento, limpa ao trocar, só os departamentos da função de quem vê o menu, e validação no servidor.
- **Com um campo de pessoa no mesmo registo** (fonte **Pessoas do mesmo departamento**), a lista mostra só as funções atribuídas a essa pessoa nesse departamento (Contactos > Departamentos, a mesma informação de Meus dados). Sem pessoa escolhida fica vazia; ao trocar de pessoa, a função que ela não tem é limpa; o servidor recusa uma função que não lhe esteja atribuída.
- Pessoa sem funções atribuídas no departamento: a lista fica vazia. O líder atribui-as primeiro.
- Sem campo de pessoa no processo, contam todas as funções do departamento.
- Num registo escolhe-se uma função. Num grupo Multiplicar (Contactos, Meus dados, Equipa) continua a valer `docs/specs/multiplicar-unificado-v1.md`, com várias por linha.
- Se a função deixar de existir no departamento, ou de estar atribuída à pessoa, o registo antigo mantém-na e continua editável enquanto a função, a pessoa e o departamento não mudarem.
- Departamento sem funções registadas: a lista fica vazia. Se o campo for obrigatório, é preciso registá-las primeiro.

Código: `services/department_people.py`, `_decorate_sidebar_list_field_options_v1` em `services/page.py`, `refreshDepartmentPeopleV2` em `static/js/new_user/06_dynamic_process_card.js`. Testes: `tests/test_pessoas_do_departamento_v1.py`.
