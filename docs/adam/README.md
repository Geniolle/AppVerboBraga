# Adam

Assistente funcional nativo do AppGenesis. O motor determina intenções por regras e sinónimos, consulta os serviços oficiais e apresenta resultados estruturados. A configuração opcional por entidade inicia desativada. O proprietário do sistema disponibiliza o Adam através das permissões existentes.

## Utilização

1. Abrir Administrativo → Adam com uma conta administradora da entidade.
2. Ativar o assistente nessa entidade. A execução de configurações e a monitorização preventiva são opções independentes. Depois de guardar, o botão Adam aparece no canto inferior direito.
3. Escrever um pedido conhecido, por exemplo «Quero criar um departamento», ou abrir Ações para pesquisar as capacidades disponíveis. Os nomes de pessoas, departamentos e menus são lidos na própria frase, só entre os que o utilizador já pode ver na entidade ativa; o Adam pede apenas o que falta. Uma escrita exige o nome completo ou o ID e mantém a confirmação.
4. Preencher os dados solicitados. Uma referência ambígua apresenta opções. Os nomes de utilizadores incluem o ID local da entidade.
5. Rever as evidências do diagnóstico ou o plano de configuração. Em operações de escrita, confirmar explicitamente. A associação de departamentos pode alterar as permissões efetivas do colaborador.
6. Consultar o histórico recente. Pode cancelar ou recomeçar uma conversa.

A capacidade `knowledge.explain` apresenta orientações e ligações às capacidades autorizadas. A interface tem navegação por teclado, estados de processamento e suporte a movimento reduzido.

## Perguntar por voz

Opção por entidade, desligada por defeito: Administrativo → Adam → «Permitir perguntas por voz». Com ela ativa, o painel mostra um microfone junto ao campo da pergunta. O texto aparece enquanto a pessoa fala, a escuta termina numa pausa e um novo toque continua a frase. Nada é enviado ao Adam sem a pessoa carregar em Enviar, para poder corrigir nomes e números.

- **Privacidade:** a voz é convertida em texto pelo browser (Web Speech API), que pode enviar o áudio à Google, à Apple ou a outro fornecedor. O AppGenesis não recebe nem guarda áudio, só o texto enviado. O aviso está por baixo do campo antes de a pessoa falar; durante a escuta mostra «A ouvir…».
- **Browsers:** o microfone só aparece quando o browser tem reconhecimento de voz. O Firefox não tem. Exige HTTPS e a autorização da pessoa.
- **Idioma:** português, na variante do browser (`pt-BR` ou `pt-PT`; sem ela, `pt-PT`), porque o Adam lê português.
- **App:** a mesma opção mostra o microfone no Adam da app, com o reconhecimento de voz do telemóvel. Regras: `docs/specs/adam-app-v1.md`.

## Preencher um registo por conversa

Opção por entidade, desligada por defeito: Administrativo → Adam → «Ajudar a preencher registos por conversa». Com ela ativa, quem escrever «Quero lançar um reporte» ou «Reporte departamento infantil» responde a uma pergunta de cada vez e, no fim, a página abre o formulário de criação já preenchido. **O Adam não grava nada:** a pessoa revê e carrega em Guardar.

- **Processos:** todos os de lista onde a pessoa pode criar registos. Contactos, Equipa e as vistas «os meus registos» ficam de fora. Sem dizer qual, o Adam mostra os que existem.
- **Campos perguntados:** os obrigatórios e os de Sim/Não, pela ordem do formulário. Os automáticos (ex.: Responsável) ficam com a regra de sempre. Os opcionais e as linhas repetidas (Multiplicar) preenchem-se no formulário; se faltar um obrigatório destes, o Adam diz qual.
- **Regras:** campos, opções, condições e validação são os do serviço oficial (`services/mobile_forms.py`), com a configuração da página já filtrada pelas permissões. Uma resposta inválida é recusada e perguntada outra vez.
- **Comandos:** «voltar» corrige a resposta anterior, «saltar» passa um campo que não é obrigatório e «cancelar» termina. Na data há o botão Hoje; também se aceita «ontem», «28/12» ou «2 de janeiro».
- **Privacidade:** as respostas ficam na memória do servidor durante 30 minutos e passam ao formulário pela memória do separador (`sessionStorage`), lida uma vez e apagada. Nunca vão para o histórico nem para o endereço. O histórico só guarda o início e o fim.
- **Limites:** até 4000 caracteres por resposta. Recarregar a página ou reiniciar o servidor a meio obriga a começar de novo. No app ainda não existe: o Adam continua a explicar os passos.

## Administração

A permissão administrativa de edição dá acesso à aba Administrativo → Adam, onde é possível ativar o assistente e configurar execução e monitorização. Um utilizador comum, como um líder, usa o Adam através de uma função cujo perfil de autorização tenha o Menu de origem **Adam** (na sessão do Administrativo) com Exibir. É uma permissão própria: não cria um menu na barra lateral nem dá acesso ao Administrativo ou às Definições. O perfil antigo, com o Administrativo e o cabeçalho Adam, continua a funcionar até ser alterado. As capacidades individuais continuam a exigir as permissões funcionais.

A ativação e o histórico são guardados no armazenamento por entidade existente (`entity_menu_data`) sob a chave de menu `adam`. Não há nova tabela ou migration. Desativar a opção de execução invalida novos planos e bloqueia a confirmação de planos anteriores. A confirmação expira após dez minutos.

## Arquitetura

- `domains/adam/catalog.py` contém o catálogo fechado, sinónimos, parâmetros e tipo de operação.
- `context.py` resolve autenticação, entidade, módulos e autorização existente.
- `diagnostics.py` consulta dados atuais, incluindo departamentos, cargos, funções efetivas e acessos. `record_diagnostics.py` avalia as condições de visibilidade e leitura oficiais para um registo autorizado, sem devolver seus valores.
- `record_scope.py` explica porque uma pessoa vê todos, parte ou nenhum dos registos de um menu.
- `names.py` reconhece os nomes na frase e `teams.py` responde sobre equipas, líderes e contagens, no alcance de quem pergunta.
- `understanding.py` lê a frase antes de escolher a ação: conversa, recusas, dúvidas e continuação (A4), erros de escrita e duas perguntas (A5).
- `process_guide.py` explica como usar um processo (A3), a partir da configuração da entidade.
- `record_fill.py` pergunta os campos de um registo novo e entrega os valores ao formulário do site, sem gravar.
- `knowledge.py` contém orientação funcional e relações entre capacidades e dependências.
- `execution.py` prepara e verifica as configurações. Reutiliza os repositórios oficiais de departamentos, perfis e funções e a infraestrutura de transportes, quando ativa.
- `user_creation.py` reutiliza o caso de uso de utilizadores em modo de criação pendente, com transação controlada pelo Adam e sem envio de convite.
- `profiles.py` cria perfis de consulta de registos próprios, restringindo a origem ao âmbito visível e aos objetos/abas do ator.
- `function_assignment.py` permite associar e retirar perfis ou funções locais comuns, preservando as outras atribuições manuais.
- `membership.py` usa o serviço oficial de vínculos. Admite acrescentar ou retirar um par departamento/cargo em configuração simples de Contactos, com acesso integral às regras de edição. Configurações particulares são recusadas até existir um caso de uso partilhado capaz de aplicar todas as validações.
- `configuration_changes.py` valida estados e associações automáticas por departamento/cargo, protegendo funções e perfis de sistema e o acesso efetivo do ator.
- `transports.py` lista, cria e seleciona requests próprias. A configuração e os planos privados do Adam ficam fora dos snapshots e imports.
- `menu_configuration.py` configura novas pastas, listas manuais, texto opcional e condições de só leitura no âmbito Owner. A alteração é verificada e rejeitada quando exigiria a eliminação de dados ocultos.
- `service.py` gere preparação, confirmação, cancelamento e histórico por ator e entidade. O plano é revalidado antes da escrita. O bloqueio da entidade serializa pedidos Adam e as escritas são realizadas numa transação com verificação.
- `routes/adam.py` é adaptador HTTP integrado com a sessão, middleware CSRF e guarda de suporte da aplicação.
- `routes/mobile_adam.py` serve o app com as mesmas respostas; só muda a autenticação. Ver `docs/specs/adam-app-v1.md`.
- `forms.py` define os campos e as listas de cada pedido e `presentation.py` os rótulos das respostas (`lines`). O site e o app leem os dois do servidor.
- O widget é incluído em `templates/new_user.html`. Recursos visuais, JavaScript e CSS são locais.

O vocabulário de pedidos é limitado ao catálogo. Os textos estáticos da interface integram os recursos de idioma português, inglês, espanhol e francês. Os resultados de diagnóstico e os rótulos funcionais permanecem em português nesta versão. Pedidos ambíguos recebem opções; os desconhecidos recebem sugestões da IA de semelhança ou, sem ela, a lista de ações. O Adam não executa código, SQL arbitrário, chamadas de endpoints livres nem alterações de infraestrutura.

## Ajuda sobre um processo (A3)

"Como faço para lançar um reporte?" responde com o botão, as abas e os campos reais desse processo na entidade ativa: obrigatórios, opcionais, repetidos, automáticos e só de leitura.

- **Só o que a pessoa vê.** A configuração passa pelo mesmo filtro da página (Objeto do perfil, abas ocultas e regras das funções). Um campo ou uma aba fora do alcance não é nomeado, e uma condição com acionador oculto diz apenas "consoante outros dados".
- **Permissões.** Sem Criar, diz que não pode criar e não mostra o formulário. Um menu sem acesso é tratado como um menu que não existe.
- **Nome parecido.** "Reporte" chega para o Reporte Infantil, mas "Reporte Financeiro" não: com uma palavra desconhecida ao lado do nome, o Adam diz que não o encontrou e mostra a opção parecida, sem responder por ela. Vale para menus, pessoas, departamentos, funções e perfis, em todas as consultas. A resposta é igual para um menu sem acesso e para um que não existe.
- **Sem dados.** Nunca lê registos nem valores gravados.
- **Ecrãs próprios** (Home, Administrativo, Empresa, Meus dados, Definições e Suporte): indica só as abas e as ações.
- **Prioridade.** Um pedido concreto ganha à ajuda: "Como faço para criar um departamento?" começa a criação, com confirmação.

Ao retirar um vínculo, o Adam só pergunta o cargo se a pessoa tiver mais do que um nesse departamento. A confirmação mostra sempre o cargo.

## Porque uma pessoa só vê parte dos registos

"Por que a colaboradora 67 só consegue ver os contactos do departamento dela?" (`authorization.scope`) junta a resposta funcional e a técnica, para qualquer pessoa e menu com lista de registos.

- **Administrador.** Recebe o motivo, o caminho e o nome do perfil, o valor da Condição e os passos numerados (`steps`): vínculos, função, perfil, Condição, ações e quantos registos vê. A contagem só aparece se ele próprio vir todos os registos do menu.
- **Líder.** Só sobre pessoas dos departamentos que lidera, e só a parte funcional, sem nomes de departamentos, funções ou perfis.
- **Fonte.** O âmbito vem de `record_scope_for_menu_v1` e a contagem de `visible_entity_records_v1`, o mesmo filtro da página. Os nomes do caminho, do perfil e da Condição são os do ecrã, nunca texto fixo.
- **Contactos.** "Contactos" ou "contatos" é sempre esse menu numa consulta, mesmo que a entidade lhe tenha dado outro nome.

A pergunta pode ser feita de muitas formas: "só vê", "não tem acesso a mais de 23 colaboradores", "não tem acesso a todos os contactos", "quantos colaboradores consegue ver". Nesta consulta, "colaboradores", "pessoas" e "membros" indicam o menu Contactos quando a frase não diz outro menu. "Não tem acesso à Agenda" continua a ser um diagnóstico de acesso ao menu.

## Compreensão da pergunta (A4)

Antes de escolher uma ação, o Adam verifica o que a pessoa está a dizer. Tudo corre no servidor, com regras e a IA de semelhança.

- **Recusas e dúvidas.** "Não quero eliminar o departamento" e "O que acontece se eu o inativar?" nunca preparam uma alteração. "Não quero eliminar, quero inativar" fica com a parte pedida.
- **A meio de um pedido.** "Esquece isso", "não sei" ou "para que serve isso" não passam a ser o valor do campo.
- **Assunto anterior.** "E a Agenda?" repete a última consulta com outro nome, e "Que permissões tem?" usa a pessoa de que se falava. Só em consultas: uma escrita nunca herda nomes. Um nome desconhecido na frase nunca é trocado pelo anterior. O acesso é verificado de novo em cada pergunta. O assunto fica só na memória, por pessoa e entidade, durante dez minutos, e «Nova conversa» apaga-o.
- **Conversa e limites.** Responde a cumprimentos e agradecimentos. Uma saudação antes da pergunta ("Olá Adam, …") é ignorada. Caracteres invisíveis nos nomes gravados (hífen oculto, espaço de largura zero) também. Se a frase se parecer mais com `data/fora.json` do que com uma capacidade, diz "Isso ainda não sei fazer".
- **Erros de escrita num nome.** "Ajenda" mostra a Agenda como opção, sem a assumir. Não se aplica a escritas.

- **Duas perguntas na mesma frase (A5).** "Quem é o líder das Crianças e quantas pessoas tem?" recebe duas respostas, e "Como funciona a Agenda e o Reporte Infantil?" explica os dois. Só quando as duas partes são consultas claras e completas; cada uma passa pelas verificações normais. Uma alteração nunca é metade de uma resposta dupla. A segunda resposta vem em `more`.
- **Erros de escrita na pergunta (A5).** "quem é o lidr" e "como funsiona" são corrigidos com o vocabulário das consultas, e a resposta começa por "Percebi «…»". Só quando a frase, tal como foi escrita, não diz nada às regras. Uma alteração mal escrita nunca é adivinhada.

Limites conhecidos: no máximo duas perguntas por frase; uma palavra errada que também exista ("menos" por "menus") só dá sugestões; alguns assuntos fora do âmbito ainda recebem sugestões em vez de "não sei fazer".

## IA de semelhança (A2)

Quando as regras não entendem uma frase, `similarity.py` compara-a com exemplos de cada capacidade e sugere até três: "Não tenho a certeza. Quis dizer…?". Usa o modelo `multilingual-e5-small` (MIT), incluído na imagem Docker com versão e SHA-256 fixos, e corre no servidor sem acesso à internet.

- **Sugere, e só responde logo a consultas.** Uma consulta é respondida sem perguntar apenas com semelhança de 0,93 ou mais, vantagem de 0,02 sobre a segunda e todos os dados na frase; a resposta começa por "Percebi «…»". Nunca escolhe nem executa uma escrita. Escolher uma sugestão reenvia a frase, para aproveitar os nomes, e uma escrita continua a exigir nome completo e confirmação.
- **Alcance.** Só ordena capacidades permitidas ao utilizador. `names.mask` troca os nomes visíveis para ele pelo tipo ("colaborador", "departamento"); um nome fora do alcance é tratado como um nome que não existe. Os exemplos são iguais para todas as entidades e não têm dados de nenhuma.
- **Privacidade.** A frase não é guardada nem escrita nos registos.
- **Falha.** O modelo carrega em segundo plano no arranque. Enquanto não estiver pronto, ou se falhar, o Adam funciona só com regras.
- **Ligar e desligar.** `ADAM_SIMILARITY_MODEL_DIR` indica a pasta do modelo; vazio desliga. Está ligado só em produção.
- **Medir.** `python scripts/adam/avaliar_sugestoes.py`, com as frases de `tests/adam/data/frases_a2.json`. Não acrescentar essas frases a `exemplos.json`: deixariam de medir.

## Segurança e auditoria

A entidade e o ator vêm da sessão autenticada. O cliente não pode transmitir uma entidade ou identificador global como contexto. Diagnóstico de outros utilizadores exige a administração e escopo de todos os registos, e só considera contas de utilizador da entidade. O acesso a módulos usa o serviço oficial de autorizações.

Planos e histórico são isolados por ator e entidade. Os planos são de utilização única, com prazo e digest do estado. O histórico mantém até cem eventos com data, capacidade, estado e identificador de correlação derivado. Detalhes de ligação e segredos não aparecem no histórico. O modo preventivo utiliza uma janela de 30 minutos por ator e deduplica resultados. Não altera configuração operacional.

## Instalação e testes

Instalar o código e a aplicação conforme o procedimento normal do AppGenesis. O servidor não usa serviços externos; só a voz, quando ativada, pode usar o do browser. A IA de semelhança usa `onnxruntime`, `tokenizers` e `numpy`. Não usar o .env remoto para validação: configurar a base descartável e a chave local. Executar `python -m pytest -q tests/adam tests/test_department_memberships_v1.py`, o comando de CI da aplicação e `node --check static/js/adam/adam.js`. A configuração em staging deve usar contas fictícias e as requests de transporte aplicáveis. Os testes HTTP opcionais em tests/adam/test_live_local.py exigem ADAM_LIVE_URL no host e porta locais indicados; as fixtures adicionais exigem ADAM_LIVE_DOCKER_FIXTURES=1 e o PostgreSQL descartável Adam identificado pelos nomes específicos do teste.

## Extensão

Registar uma capacidade com chave única, entrada explícita, descrição, sinónimos, autorização, implementação e testes. Verificar os mecanismos de leitura, escrita, âmbito de dados, módulos e transportes antes de expor a operação. Atualizar o mapa em `COVERAGE.md` e o conhecimento. A lógica de negócio permanece nos serviços oficiais do AppGenesis.
