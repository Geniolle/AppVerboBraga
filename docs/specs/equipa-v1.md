# Equipa v1

**Problema:** em Colaborador estão todas as pessoas da igreja. Um líder que só quer tratar da sua equipa tem de a procurar no meio de todas.

| | Colaborador (`membresia`) | Equipa (`equipa`) |
|---|---|---|
| Quem aparece | Todas as pessoas da entidade | Só quem o utilizador lidera |
| Serve para | Pôr e tirar pessoas do departamento | Organizar a equipa |
| O líder edita | Departamento e Cargo | Função no departamento |

## Regras

- Liderar = vínculo ativo com o cargo `Líder` num departamento ativo, como no bloco "A minha equipa" da Home. As duas partes usam `load_led_memberships`.
- Uma linha por pessoa, mesmo que esteja em vários departamentos liderados. Os departamentos que o utilizador não lidera não aparecem.
- Ficam de fora o próprio líder, a conta de suporte e as pessoas eliminadas ou inativas.
- O administrador também só vê quem lidera. Para ver toda a gente usa Colaborador.
- Fonte única: `entity_department_memberships.positions`. Não há cópia nem migração de dados.
- Do registo da pessoa só saem os campos que o menu tem (nome, telefone, email).
- Só se edita. Não se cria, elimina nem inativa ninguém aqui.

## Permissões

Vêm todas das funções e perfis: Exibir mostra o menu, Editar deixa gravar, e o Objeto do perfil pode deixar a função só para ver. O servidor confirma sempre que quem grava lidera a pessoa e o departamento.

## Configuração

`python -m scripts.menu_equipa_v1 criar --entidade <id>` cria o menu com cópias dos campos de Colaborador; `retirar-do-colaborador` tira de lá a função, sem apagar as que estão gravadas. Ambos só gravam com `--gravar`. O campo da função reconhece-se pela fonte "Cargos do departamento".
