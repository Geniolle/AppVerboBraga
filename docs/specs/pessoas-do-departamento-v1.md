# Pessoas do departamento num registo (v1)

Campo de lista que escolhe uma pessoa entre as que servem no departamento do mesmo registo (ex.: escalar um colaborador). Tudo por configuração: o código não conhece nomes de menus nem de campos.

## Configurar

No processo (Definições > Menu > Configuração dos campos), com um campo de departamento já criado:

1. Campo do tipo **Lista**, com a fonte **Pessoas do mesmo departamento**.
2. Obrigatório, Exibir na lista e ordem: como em qualquer outro campo.

## Regras

- Vale nos processos com registos partilhados (`shared_records`), em campos fora de um grupo Multiplicar. Em Meus dados e nos grupos Multiplicar nada muda.
- Sem departamento escolhido, a lista fica vazia. Ao trocar de departamento, a pessoa que não serve no novo é limpa.
- Inclui quem está a preencher (um líder pode escalar-se). Fora: pessoas eliminadas, inativas em Contactos e a conta de suporte.
- Com a Condição **Registos do departamento da função**, só saem do servidor as pessoas desses departamentos. Quem não vê o menu não recebe nenhum nome.
- O servidor recusa uma pessoa que não serve no departamento do registo.
- Se a pessoa sair do departamento, o registo antigo mantém o nome e continua editável enquanto a pessoa e o departamento não mudarem.
- Grava-se o nome, como nas outras listas: mudar o nome da pessoa não altera registos antigos, e duas pessoas com o mesmo nome aparecem uma só vez.
- Lista em checkbox: o ecrã não filtra por departamento, mas o servidor valida.

Código: `services/department_people.py`, `_decorate_sidebar_list_field_options_v1` em `services/page.py`, `refreshDepartmentPeopleV1` em `static/js/new_user/06_dynamic_process_card.js`. Testes: `tests/test_pessoas_do_departamento_v1.py`.
