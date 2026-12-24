# Minhas Escalas v1

**Problema:** quem serve não tem onde ver as suas próximas escalas, e o líder não sabe quem pode vir.

O menu **Minhas Escalas** tem uma aba, **Atribuídos a mim**: cada pessoa vê só as suas escalas, de hoje em diante, e responde se pode servir. O líder vê a resposta na Escala de trabalho.

## Regras

- É uma vista: não tem registos próprios. Lê os da Escala de trabalho e grava lá a resposta.
- Aparecem os registos ativos da entidade em que a pessoa está a trabalhar, com data de hoje ou posterior (dia de Lisboa), em que o Colaborador é a pessoa ligada à conta. A data mais próxima vem primeiro. Sem data, não aparece.
- O registo da Escala guarda o nome. Se houver duas pessoas com o mesmo nome na entidade, só contam os departamentos onde quem está a ver tem vínculo ativo.
- Só saem do servidor os campos que a vista tem: Data, Departamento, Função, Sala e Presença.
- Só a Presença se altera, e só com as opções da lista. Não se cria, copia, elimina nem inativa nada aqui. O servidor confirma sempre que o registo é de quem responde.
- O que falta responder aparece à própria pessoa na Home (um card com 3 escalas, a mais próxima primeiro, "Ver mais" e **Responder**) e no sino. Sai quando ela responde, com qualquer das opções, ou quando a data passa.
- Pode mudar-se a resposta enquanto a data não passar.

## Solicitar troca

Para quem já confirmou e afinal vai faltar.

- Numa escala **Confirmada**, a linha mostra **Solicitar troca**. Depois de pedir, mostra **Troca solicitada**, que cancela o pedido. Até alguém aceitar, a escala continua a ser de quem pediu.
- **Quem recebe:** no card "Solicitação de troca" da Home e no sino, os colegas com vínculo ativo no mesmo departamento e com a mesma função, que possam servir nesse dia.
- **Quem não recebe nem pode aceitar:** quem está ausente ou faz anos nesse dia, quem já tem a mesma função nessa data e quem já serve noutra função que não se acumula (`docs/specs/escala-automatica-v1.md`, 4.3). O descanso de 7 dias não impede: vale ao gerar a escala, não para quem se oferece.
- **Aceitar:** o primeiro a aceitar fica com o lugar, já Confirmado, e quem pediu sai dessa data. É uma substituição: não se trocam datas. O servidor volta a verificar tudo nesse momento, com o mesmo bloqueio de Publicar.
- **Líder:** vê os pedidos em aberto em "Solicitações pendentes", no bloco `presencas`. A `leader_days` dias da data (7), o pedido passa também para "Para resolver" e para o sino dele, para trocar a pessoa à mão.
- **O pedido fecha** quando alguém aceita, quando é cancelado, quando a pessoa muda a resposta, quando o líder troca a pessoa ou a data, ou quando a data passa.
- Se os dados do departamento não permitirem verificar as regras (por exemplo, dois nomes iguais), ninguém recebe o pedido e ele fica com o líder.
- Na fila da escala automática conta como uma troca à mão: a vez é de quem ficou.

## Na Escala de trabalho

- O campo **Presença** é opcional e só de leitura: quem responde é a pessoa.
- Editar a escala mantém a resposta. Trocar a pessoa ou a data limpa-a. Um registo novo ou copiado nasce sem resposta.
- O líder vê na Home quem ainda não respondeu (bloco `presencas`) e, em "Para resolver" e no sino, quem respondeu "Não posso": `docs/specs/home-lider-v1.md`.
- Responder "Não posso" não tira a pessoa da escala: quem decide a troca é o líder.

## Permissões

O menu é da entidade Owner, em Geral e com visibilidade Default: aparece em todas as entidades, como Agenda e Ausências. Só o Owner configura os campos.

O acesso vem das funções e perfis: Exibir mostra o menu, Editar deixa responder, pedir troca e aceitar. O perfil é do Owner e está na função que todos têm (Dados Básicos). O perfil usa a condição Todos os registos, porque a vista já só traz os do próprio.

## Configuração

Nada depende do nome do menu ou dos campos.

| Menu | Chave em `menu_config` | Conteúdo |
|---|---|---|
| Minhas Escalas | `own_records_view` | `menu`, `person`, `date`, `department`, `answer`, `confirmed` (a opção que confirma), `title` (assunto que o líder vê quando alguém responde que não), `swap` = {`title`, `leader_days`} (sem ela, não há Solicitar troca) |
| Escala de trabalho | `answer_field` | `field`, `resets_with` |

Rótulos, opções e cores da Presença editam-se em Definições > Menu. As opções estão nos dois menus: ao mudar uma, mudar a outra. Se mudar o texto da opção que confirma, mudar também `confirmed`.

`python -m scripts.menu_lugares_escala_v1 --minhas-escalas --menu-escala <menu> --entidade <id>` cria o menu na entidade Owner e acrescenta a Presença à Escala da entidade indicada. Só grava com `--gravar`. O perfil e a função criam-se à parte, em Administrativo.

## Implementação

- `appgenesis/services/own_records_view.py`: lista, resposta e campos só de leitura.
- Ligado em `services/page.py` e `routes/profile/handlers/process_data.py`.
- Trocas: `appgenesis/services/scale_swaps.py` e a rota `POST /users/profile/scale-swap` (`routes/profile/handlers/scale_swap.py`). O pedido é a chave interna `scale_swap__request` no registo da Escala: não sai no formulário nem passa para as cópias.
- No ecrã, `applyOwnRecordsLayoutV1` mostra um só cartão, com o nome da aba e sem criar.
- Testes: `tests/test_minhas_escalas_v1.py` e `tests/test_solicitar_troca_v1.py`.
