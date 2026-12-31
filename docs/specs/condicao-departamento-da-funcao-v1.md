# Condição do perfil: registos do departamento da função (v1)

Serve para dar acesso a um processo só a quem tem um cargo num departamento (ex.: líder) e só aos registos desse departamento. Tudo por configuração: o código não conhece nomes de menus nem de cargos.

## Configurar

1. **Perfil** do processo: ações (Exibir, Criar, Editar, Eliminar) e Condição **Registos do departamento da função**.
2. **Função** com esse perfil. Pode ter Departamento e/ou Cargo, ou ficar vazia (genérica). Quem tiver o vínculo ativo recebe a função sozinho.
3. Quem não deve entrar não recebe nenhum perfil desse processo. Se só não deve ver uma aba, usa-se **Ocultar** no perfil dele.

## Regras

- Os departamentos do utilizador são os vínculos ativos que cumprem a função que dá o perfil:
  - Departamento + Cargo: esse cargo nesse departamento.
  - Só Cargo: esse cargo em qualquer departamento da pessoa.
  - Só Departamento: todos os cargos desse departamento.
  - Vazia (genérica): todos os departamentos onde a pessoa tem vínculo ativo. Ex.: "Contacto (Colaborador)" vazia: cada pessoa vê só os contactos dos seus departamentos.
- Pessoa sem vínculo ativo que case com a função: nenhum registo.
- O departamento do registo sai dos campos de lista cuja fonte são os departamentos. Processo sem esse campo, ou registo sem departamento: não aparece.
- Registo com vários departamentos: só o vê quem tem a função em todos.
- O formulário só oferece os departamentos permitidos. O servidor recusa criar, alterar, inativar ou eliminar fora deles, e recusa passar um registo para outro departamento.
- Os perfis somam: "Todos os registos" prevalece; com "Registo do utilizador", juntam-se os que o próprio criou.

## Registos partilhados

A opção `shared_records` do `menu_config` guarda os registos na tabela da entidade (`process_records`). Os menus novos nascem com ela. Sem Condição mais restrita no perfil, quem vê o menu vê todos os registos.

Código: `services/department_record_scope.py`, `department_scope_v1` em `services/access_filter.py`. Testes: `tests/test_condicao_departamento_v1.py`.
