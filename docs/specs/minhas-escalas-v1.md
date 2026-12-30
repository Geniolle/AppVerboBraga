# Minhas Escalas v1

**Problema:** quem serve não tem onde ver as suas próximas escalas, e o líder não sabe quem pode vir.

O menu **Minhas Escalas** tem uma aba, **Atribuídos a mim**: cada pessoa vê só as suas escalas, de hoje em diante, e responde se pode servir. O líder vê a resposta na Escala de trabalho.

## Regras

- É uma vista: não tem registos próprios. Lê os da Escala de trabalho e grava lá a resposta.
- Aparecem os registos ativos da entidade em que a pessoa está a trabalhar, com data de hoje ou posterior (dia de Lisboa), em que o Colaborador é a pessoa ligada à conta. A data mais próxima vem primeiro. Sem data, não aparece.
- O registo da Escala guarda o nome. Se houver duas pessoas com o mesmo nome na entidade, só contam os departamentos onde quem está a ver tem vínculo ativo.
- Só saem do servidor os campos que a vista tem: Data, Departamento, Função, Sala e Presença.
- Só a Presença se altera, e só com as opções da lista. Não se cria, copia, elimina nem inativa nada aqui. O servidor confirma sempre que o registo é de quem responde.
- O que falta responder aparece à própria pessoa na Home (um card com 3 escalas, a mais próxima primeiro, "Ver mais" e um botão por cada opção de resposta; as que não confirmam pedem confirmação) e no sino. Cada linha mostra tudo o que está preenchido, incluindo a sala. Sai quando ela responde, com qualquer das opções, ou quando a data passa.
- As já confirmadas, de hoje em diante, ficam num card à parte com a etiqueta "Confirmado". Não contam como pendência nem entram no sino.
- Pode mudar-se a resposta enquanto a data não passar.

## Solicitar troca

Para quem já confirmou e afinal vai faltar.

- Numa escala **Confirmada**, a linha mostra **Solicitar troca**. Depois de pedir, mostra **Troca solicitada**, que cancela o pedido. Até alguém aceitar, a escala continua a ser de quem pediu.
- **Quem recebe:** no card "Solicitação de troca" da Home e no sino, os colegas com vínculo ativo no mesmo departamento e com a mesma função, que possam servir nesse dia.
- **Quem não recebe nem pode aceitar:** quem está ausente ou faz anos nesse dia, quem já tem a mesma função nessa data e quem já serve noutra função que não se acumula (`docs/specs/escala-automatica-v1.md`, 4.3). O descanso de 7 dias não impede: vale ao gerar a escala, não para quem se oferece.
- **Aceitar:** o primeiro a aceitar fica com o lugar, já Confirmado, e quem pediu sai dessa data. É uma substituição: não se trocam datas. O servidor volta a verificar tudo nesse momento, com o mesmo bloqueio de Publicar.
- **Aviso a quem pediu:** no card "Troca aceite" da Home e no sino, com quem ficou, a data e a função. Sai com **OK** ou quando a data passa.
- **Líder:** vê os pedidos em aberto em "Solicitações pendentes", no bloco `presencas`. A `leader_days` dias da data (7), o pedido passa também para "Para resolver" e para o sino dele, para trocar a pessoa à mão.
- **O pedido fecha** quando alguém aceita, quando é cancelado, quando a pessoa muda a resposta, quando o líder troca a pessoa ou a data, ou quando a data passa.
- Se os dados do departamento não permitirem verificar as regras (por exemplo, dois nomes iguais), ninguém recebe o pedido e ele fica com o líder.
- Na fila da escala automática conta como uma troca à mão: a vez é de quem ficou.

## Ausências

- A ausência grava-se sempre. Se a pessoa estiver na escala num desses dias, do primeiro ao último, a ausência **aguarda o líder**: a mensagem ao gravar diz o dia, a função e o departamento, e não é preciso marcá-la outra vez.
- **Quem se ausenta** vê na Home o card "Ausência em aberto" e, no menu Ausências, a etiqueta **Aguarda o líder** (amarela) ou **Confirmada** (verde). Ao abrir a que aguarda, por baixo dos campos aparece um aviso com o motivo: o dia, o departamento e a função em que já está escalado. Quando a ausência fica confirmada, recebe na Home e no sino "Ausência confirmada", até **OK** ou a ausência acabar. Enquanto aguarda, deixa de lhe ser pedido que responda a essas escalas.
- **Líder:** vê o grupo "Ausências por confirmar" na Home, no cimo de "Para resolver", e no sino, com o nome, o período e cada escala dos departamentos que lidera. O motivo não aparece. A seta de cada linha abre essa escala no menu Escala, onde troca a pessoa.
- **Quem entra** ainda tem de confirmar: a escala aparece-lhe por responder.
- **Fica confirmada** quando a pessoa já não estiver em nenhuma escala desses dias, seja pelo menu Escala ou porque um colega aceitou a troca. Com escalas de vários departamentos, faltam todos os líderes. O estado calcula-se da Escala: se voltarem a pôr a pessoa nesses dias, volta a aguardar.
- Só contam as escalas ativas de hoje em diante. Uma ausência em aberto já conta como ausência na escala automática e nas trocas.
- Um departamento sem líder não tem quem receba o pedido: resolve-se no menu Escala.
- **Permissões:** o líder precisa de Editar na Escala, nesse departamento, como se a alterasse à mão.
- **Eliminar:** uma ausência que acaba hoje ou depois elimina-se mesmo ativa, sem a inativar antes. No app, desliza-se a linha para a esquerda e toca-se na lixeira. Precisa da ação Eliminar no perfil. As já acabadas não se eliminam no app. É a exceção à regra "só se eliminam inativos", que se mantém nos outros menus.
- Sem configuração nova: usa `auto_scale.absences` e `auto_scale.scale` da Escala e `own_records_view`.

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
- Trocas: `appgenesis/services/scale_swaps.py` e a rota `POST /users/profile/scale-swap` (`routes/profile/handlers/scale_swap.py`). O pedido é a chave interna `scale_swap__request` no registo da Escala e o aviso de aceite é `scale_swap__accepted`: não saem no formulário nem passam para as cópias.
- Ausências: `appgenesis/services/scale_absences.py` e a rota `POST /users/profile/scale-absence` (`routes/profile/handlers/scale_absence.py`). A chave interna `scale_absence__waiting`, no registo da ausência, só serve para o aviso de confirmada.
- No ecrã, `applyOwnRecordsLayoutV1` mostra um só cartão, com o nome da aba e sem criar.
- Testes: `tests/test_minhas_escalas_v1.py` , `tests/test_solicitar_troca_v1.py` e `tests/test_ausencia_na_escala_v1.py`.
