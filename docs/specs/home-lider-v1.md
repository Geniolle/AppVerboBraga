# Home do líder de departamento (v1)

## Quem vê
Quem tem um vínculo ativo com o cargo **Líder** num departamento ativo da entidade ativa. O cargo diz quem são os liderados; o filtro é sempre no servidor.

## Liderados
Pessoas com vínculo ativo nos departamentos liderados. Ficam de fora o próprio líder, a conta de suporte, pessoas eliminadas ou inativas em Contactos. Uma pessoa em dois departamentos conta uma vez; com mais de um departamento, o nome do departamento aparece junto de cada pessoa.

## Blocos
Aparecem antes dos cards de pendências e do resumo do sistema.

| Chave | Conteúdo |
|---|---|
| `equipa` | número de liderados e quem não preencheu a disponibilidade mensal nos departamentos liderados |

Um bloco sem dados continua visível com uma frase curta. Código: `appgenesis/services/leader_home.py`; markup: `templates/partials/home_leader_blocks_v1.html`.
