# Home do líder de departamento (v1)

## Quem vê
Quem tem um vínculo ativo com o cargo **Líder** num departamento ativo da entidade ativa. O cargo diz quem são os liderados; o filtro é sempre no servidor.

## Liderados
Pessoas com vínculo ativo nos departamentos liderados. Ficam de fora o próprio líder, a conta de suporte, pessoas eliminadas ou inativas em Contactos. Uma pessoa em dois departamentos conta uma vez; com mais de um departamento, o nome do departamento aparece junto de cada pessoa.

## Blocos
Aparecem antes dos cards de pendências e do resumo do sistema.

| Chave | Conteúdo |
|---|---|
| `pendencias` | registos pendentes (regra de Pendências do processo) criados por liderados, nos menus visíveis; só processo, autor e data; **Abrir** só para quem já recebe a pendência desse processo |
| `a_seguir` | 14 dias: ausências dos liderados (em curso incluídas, só nome e período; datas = dois primeiros campos de data do processo Ausências) e, para quem vê a Agenda, reuniões dos departamentos liderados e eventos sem departamento-alvo (máximo 5) |
| `equipa` | número de liderados e quem não preencheu a disponibilidade mensal nos departamentos liderados |

**Configuração:** Definições > Menu > Home > Geral > Blocos do líder (mostrar, título, ordem), gravada em `menu_config.leader_blocks`. Permissão: Editar em Sessões.

Um bloco sem dados continua visível com uma frase curta. Código: `appgenesis/services/leader_home.py`; markup: `templates/partials/home_leader_blocks_v1.html`.
