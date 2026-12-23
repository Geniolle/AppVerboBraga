# Equipa v1

**Problema:** em Colaborador estão todas as pessoas da igreja. Um líder que só quer tratar da sua equipa tem de a procurar no meio de todas.

| | Colaborador (`membresia`) | Equipa (`equipa`) |
|---|---|---|
| Quem aparece | Todas as pessoas da entidade | Só quem o utilizador lidera |
| Serve para | Pôr e tirar pessoas do departamento | Organizar a equipa |
| O líder edita | Departamento e Cargo | Função no departamento e configuração da escala |

## Regras

- Liderar = vínculo ativo com o cargo `Líder` num departamento ativo, como no bloco "A minha equipa" da Home. As duas partes usam `load_led_memberships`.
- Uma linha por pessoa, mesmo que esteja em vários departamentos liderados. Os departamentos que o utilizador não lidera não aparecem.
- Ficam de fora a conta de suporte e as pessoas eliminadas ou inativas. O próprio líder só aparece quando a configuração da escala está ligada, porque também pode servir.
- O administrador também só vê quem lidera. Para ver toda a gente usa Colaborador.
- Fonte única: `entity_department_memberships` (`positions` e `scale_settings`). Não há cópia nem migração de dados.
- Do registo da pessoa só saem os campos que o menu tem (nome, telefone, email).
- Só se edita. Não se cria, elimina nem inativa ninguém aqui.

## Configuração da escala

Cada linha (departamento) tem, além da função, a configuração usada pela escala automática (`docs/specs/escala-automatica-v1.md`).

| Campo | Quem decide |
|---|---|
| Disponibilidade mensal | A própria pessoa, em Meus dados. Aqui só se vê |
| Hierarquia, Pode ajudar mais | O líder |
| Dias de culto, Semana preferencial, Alocar todos os meses, Ceia alternada | O líder, em **Mais opções** (recolhido) |

- Nada é obrigatório. `scale_settings` guarda só o que foi preenchido; vazio significa valor por defeito.
- É da pessoa no departamento: com dois cargos no mesmo departamento, fica igual nas duas linhas.
- O servidor valida números (0 a 99) e opções da lista. Se um valor for inválido, não grava nada.
- Os campos são configuração do grupo Multiplicar: `scale_fields` ({opção: campo}) e `row_group_key` (Grupo cujos campos se recolhem na linha). Rótulos, listas e grupo editam-se em Definições > Menu.
- **Mudar o cargo** no mesmo departamento mantém disponibilidade, ligação de escala, função e configuração da escala. Sair do departamento limpa a função e a escala.

## Permissões

Vêm todas das funções e perfis: Exibir mostra o menu, Editar deixa gravar, e o Objeto do perfil pode deixar a função e cada campo da escala só para ver ou escondidos. O servidor confirma sempre que quem grava lidera a pessoa e o departamento.

## Configuração

`python -m scripts.menu_equipa_v1 criar --entidade <id>` cria o menu com cópias dos campos de Colaborador; `retirar-do-colaborador` tira de lá a função, sem apagar as que estão gravadas. Ambos só gravam com `--gravar`. O campo da função reconhece-se pela fonte "Cargos do departamento".

`python -m scripts.menu_equipa_v1 escala --entidade <id> --dias "Domingo,Quarta-feira"` junta a disponibilidade e a configuração da escala. Depois, dá-se acesso aos campos novos no Objeto do perfil dos líderes. Precisa da migração `dept_membership_scale01`.
