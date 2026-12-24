# Escala automática (v1)

**Estado:** etapas 1 (configuração na Equipa), 2 (Lugares; as funções que se acumulam passaram para Departamentos), 3 (motor em simulação), 4 (rascunho e revisão) e 5 (publicar e anular) implementadas; o resto está por aprovar.
**Primeiro departamento:** Diaconato.
**Destino no repositório:** `docs/specs/escala-automatica-v1.md`.

## 1. Fonte da verdade

1. **A lógica dos scripts manda.** São o `motor.py`, os scripts de preenchimento e os documentos `CONCEITO_*` do repositório `VerboBragaGest-o`. Se o código e o documento divergirem, vale o código.
2. **A folha e a escala de 2026 são só consulta.** Podem ter escalas que não se cumpriram. Nenhuma regra, quantidade ou limite deste documento vem delas.
3. **O que muda em relação aos scripts está na secção 6**, com o motivo. O resto segue o motor.

Os dados passam da folha para a base de dados do AppGenesis. Tudo é configuração: o código não conhece nomes de departamentos, funções, cargos, menus ou pessoas.

## 2. Resultado pretendido

O líder manda gerar. O sistema calcula uma **Ronda**, escolhe as pessoas pela fila e pelas regras, e explica cada escolha. O líder revê, ajusta e publica. Só a publicação cria registos na **Escala de trabalho**.

**Fora da v1:** temas e níveis (Sénior, Pleno, Júnior), reservas fixas recorrentes, "Atribuir aos recados" e avisos. Pertencem aos Ministros, que ainda não existem como departamento na app.

## 3. Conceitos dos scripts

| Conceito | Significado |
|---|---|
| **Grupo** | Departamento + Função + Dia da semana. Cada grupo tem a sua fila |
| **Fila (hierarquia)** | Pessoas do grupo por Prioridade. O número menor vai primeiro |
| **Cursor** | Última pessoa que gastou a sua vez. A geração seguinte continua na pessoa a seguir e volta ao início no fim da fila |
| **Ronda** | Tantas datas quantas as pessoas do grupo, prolongadas até fechar o mês. Nenhum mês fica dividido |
| **Ronda completa** | Todos participaram e as obrigações do mês estão cumpridas. Se alguém ainda não participou, entra o mês seguinte inteiro |

### 3.1 O que gasta a vez na fila

| Escolha | Gasta a vez | Conta para a Repetição mensal |
|---|---|---|
| Normal, pela fila | Sim | Sim |
| Repetição mensal adicional | Não | Sim |
| Alocar todos os meses | Não | Sim |
| Ceia | Não, tem ciclo próprio | Sim |
| Resgate, lacuna e reorganização | Não | Sim |

Quem é saltado por um bloqueio não perde a vez.

## 4. Configuração

**Princípio:** cada dado tem um só dono e um só sítio. A configuração de cada pessoa fica no seu vínculo ao departamento, onde já estão o cargo e a função. Não há um ecrã novo de regras.

| Quem decide | O quê | Onde |
|---|---|---|
| Colaborador | Quantas vezes por mês quer servir e com quem está ligado | **Meus dados** (já existe) |
| Líder | Função, hierarquia, se pode ajudar mais e as restantes opções | **Equipa** (a função já existe) |
| Líder | Quantas pessoas cada culto precisa | **Lugares** (novo) |
| Administrador | Que funções se acumulam na mesma data | **Definições > Departamentos**, na linha de cada função |

O menu Lugares é criado **logo em lista** (referência: menu Ensaio): cards de ativos e inativos, botão **+**, pesquisa, uma linha por registo que abre por baixo e rodapé Mais / Menos.

### 4.1 Configuração por pessoa e departamento

**O que o colaborador diz, em Meus dados.** O líder vê na Equipa, mas não altera.

| Campo | Regra do script | Se ficar vazio |
|---|---|---|
| Disponibilidade mensal | Repetição mensal: **total** de vezes no mês | 1, com aviso ao líder |
| Ligação de escala | Sincronizar: servem **na mesma data**, mesmo noutra função | Ninguém |

- **Vale para todo o departamento.** Nos scripts o total era por função e dia. Agora a pessoa diz quanto quer servir no departamento, e todas as suas funções somam para esse total. Duas funções no mesmo dia contam uma vez.
- **De texto para número:** as opções atuais são 1 a 4 vezes ao mês e "Sempre que necessário". O número de cada opção fica na configuração do menu, não no código. Uma opção sem número, como "Sempre que necessário", vale 1 vez por mês e a pessoa pode ser chamada para lacunas.

**O que o líder define, na Equipa**, na linha do departamento, por baixo da função:

| Campo | Regra do script | Se ficar vazio |
|---|---|---|
| Função no departamento (já existe) | As funções que a pessoa pode fazer | Não entra na escala |
| Hierarquia | Prioridade: posição na fila | Fim da fila |
| Pode ajudar mais | Alocação extra: vezes a mais quando faltam pessoas | Não |

**Mais opções**, recolhidas, só para casos especiais:

| Campo | Regra do script | Se ficar vazio |
|---|---|---|
| Dias de culto | Dia da semana: domingo, quarta ou ambos | Todos |
| Semana preferencial | 1.ª a 4.ª ou última. **Só pode servir nessa semana**, e aí passa à frente de quem não tem preferência | Sem preferência |
| Alocar todos os meses | Sim: serve em cada mês da Ronda. Não: só no mês em que chega a sua vez | Não |
| Ceia alternada | Entra no ciclo do 1.º domingo do mês | Não |

- **Nada é obrigatório.** Com função e sem mais nada, a pessoa já entra na escala com os valores por defeito.
- **Uma configuração por departamento.** Vale para todas as funções da pessoa nesse departamento. No `BP ALGORITIMO` ninguém tem duas regras configuradas no mesmo departamento. Se um dia for preciso separar por função, acrescenta-se depois.
- **Quem pode ajudar mais** pode servir acima da disponibilidade que indicou. Por isso é o líder que o ativa, depois de falar com a pessoa.
- **O próprio líder:** hoje a Equipa não o mostra. Se tiver função no departamento, passa a ver a sua linha para configurar a escala. O cargo continua fechado.
- **Dois cargos no mesmo departamento:** a configuração é da pessoa, por isso grava-se igual nas duas linhas. Se as disponibilidades forem diferentes, vale a menor.

**O que sai do `BP ALGORITIMO`**

| Coluna | Na app |
|---|---|
| Nome, Email, Departamento, Função, Email do líder | Já vêm do vínculo e do cargo Líder |
| Ativo, Eliminar da escala, Status eliminação | Estado do vínculo e do colaborador |
| Colaborador substituto | Troca no rascunho (secção 7) |
| Perfil de autorização | Funções e perfis da app |
| Semana alternada | Deixa de ser campo (secção 6, correção 3) |
| Tema, Tipo de alocação, Intervalo de meses, Data de início, Atribuir aos recados, Sincronizar sem alocação | Fora da v1 |

### 4.2 Lugares da escala

Os scripts dizem **quem** serve, mas não **quantas pessoas** o Diaconato precisa. O motor preenche um lugar por função e data. Na app, o líder define no menu **Lugares da escala**:

| Campo | Regra |
|---|---|
| Departamento, Função | Só as funções registadas nesse departamento. Sem registo, a função não é escalada |
| Sala | Só aparece nos departamentos que a usam, pela mesma regra da Escala |
| Dia da semana | Os mesmos dias da Equipa |
| Semana do mês | "Todas", ou uma das semanas usadas na Equipa |
| Quantidade de pessoas | 1 a 10 |

- Só há um registo ativo por Departamento, Função, Sala, Dia e Semana. Duas quantidades para o mesmo lugar são recusadas.
- **Uma semana específica substitui "Todas" nessa semana**, não soma. Com 2 pessoas em "Todas" e 3 na "1.ª semana", o 1.º domingo precisa de 3.
- **Ceia:** um registo só com "1.ª semana" ao domingo.
- **Diaconato:** nenhuma quantidade está preenchida, porque não há regra nos scripts. É a decisão 1 da secção 10.

### 4.3 Funções que se acumulam na mesma data

Substitui a aba `Excluse`, que diz que funções **não** se podem acumular no mesmo dia. Não há tabela à parte: cada função, em **Definições > Departamentos**, tem o campo **Acumula no mesmo dia?**.

| Opção | A pessoa pode ter, na mesma data |
|---|---|
| Não acumula, ou por marcar | Só esta função |
| Só no mesmo departamento | Outras funções deste departamento que também o permitam |
| Pode acumular | Também funções de outros departamentos marcadas com Pode acumular |

- **As duas funções têm de o permitir.** A regra vale nos dois sentidos. Na `Excluse`, 18 pares estavam proibidos só num, e o resultado dependia de quem era escalado primeiro.
- **Por marcar não acumula:** um esquecimento deixa um lugar por preencher, em vez de pôr alguém em dois sítios. E marcar as que podem dá menos trabalho: 16 das 34 funções da folha.
- **A mesma função duas vezes na mesma data**, por exemplo em duas salas: ao gerar a escala é sempre recusada. À mão, só se a função acumular (qualquer opção menos "Não acumula").
- **Ao gravar a Escala à mão** (criar, mudar a pessoa, a data ou a função, ou reativar) vale a mesma regra. Se não se acumulam, não grava e a mensagem diz onde a pessoa já está. Um registo antigo continua a poder ser editado sem mexer nesses campos. Código: `appgenesis/services/auto_scale/sharing.py`.
- **Comparação com a folha:** Diaconato com "Pode acumular", Louvor com "Só no mesmo departamento" e Crianças com "Não acumula" dão o mesmo que a `Excluse` nos 105 pares destes três departamentos.
- **Limite conhecido:** ao entrarem mais departamentos, esta opção é mais rígida do que a folha (ex.: a folha deixa o Louvor acumular com Ministro) e não distingue pares isolados (ex.: Ministro com Auxiliar). Decide-se na etapa 7.
- Num par sincronizado, cada pessoa ocupa o seu lugar. A regra continua a valer para cada uma.
- Ausências e aniversários bloqueiam sempre e não se registam aqui.

**Comandos** (`scripts/menu_lugares_escala_v1.py`; só gravam com `--gravar` e não tocam em funções nem perfis):
- `--menu-escala <chave> --menu-equipa <chave> --entidade <id>`: cria o menu Lugares.
- `--acumular --entidade <id>`: acrescenta o campo a cada função. Não marca nenhuma.

Os nomes das opções editam-se em Definições > Menu; depois de os mudar, corre-se outra vez `configurar` (4.4).

O menu **Incompatibilidades da escala**, criado na etapa 2, deixa de ser lido. Retira-se da app à parte, com os seus perfis.

### 4.4 Dados que já existem na app

| Script | AppGenesis |
|---|---|
| `BP SERVICE` (pessoas) | `entity_department_memberships` |
| Data de nascimento | `entity_members.birth_date` |
| `ASSIDUIDADE1` a `30` | Registos ativos do menu Ausências |
| `AppAnualGlobal` | Registos ativos da Escala de trabalho |
| Dias de culto | Dia da semana dos Lugares da escala |
| Repetição mensal | `entity_department_memberships.availability`, em Meus dados |
| Sincronizar com | `scale_link_entity_member_id`, "ligação de escala", em Meus dados |
| Funções da pessoa | `entity_department_memberships.positions`, na Equipa |
| `LOG_AUDITORIA` | Rascunhos (secção 8) e `process_record_audit` |

A ligação entre campos fica em `menu_config["auto_scale"]` do menu Escala. Sem ela, não se pode gerar. Guarda as chaves dos campos da Escala, dos Lugares e das Ausências, o campo e as opções de acumular funções, o número de cada opção de disponibilidade, os dias, as semanas e o dia da Ceia.

**Comandos** (`scripts/escala_automatica_v1.py`):
- `configurar`: reconhece os campos e mostra a ligação. Só grava com `--gravar`.
- `simular`: mostra a escala proposta de um departamento, com motivos e avisos. **Nunca grava.**

**Dias de culto:** vêm do dia da semana dos Lugares; `entity_work_days_v1` não é usado. As datas sem culto indicam-se ao gerar.

## 5. Como o motor decide

### 5.1 Ordem de trabalho

1. **Ceia:** todos os primeiros domingos da Ronda, antes das outras datas.
2. **Datas normais**, por ordem do calendário, com todas as funções do departamento juntas.
3. **Lacunas:** depois de todas as datas normais, só com pessoas que têm Alocação extra e não têm "Alocar todos os meses". Ninguém repete antes de as outras passarem.
4. **Reorganização:** troca duas datas entre as pessoas das lacunas, se isso evitar um lugar vazio.
5. **Sem alocação:** só quando nenhuma hipótese resta.

Datas já preenchidas nunca são alteradas. Uma pessoa ocupa um só lugar por função e data.

**Prolongar a Ronda:** entra mais um mês quando alguém ainda não serviu e pode servir nesse mês. Quem não pode (ausência longa, por exemplo) fica num aviso e não prolonga a Ronda.

**Pessoas ligadas:** quando uma é escolhida, a outra ocupa um lugar da mesma data, mesmo noutra função. Se o lugar já estava dado, a última pessoa escolhida pela fila cede-o e mantém a sua vez. Se as regras não deixarem, há um aviso.

### 5.2 Quem pode concorrer

Quem falhar um destes pontos fica de fora, qualquer que seja a prioridade:

1. **Ceia:** no 1.º domingo só concorre quem tem Ceia alternada e ainda não serviu neste ciclo.
2. **Repetição mensal:** ainda não atingiu a sua disponibilidade do mês no departamento. A Ceia conta. Se a Ronda tiver mais lugares do que as pessoas conseguem cobrir, a Alocação extra soma-se a este total.
3. **Mês da sua vez:** sem "Alocar todos os meses", serve num só mês da Ronda.
4. **Outra função que não se acumula, ou ausência**, nessa data.
5. **Aniversário** nesse dia.
6. **Descanso entre dias diferentes:** 7 dias entre a mesma função ao domingo e à quarta, antes e depois.
7. **Semana preferencial:** não concorre noutra semana. Na Ceia este ponto não se aplica.
8. **Datas seguidas:** não serve em duas datas consecutivas do mesmo grupo.
9. **Descanso de 7 dias** desde a última vez na mesma função. Quem está sincronizado fica dispensado deste ponto.

### 5.3 Quem é escolhido

Entre os que podem concorrer:

1. quem tem uma obrigação do mês por cumprir (Repetição mensal ou Alocar todos os meses);
2. quem pediu esta semana;
3. a posição na fila, a partir do cursor;
4. a Prioridade (hierarquia).

**Sem reserva para a Ceia:** o motor original prevê que as pessoas da Ceia fiquem para o fim nos domingos normais, mas os scripts nunca a ativam. Não se aplica.

**Função só da Ceia:** se um departamento tiver uma função com lugares apenas no dia da Ceia, o ciclo é só dela e as outras funções têm um domingo normal. Sem essa função, aplica-se a regra dos scripts a qualquer função com pessoas da Ceia.

**Na Ceia**, entre quem ainda não serviu no ciclo, decide a Prioridade. Quem está impedido continua pendente para a Ceia seguinte.

### 5.4 Quando ninguém pode

Entra o **Resgate**, só para pessoas com Alocação extra e sem "Alocar todos os meses". Quem serviu há menos de 7 dias fica para o fim.

- **Deixam de bloquear:** total do mês, mês da sua vez e semana preferencial.
- **Continuam a bloquear:** função que não se acumula, ausência, aniversário, descanso de 7 dias na mesma função, datas seguidas e o total do mês já cumprido por uma Ceia.

## 6. O que melhora em relação aos scripts

**Correções.** Mantêm a regra e fazem-na funcionar como os documentos dizem:

| N.º | Nos scripts | Na app |
|---|---|---|
| 1 | Parte das Rondas passadas é recalculada, não lida | Lê sempre a escala publicada, incluindo trocas feitas à mão |
| 2 | Só o domingo limita cada pessoa a um mês da Ronda e continua a fila. À quarta sem tema, há pessoas que nunca são chamadas | A mesma regra em todos os dias |
| 3 | "Sincronizar colaborador" e "Semana alternada" não mudaram nenhum resultado nos testes | Sincronizar passa a ter efeito. Semana alternada deixa de ser campo: o descanso de 7 dias e as datas seguidas já a garantem, e no Resgate vale para todos |
| 4 | A reorganização não verifica o descanso entre domingo e quarta | Verifica todas as regras |
| 5 | O diagnóstico nem sempre coincide com a decisão | A explicação é gravada pela própria decisão |
| 6 | No Resgate, a pessoa com mais prioridade é sempre a primeira | As lacunas rodam entre todas as que têm Alocação extra |
| 7 | O Resgate entra durante as datas normais e pode gastar cedo quem serviria pela fila mais tarde | As lacunas só se preenchem depois das datas normais |
| 8 | No 1.º domingo, um grupo sem ninguém da Ceia ignora a posição na fila e as obrigações do mês | É um domingo normal, com a fila normal |
| 9 | Quem nunca pode servir prolonga a Ronda até 12 meses | Só prolonga quem pode servir no mês seguinte |

**Adaptações à app:**
- **Disponibilidade dita pela pessoa** e total por departamento, em vez de Repetição mensal definida pelo líder por função e dia (secção 4.1).
- **Uma configuração por pessoa e departamento**, na Equipa, em vez de uma linha por função e dia.
- **Vários lugares na mesma função:** partilham uma só fila, e a Ronda conta lugares em vez de datas. Uma pessoa ocupa um só lugar por data.
- **Pessoas identificadas pelo ID**, e não pelo nome.
- **Aviso antes de gerar:** compara os lugares com as pessoas disponíveis e diz quantos ficariam vazios.
- **Rascunho e revisão** antes de publicar.
- **Trocas feitas à mão** contam para a fila (secção 7).

**Não entra na v1.** Eram ideias minhas que mudariam a lógica dos scripts: escolher primeiro quem serviu menos vezes, tratar a semana preferencial como simples preferência e começar pelos lugares mais difíceis. A justiça vem da fila, do cursor e da Ronda.

### 6.1 Teste da lógica

Ano de 2027 em memória, com pessoas fictícias, um lugar por domingo e Repetição mensal 1. **Sem dados da folha.**

| Pessoas | Sem Alocação extra | Com Alocação extra |
|---|---|---|
| 6 | 6 vezes cada, 16 domingos vazios | 8 ou 9 vezes, nenhum vazio |
| 8 | 6 vezes cada, 4 vazios | 6 ou 7 vezes, nenhum vazio |
| 12 | 4 vezes cada, 4 vazios | 4 ou 5 vezes, nenhum vazio |

- Sem Alocação extra, os domingos vazios são os mesmos do motor original.
- À quarta, com a correção 2, 8 pessoas servem 6 vezes cada. No motor original serviam 12, 12, 12, 12, 4, 0, 0 e 0.
- Em 200 combinações de 16 pessoas com 5 grupos, ninguém ficou em dois lugares na mesma data, o descanso entre domingo e quarta foi sempre respeitado e a Ceia ficou equilibrada.
- **Ceia com mais de 12 pessoas:** o ciclo dura mais de um ano, porque só há 12 por ano. É o resultado normal da regra.

**Conclusão prática:** é preciso haver pessoas marcadas com "Pode ajudar mais", senão ficam datas vazias no fim das Rondas.

**Comparação do motor da etapa 3 com o `motor.py` original:** 1000 grupos fictícios ao domingo, com a mesma duração de Ronda e sem Alocação extra.

| Grupos | Mesmas escolhas e mesmo cursor |
|---|---|
| Com pessoas da Ceia | 959 em 959 |
| Sem ninguém da Ceia | 31 em 41 (correção 8) |

- **Com Alocação extra** há mais diferenças, pelas correções 6 e 7: em 600 grupos, 503 iguais e 97 diferentes. Em alguns casos o motor novo deixa um lugar vazio que o original preenchia, porque guarda a pessoa para a semana que pediu.
- **À quarta** não se comparou, por causa da correção 2.
- Os testes automáticos cobrem agora também o total somado entre funções, ausências, aniversários, pessoas ligadas, Alocar todos os meses, prolongamento da Ronda e reorganização.

## 7. Ecrã e fluxo do líder

São dois menus de lista normais, no padrão do Ensaio, sem ecrã próprio.

1. **Gerar escala:** o líder carrega no **+**, escolhe o departamento e a data de início e, se houver, escreve as datas sem culto. **Guardar calcula o rascunho**, porque é essa a opção por defeito do campo **Ao guardar**. O pedido fica com a **Situação** e o resumo: datas, lugares, vazios, quantas vezes serve cada pessoa e avisos. Só há um pedido ativo por departamento.
2. **Rascunho da escala:** uma linha por lugar, por ordem de data. A linha abre por baixo com o motivo, os outros candidatos por ordem e quem ficou de fora e porquê.
3. **Ajustar:** na linha só se mudam o Colaborador e **Fixar**. Trocar quem estava bloqueado é permitido, mas o motivo passa a avisar. A lista do Colaborador mostra só quem tem a função da linha, e mantém a pessoa já gravada. O servidor recusa quem não tem a função e a mesma pessoa duas vezes na mesma função e data, mesmo noutra sala. Para mudar alguém de sala, deixa-se primeiro vazia a linha onde já está.
4. **Gerar de novo:** abrir o pedido e guardar. Mantém o que está fixado, o que foi trocado e o que se deixou vazio de propósito; o resto é calculado outra vez.
5. **Descartar:** passar o pedido a Inativo. Os lugares ficam inativos até à geração seguinte, que os substitui.
6. **Publicar:** abrir o pedido, escolher **Publicar na Escala** em Ao guardar e guardar. Só aqui se criam registos na Escala, e só para os lugares com pessoa e data por vir. O pedido passa ao histórico (Inativo), para se poder criar o das datas seguintes.
7. **Anular:** abrir o pedido publicado, nos inativos, e escolher **Anular a publicação**. Passam a inativos os registos com data depois de hoje que ninguém alterou. Não elimina nada. Reativar o pedido calcula o rascunho outra vez; os ajustes feitos à mão antes de publicar não voltam.

Não se publica ao criar o pedido, nem quando se mudam as datas ao mesmo tempo: primeiro calcula-se e revê-se. Um pedido publicado não se altera nem se reativa.

**Exemplos de motivo**
- "Escolhido: é a sua vez na fila."
- "Escolhido: segunda vez no mês, porque indicou disponibilidade para 2. Não gasta a vez."
- "Fora: serviu há menos de 7 dias."
- "Fora: ausente nesta data."

O líder não vê o motivo da ausência nem qual é o outro departamento.

**Trocas feitas à mão (adaptação):** nos scripts, uma troca que não bate com a auditoria só gera um aviso. Na app, a pessoa que ficou na escala conta para o total do mês e para o descanso. A vez na fila é gasta por quem ficou, e quem saiu continua pendente: passa à frente na geração seguinte. Quem entrou só volta a ser chamado depois dos outros. Duas trocas cruzadas anulam-se.

## 8. Dados e publicação

**Configuração da pessoa:** uma coluna nova, `entity_department_memberships.scale_settings` (JSONB, opcional), ao lado de `positions`, com migração Alembic. Guarda só o que o líder preencheu; vazio significa valores por defeito. O servidor valida cada chave e valor. Disponibilidade e ligação continuam nas colunas atuais, sem cópia.

**Mudar o cargo:** hoje, mudar o Cargo desativa a linha e cria outra, e perdem-se a disponibilidade, a ligação e a função. Quando só muda o cargo no mesmo departamento, estes dados e `scale_settings` passam para a linha nova. Sair do departamento continua a limpar tudo.

**Lugares** ficam em `process_records`. **Acumular funções** fica na linha de cada função, em `departments.dynamic_values`.

**Rascunhos:** também em `process_records`, nos dois menus da secção 7. Sem tabelas novas nem migração: listas, acessos, Condição do departamento e auditoria são os que a app já tem.

- **Ligação:** `menu_config["auto_scale"]["drafts"]` da Escala diz que campo é o quê; os dois menus apontam para a Escala em `auto_scale_menu`.
- **Escolha original do motor:** a chave interna `auto_scale__choice` de cada lugar guarda pessoa, motivo, `intent`, se gasta a vez e quem ficou de fora. Cumpre o papel do `LOG_AUDITORIA` e não sai no formulário.
- **Código:** `appgenesis/services/auto_scale/drafts.py`, chamado pela gravação normal de registos, na mesma transação. Um erro desfaz tudo.
- **Criar os menus**, depois de `configurar`: `python -m scripts.menu_lugares_escala_v1 --rascunho --menu-escala <chave> --entidade <id>`. Só grava com `--gravar`.

**Origem dos registos publicados:** cada registo da Escala criado por uma publicação leva a chave interna `auto_scale__origin`: o pedido, quem o motor escolheu, se gasta a vez, se é da Ceia e uma marca dos campos publicados. É a única fonte da fila seguinte e do que se pode anular. Mantém-se quando o registo é editado à mão, não sai no formulário e não passa para as cópias.

**Cursor:** é a última escolha publicada com `consumes_turn`, confirmada por um registo ativo na Escala. Se essa pessoa já não estiver no grupo, usa-se a anterior. Sem nenhuma, começa no início da fila.

**Arranque:** os registos de 2026 não movem a fila nem o ciclo da Ceia, tal como a data de corte dos scripts. Continuam a contar para o descanso e para as datas seguidas.

**Publicar** é uma só transação, com bloqueio por departamento. Volta a validar as regras, os duplicados e a vaga única. Se algo mudou, não grava nada e mostra os conflitos. Publicar duas vezes não cria registos a dobrar.

- **Recusa sempre:** pessoa que saiu do departamento ou perdeu a função, lugar já preenchido ou que deixou de ser preciso, duplicado, vaga ocupada e campo obrigatório da Escala por preencher.
- **Recusa sempre, mesmo com Fixar ou já avisado:** a mesma pessoa duas vezes na mesma função e data.
- **Recusa, salvo com Fixar:** ausência, aniversário, função que não se acumula, mesma data ou descanso de 7 dias que surgiram depois do rascunho. O que o líder já viu como aviso não volta a parar.
- **Texto obrigatório da Escala** (hoje, o Período): recebe o nome do mês da data. `configurar` liga-o, e os nomes ficam na configuração.
- **Código:** `appgenesis/services/auto_scale/publish.py`.

**Nomes repetidos:** a Escala guarda o nome da pessoa. Se duas do departamento tiverem o mesmo nome, a geração para e pede que se corrija.

## 9. Acessos

Por funções e perfis de autorização, validados no servidor:

| Ação | Permissão |
|---|---|
| Gerar, gerar de novo e descartar | Exibir, Criar e Editar no menu Gerar escala |
| Ver e ajustar o rascunho | Exibir e Editar no menu Rascunho da escala |
| Publicar | Editar no Gerar escala e **Criar na Escala de trabalho**, nesse departamento |
| Anular | Editar no Gerar escala e **Editar na Escala de trabalho**, nesse departamento. Com a Condição Próprios registos, só os que a pessoa publicou |
| Ver e alterar lugares | As do menu Lugares, com a Condição Registos do departamento da função |
| Dizer que funções se acumulam | As de Definições > Departamentos |

| Configuração da pessoa | Permissão |
|---|---|
| Disponibilidade e ligação | O próprio, em Meus dados |
| Hierarquia, Pode ajudar mais e Mais opções | Editar no menu Equipa. O Objeto do perfil pode deixar cada campo só para ver |

O servidor confirma que quem grava lidera o departamento, como já faz com a função. O colaborador não vê a sua hierarquia.

Com a Condição **Registos do departamento da função**, o líder só trabalha nos departamentos que lidera. Os outros são recusados pelo servidor. Rascunhos não aparecem na Escala, no Home nem na Agenda.

## 10. Decisões em aberto

1. **Lugares do Diaconato:** quantas pessoas por culto em cada função, ao domingo e à quarta. Os scripts não o dizem.
2. **"Sempre que necessário":** implementado como 1 vez por mês na fila, e a pessoa pode ser chamada para lacunas. Falta o líder confirmar; muda-se na configuração.

**Decidido em 2026-12-23**
- **Configuração da pessoa:** fica na Equipa, por departamento. O colaborador diz quantas vezes quer servir; o resto é do líder.
- **Acumular funções no mesmo dia:** marca-se em cada função do departamento (4.3). No Louvor, a mesma pessoa pode cantar e tocar.
- **Descanso de 7 dias:** vale só para a mesma função, como nos scripts. Quem está na Portaria frente ao domingo pode estar na Portaria trás na quarta seguinte.

**Já respondido pelos scripts**
- **Casais ligados:** servem na mesma data.
- **Quem passa à frente:** a fila, por Prioridade e a partir do cursor.

## 11. Testes e aceitação

- Cada ponto da secção 5.2, com um caso que aceita e outro que recusa.
- Cada linha da tabela 3.1.
- Cada parâmetro da secção 4.1 muda pelo menos um resultado.
- Pessoa só com função entra com os valores por defeito.
- Duas funções no mesmo departamento somam para a mesma disponibilidade.
- Mudar o cargo mantém disponibilidade, ligação, função e configuração.
- O colaborador não grava campos do líder, nem o líder a disponibilidade.
- Casos de `test_motor`, `test_ceia_alternada`, `test_repeticao_mensal_atm`, `test_hierarquia_persistente` e `test_excluse` passados para a app. Uma diferença só é aceite se estiver na secção 6.
- Mesmos dados, mesmo resultado.
- Conflito ao publicar não grava nada. Líder de outro departamento e colaborador são recusados.
- Sem nomes de departamentos, funções ou menus no código do motor.

**Aceitação:** o líder do Diaconato revê uma Ronda completa e confirma que a usaria. A escala de 2026 pode servir de consulta, nunca de critério.

## 12. Etapas

Cada etapa é um PR, com testes, staging, CI verde e aprovação antes do merge.

| Etapa | Entrega | O que muda para o utilizador |
|---|---|---|
| 1 | Configuração da escala na Equipa e correção da mudança de cargo | Campos novos na linha de cada pessoa |
| 2 | Lugares, e opção de acumular em cada função | Uma lista para o líder e um campo em Departamentos |
| 3 | Motor, sem gravar, com os testes dos scripts | Nada |
| 4 | Rascunho e revisão | Gerar escala e Rascunhos |
| 5 | Publicar e anular | A escala automática passa a poder ser usada |
| 6 | Crianças e Louvor | Configuração |
| 7 | Ministros: temas, níveis e reservas fixas | Novas opções na Equipa |

**Antes da etapa 1 servir ao Diaconato:** precisa de um líder na app, porque a Equipa só mostra quem se lidera. Em 2026-12-23 não tinha.

**Nada a importar para o Diaconato:** no `BP ALGORITIMO`, as linhas deste departamento não têm nenhuma opção preenchida. O líder preenche na Equipa.

**Adam:** em cada etapa, avaliar o catálogo e a matriz de cobertura (`AGENTS.md`, secção 19).
