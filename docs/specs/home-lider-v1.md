# Home do líder de departamento (v1)

## Quem vê
Quem tem um vínculo ativo com o cargo **Líder** num departamento ativo da entidade ativa. O cargo diz quem são os liderados; o filtro é sempre no servidor.

## Liderados
Pessoas com vínculo ativo nos departamentos liderados. Ficam de fora o próprio líder, a conta de suporte, pessoas eliminadas ou inativas em Contactos. Uma pessoa em dois departamentos conta uma vez; com mais de um departamento, o nome do departamento aparece junto de cada pessoa.

## Blocos
Aparecem antes dos cards de pendências e do resumo do sistema.

| Chave | Conteúdo |
|---|---|
| `pendencias` | registos pendentes (regra de Pendências do processo) criados por liderados, nos menus visíveis; assunto e autor e, nas que o perfil do líder já lhe mostra, por baixo as primeiras 3 colunas da lista do processo (nas outras, a data em que foi criada); **Abrir** (botão com seta) em todas as que o perfil do líder já lhe mostra nesse processo; abrir não dá permissão de alterar. À cabeça, por data, quem está escalado e **respondeu que não**: assunto, nome, data e **Abrir**, que leva a esse registo da Escala para o líder trocar a pessoa. Também entra no sino. Sai quando a pessoa é trocada, muda a resposta ou a data passa. Cada assunto é um **card próprio**: o nome do assunto no título, com a contagem ao lado, e por baixo uma linha por pessoa (3 e "Ver mais"). Etiqueta do nome vermelha quando a escala ficou sem pessoa (recusada ou troca fora do prazo) e amarela nas outras pendências. O assunto é o Título das Pendências do processo e, na escala, `own_records_view.title` (vazio = nome do menu). Sem o nome "Para resolver" no Home; o título do bloco só serve de rótulo na configuração |
| `presencas` | sem cartão próprio: é a subsecção **Aguardando confirmação** dentro de `equipa` (título do bloco). Quem está escalado nos departamentos liderados, de hoje em diante, e ainda não respondeu, com as datas por baixo do nome. Máximo 3 linhas e **Ver mais**. Lê a ligação de `docs/specs/minhas-escalas-v1.md`; numa entidade sem escala, a subsecção não aparece. Desligar o bloco tira a subsecção. |
| `trocas` | cartão próprio **Solicitações de troca**, sempre amarelo, com o ícone da Escala de trabalho, logo depois dos cartões vermelhos e antes de Ausências. Troca de escala, não assiduidade. Lista as trocas pedidas que ninguém aceitou, incluindo as do próprio líder e as de quem está ausente, com a data em etiqueta amarela. Sem trocas, o cartão não aparece. A poucos dias da data a troca passa para `pendencias` (vermelho) e para o sino, e sai deste cartão: cada pedido aparece num só cartão. Fica aqui se não puder aparecer no vermelho (pessoa ausente, ou bloco `pendencias` desligado e sem acesso para abrir) |
| `a_seguir` | Título padrão "Assiduidade equipa 14+", ícone do menu Frequência dos cultos. 14 dias: ausências dos liderados (em curso incluídas, só nome e período; datas = dois primeiros campos de data do processo Ausências) e, para quem vê a Agenda, os eventos de todos os departamentos que o perfil deixa ver, com o departamento-alvo ao lado (3 e "Ver mais") |
| `equipa` | cartão **A minha equipa**: número de liderados. Duas subsecções: **Disponibilidade por preencher** (quem não preencheu a disponibilidade mensal) e **Aguardando confirmação** (`presencas`), cada uma com 3 linhas e **Ver mais**. |

Quando há alguma, o card **Ausências por confirmar** (etiqueta amarela e contagem ao lado, 3 e "Ver mais"): uma linha por escala de quem se ausenta, com a seta que abre essa escala para o líder trocar a pessoa (`docs/specs/minhas-escalas-v1.md`, "Ausências"). Tem card próprio, com ou sem o bloco `pendencias` ligado, e não entra no número dos cards de pendências. Essas escalas não se repetem em `pendencias` nem em `presencas`.

**Configuração:** Definições > Menu > Home > Geral > Blocos do líder (mostrar, título, ordem), gravada em `menu_config.leader_blocks`. Permissão: Editar em Sessões.

**Listas compridas:** mostram 3 linhas e "Ver mais (N)", que abre e fecha só essa lista. Com um card aberto, os outros não esticam. Uma lista nova num card usa a mesma macro, `see_more` (`templates/macros/home_see_more.html`).

**Departamentos sem líder:** o que ninguém confirmou ou foi recusado aparece num card com o nome do menu da escala e a etiqueta "Sem líder", por departamento, a quem pode Editar esse menu com a Condição "todos os registos". Não entra no sino. Código: `leaderless_scale_blocks_v1`.

Um bloco sem dados continua visível com uma frase curta. Código: `appgenesis/services/leader_home.py`; markup: `templates/partials/home_leader_blocks_v1.html`.

O app mostra os mesmos blocos pela mesma ordem: `docs/specs/api-app-v1.md`.

## Regras globais dos cartões

- Um cartão com status vermelho vem sempre primeiro.
- Cada linha de pessoa: nome, função e data numa única linha (nome à esquerda, função no meio, data à direita). Vale para todos os cartões.
