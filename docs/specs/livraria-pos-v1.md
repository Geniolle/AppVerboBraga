# Livraria e ponto de venda (v1)

**Estado:** desenho e plano aprovados em 2026-12-27. Etapas 1 (base), 2 (catálogo), 3 (compras e stock), 4 (importação da folha), 5 (ponto de venda e caixa) e 6 (desconto, dois pagamentos, espera, anulação, crédito e comprovativo) implementadas. Falta a prova num ecrã tátil e numa impressora reais. O ponto de venda serve só para testes até a contabilista responder ao ponto 1 da secção 8. Da etapa 7, estão feitas as partes 7A (relatórios e Excel) e 7B (entrega à Tesouraria); falta a 7C (vendas antigas da folha).

Módulo **Livraria**: ponto de venda tátil (POS), catálogo, compras, stock, caixa e relatórios da Verbo Shop. Substitui a folha de cálculo AppVerboShop.

## 1. Ecrãs propostos

Protótipo clicável: `docs/specs/assets/livraria-pos/prototipo.html` (abrir no browser). Os preços, o stock e as vendas são exemplos; as capas são as que já estão no site.

| Ecrã | O que faz |
|---|---|
| ![Venda](assets/livraria-pos/01-venda.png) | **Venda.** A estante da loja: tocar na capa junta o livro à venda, uma só vez. Só "+" e "−" mudam a quantidade; ler outra vez o código do livro também junta mais um. O total está sempre visível em Cobrar. |
| ![Pesquisa](assets/livraria-pos/02-pesquisa.png) | **Pesquisa.** Teclado no ecrã, com resultados a cada letra. Um leitor de código de barras junta o livro diretamente. |
| ![Detalhe](assets/livraria-pos/03-detalhe.png) | **Detalhe.** Manter o dedo na capa mostra preço, stock e outros livros do autor. |
| ![Pagamento](assets/livraria-pos/04-pagar.png) | **Pagamento.** Notas e teclado grandes; o troco calcula-se sozinho. Permite dois pagamentos na mesma venda. |
| ![Conclusão](assets/livraria-pos/05-fim.png) | **Conclusão.** Troco em destaque, comprovativo opcional e nova venda com um toque. |
| ![Caixa](assets/livraria-pos/06-caixa.png) | **Fecho de caixa.** Contagem por nota e moeda, com a diferença entre o contado e o esperado. |
| ![Catálogo](assets/livraria-pos/07-catalogo.png) | **Catálogo no Gênesis.** Lista padrão do sistema, com ativos e inativos. |

Regras do ecrã tátil: alvos com pelo menos 44 px (os principais com 70 px ou mais), nada depende de passar o rato, tudo se faz sem teclado físico. Base desenhada para 1366×768; adapta-se a 1024×768 e 1920×1080.

## 2. Âmbito

**Dentro da v1:** vender, descontar, anular, pôr uma venda em espera, crédito a clientes, catálogo com capas, compras a fornecedores, stock, abrir e fechar caixa, relatórios e importação da folha.

**Fora da v1:** emissão de faturas, ligação automática ao terminal TPA ou ao MB WAY, venda sem internet, loja online e encomendas de clientes.

## 3. Menus e acesso

Secção **Livraria** no menu lateral, com cinco menus:

| Menu | Chave | Abre |
|---|---|---|
| Ponto de venda | `livraria_pos` | `/livraria/pos`, em ecrã inteiro |
| Catálogo | `livraria_catalogo` | livros, autores, editoras, categorias e fornecedores |
| Compras e stock | `livraria_compras` | compras, inventário e movimentos (com perdas e ofertas) |
| Caixa | `livraria_caixa` | histórico de caixas e entregas |
| Relatórios | `livraria_relatorios` | vendas, livros e margem, stock e dívidas, com Excel |

- Módulo pago `livraria` em `app_modules`, ativo por entidade. Todas as rotas usam `require_module("livraria")` e a entidade da sessão.
- O menu e as ações dependem dos perfis de autorização. Nenhum cargo fica escrito no código.
- No POS: **Exibir** abre o ecrã, **Criar** vende, **Editar** dá desconto acima do limite e **Eliminar** anula uma venda. O servidor valida cada ação.

## 4. Modelo de dados

A folha não é copiada: repete o título e o autor em seis separadores e limita cada venda a cinco livros. Todas as tabelas têm `entity_id`. Livros, compras, vendas e caixas têm numeração própria por entidade. Os valores são `Numeric(10,2)` e os custos `Numeric(12,4)`, para a média não perder cêntimos.

| Tabela | Guarda | Substitui |
|---|---|---|
| `bookstore_lists` | categorias, autores, editoras e fornecedores (tipo, nome, ordem, estado; site, só nos fornecedores) | ARTIGO, AUTOR, EDITORA |
| `bookstore_payment_methods` | nome, ordem, se dá troco, se fica a crédito, se entra na gaveta | FORMA PAGAMENTO |
| `bookstore_products` | título, categoria, autor, editora, ISBN, código de barras, preço, capa, stock mínimo, stock atual, custo médio, estado | TITULOS, DB_STOCK |
| `bookstore_purchases` e `bookstore_purchase_lines` | fornecedor, data, fatura e anulação; livro, quantidade, preço de capa, desconto e custo | DB_COMPRAS |
| `bookstore_stock_movements` | cada entrada e saída: compra, compra anulada, venda, venda anulada, acerto, perda, oferta | (não existia) |
| `bookstore_sales` e `bookstore_sale_lines` | cabeçalho da venda; uma linha por livro com título, preço, desconto e custo do momento | DB_VENDAS |
| `bookstore_sale_payments` | um ou mais pagamentos por venda, com entregue e troco | DB_VENDAS |
| `bookstore_cash_sessions` e `bookstore_cash_movements` | abertura, contagem, fecho, diferença; reforços e entregas à Tesouraria, com o valor confirmado por quem recebeu | INTEGRAÇÃO VENDAS |
| `bookstore_settings` | limite de desconto, venda sem stock, textos do comprovativo, regras dos pontos | (não existia) |
| `bookstore_campaigns` | campanhas por entidade: tipo, valor, categoria e dias (`docs/specs/livraria-campanhas-v1.md`) | (não existia) |
| `bookstore_checkins`, `bookstore_points` e `bookstore_vouchers` | check-in por QR, pontos e vouchers: `docs/specs/livraria-pontos-v1.md` | (não existia) |

Ranking Titulos e APP_FIN_* deixam de existir como dados: são consultas.

### Regras

1. **O stock nunca se escreve à mão.** Só muda com um movimento. O valor em `bookstore_products` é atualizado na mesma transação e pode ser recalculado a partir dos movimentos.
2. **A venda é uma só transação:** bloqueia os livros, confirma o stock, o preço e o desconto, grava a venda, os pagamentos e os movimentos. Se algo falhar, nada fica gravado.
3. **Dois toques não fazem duas vendas.** Cada venda leva um identificador único criado no ecrã; repetir o envio devolve a mesma venda.
4. **O servidor calcula os totais.** O ecrã envia livros, quantidades e desconto.
5. **O histórico não muda.** A linha da venda guarda o título, o preço e o custo desse dia.
6. **Uma venda não se apaga, anula-se,** com motivo e autor. O stock regressa. O dinheiro devolvido sai da caixa aberta nesse momento, nunca de uma já fechada.
7. **Lucro = vendas − custo dos livros vendidos.** Os livros na estante são stock, não prejuízo. O custo é a média ponderada das compras.
8. **Só o dinheiro entra na gaveta:** abertura + vendas em dinheiro + dívidas pagas em dinheiro + reforços − devoluções − entregas. O troco nunca conta como receita. Cartão e MB WAY aparecem à parte.
9. **Crédito exige um cliente.** Pagar depois acrescenta um pagamento à venda original. A pessoa vem dos Contactos ou é só um nome e telefone; os dados pessoais não são copiados.
10. **ISBN normalizado para 13 dígitos** e único por entidade. Artigos sem ISBN usam o código de barras.

## 5. Código

- Tabelas em `appgenesis/models/bookstore.py`, casos de uso em `appgenesis/modules/bookstore/` (sem commit, para se poderem juntar numa transação) e rotas em `appgenesis/routes/bookstore/`. O acesso de todos os ecrãs passa por `open_menu` (`access.py`).
- O POS é uma página própria (`templates/modules/bookstore/pos.html`), com CSS e JavaScript próprios, para abrir depressa e não carregar o painel. É a única área com visual próprio.
- **Ecrã inteiro:** as ligações para o ponto de venda (menu lateral e botão «Abrir ponto de venda») abrem-no num iframe por cima da página atual (`pos_open_v1.js`), porque o browser só aceita ecrã inteiro no próprio toque e cancela-o ao mudar de página. «Sair» repõe o ecrã normal e volta à página onde se estava, lida de novo. O cabeçalho tem um botão para entrar e sair do ecrã inteiro (`pos_fullscreen_v1.js`), útil depois de Esc ou quando se abre pelo endereço. Num aparelho sem ecrã inteiro (iPhone), abre como uma página normal.
- Catálogo, compras, caixa e relatórios usam os componentes de lista existentes, incluindo o rodapé Mais / Menos, dentro de `templates/modules/module_shell.html`: a barra lateral do Gênesis sem carregar o painel.
- Capas num volume novo (`app_bookstore_prod`), que entra no backup. Ao carregar, a imagem é endireitada, reduzida para caber em 600×900 e gravada em WEBP, sem os dados da fotografia. O corte para o formato de capa é só no ecrã, para não perder parte de um artigo quadrado. Sem capa, aparece a inicial do título sobre um fundo de cor.
- **Nome da categoria:** só a primeira letra fica maiúscula («BÍBLIA» passa a «Bíblia»), ao criar, editar ou importar. Nos autores e nas editoras, cada nome começa por maiúscula, menos «de», «da», «do», «das», «dos» e «e» no meio («KENNETH E. HAGIN» passa a «Kenneth E. Hagin»); uma sigla também muda («JCWE» passa a «Jcwe»). Os fornecedores ficam como se escrevem.
- No Catálogo, **Exibir** vê, **Criar**, **Editar** e **Eliminar** abrem cada operação, e o servidor valida-as. Só se elimina um registo inativo e sem histórico.
- **Códigos bloqueados:** depois da primeira compra, venda, oferta ou contagem, o ISBN e o código de barras já não mudam nem se apagam, para o stock se poder conciliar. Anular não desbloqueia. Um dos dois que esteja vazio ainda se pode preencher uma vez. Vale no ecrã e no servidor.
- Um código (ISBN ou código de barras) aponta para um só livro da entidade, porque o leitor não distingue um do outro. O stock e o custo médio só se leem no Catálogo.
- **Procurar o ISBN e a capa:** o separador Fornecedores guarda o site de cada um. No livro, **Procurar no site** usa o título e mostra até cinco livros com capa e ISBN. «Usar» só preenche campos vazios e nada fica gravado antes de Guardar; escolher outro resultado troca só o que a pesquisa tinha preenchido. Se o site indicar mais do que um ISBN, o campo fica vazio e a pessoa confirma na contracapa. As compras continuam a guardar o nome do fornecedor em texto; os da lista aparecem como sugestão.
- **O que se lê do site** (`store_search.py`): a lista de produtos que a loja publica (sitemap, guardada uma hora em memória) e as páginas escolhidas, só as que o `robots.txt` permite (regras por início do endereço; as que usam `*` a meio não são interpretadas). O ISBN tem de ser do próprio livro: as lojas juntam na mesma página os livros relacionados. Um site sem essa lista não se pesquisa, e o ecrã diz isso.
- **Rede interna protegida** (`web_fetch.py`): o endereço vem de uma pessoa, por isso o servidor só abre `https` em endereços públicos, liga ao IP que verificou, volta a verificar cada redirecionamento e tem limites de tempo e tamanho. A imagem passa pelo servidor com um endereço assinado, válido 30 minutos e só para a entidade. A ligação à base de dados fecha antes de ir ao site.
- **Scanner** (`book_scan.py`, `book_scan_v1.js`): no telemóvel, **Scanner** fotografa a capa e, se a pessoa quiser, a contracapa. O serviço da Anthropic (Claude Haiku 5.5) lê título, autor, editora, ISBN e código de barras. Os valores entram só em campos vazios, ficam assinalados e nada fica gravado antes de Guardar. O preço e a categoria são sempre da pessoa.
  - **Os números não se adivinham:** o servidor confere o dígito de controlo. Um número errado não entra e o ecrã pede para confirmar. Com mais do que um ISBN, o campo fica vazio.
  - **Livro que já existe:** com o mesmo ISBN ou código de barras (ativo ou inativo), abre esse livro. Só com o mesmo título, avisa e dá a ligação, porque pode ser outra edição.
  - **Autor ou editora novos:** aparecem na lista com «(novo)» e são criados ao Guardar, na mesma transação do livro. Um nome parecido aparece como sugestão. Precisa de Criar.
  - **Capa:** fica logo a fotografia, recortada pela capa. Se um fornecedor tiver o livro com o mesmo ISBN, a capa dele substitui-a. Uma capa escolhida pela pessoa nunca muda.
  - **Vários seguidos:** depois de Guardar um livro lido, o Scanner volta aberto.
  - **Acesso e chave:** precisa de Criar no Catálogo. Sem `ANTHROPIC_API_KEY` no `.env` do servidor, o botão não aparece. As fotografias são reduzidas no telemóvel e não ficam guardadas no Genesis; o serviço pode retê-las até 30 dias. Se o modelo recusar uma capa, aparece «Não consegui ler» e o livro preenche-se à mão.
  - **Custo:** medido em 2027-01-02, cerca de 0,0006 dólares por livro com capa e contracapa (com o Opus 5.6 eram 0,018). Nos 12 livros da comparação, o título, o autor e o ISBN lidos foram iguais nos dois modelos.
- **Compras:** Criar regista, Editar muda fornecedor, data, fatura e notas, e Eliminar anula, com motivo. As linhas não mudam depois de gravadas: uma compra errada anula-se e regista-se de novo a partir dos mesmos dados. Se já saíram livros, o stock fica negativo até entrar a compra certa. A mesma fatura do mesmo fornecedor só pode estar numa compra ativa.
- **Custo:** preço de capa menos o desconto, por exemplar, calculado no servidor com quatro casas. O preço de venda do Catálogo não muda.
- **Custo médio:** só as compras o mudam. É refeito a partir dos movimentos, pela ordem em que foram registados (não pela data da compra), sem as compras anuladas. Sem stock, ou sem custo conhecido, vale o custo da nova compra.
- **Inventário:** Editar escreve a quantidade contada e o servidor regista a diferença como acerto. Recusa a contagem se o stock mudou desde que o ecrã abriu. Um livro sem custo conhecido pede o custo, para a margem não sair errada.
- **Perdas e ofertas:** Criar regista-as em Movimentos, com motivo e nunca acima do stock. Os movimentos não se alteram nem se apagam. O ecrã mostra os últimos 500; os mais antigos veem-se por livro.
- Só `appgenesis/modules/bookstore/stock.py` escreve o stock e o custo médio. Bloqueia sempre a entidade e depois os livros, por ordem de id. O ecrã avisa se o stock de um livro não for a soma dos seus movimentos.
- **Ponto de venda:** as regras estão em `sales.py` (vender), `cash.py` (caixa) e `payment_methods.py`. O ecrã troca JSON com `routes/bookstore/pos.py`, com o dinheiro em cêntimos inteiros, e cada resposta traz os livros e a caixa atuais. As contas do ecrã estão em `pos_rules_v1.js`, testadas em Node; `pos_v1.js` só desenha e envia.
- **Resposta perdida:** a venda enviada fica guardada no equipamento até haver resposta. Enquanto não houver, o ecrã só deixa repetir o mesmo pedido, mesmo depois de recarregar. O mesmo identificador com outros livros, outro valor ou outra forma de pagamento é recusado. Abrir, movimentar e fechar nunca se repetem sozinhos: o ecrã relê primeiro o que ficou gravado.
- **Caixa:** uma aberta por entidade, partilhada por todos os equipamentos. Quem tem Criar no Ponto de venda também abre, reforça, retira para a Tesouraria e fecha, mesmo sem o menu Caixa; o nome e a hora ficam gravados. Um reforço ou uma retirada levam sempre motivo.
- **Fecho:** contagem de 200 € a 1 cêntimo, com o valor esperado à vista. Com diferença, só fecha com uma nota. Se entrar uma venda enquanto se conta, o fecho é recusado e o valor esperado atualiza-se. O que fica na gaveta, já sem a entrega, é a sugestão para a abertura seguinte.
- **Entrega à Tesouraria:** depois de contar, o ecrã pergunta quanto se entrega, de zero até tudo o que se contou. A entrega (`closing_handover`) sai depois da contagem: não muda o valor esperado nem a diferença. Só se entrega dinheiro; o cartão e o MB WAY aparecem para informação. As retiradas a meio da caixa (`handover`) seguem a mesma confirmação.
- **Confirmar uma entrega** (`handovers.py`): cada entrega fica **Por confirmar** no menu Caixa, em **Entregas**, até alguém com Editar escrever o valor que recebeu. Um valor diferente obriga a uma nota. Quem entregou nunca confirma, regra que a base de dados também impõe. Uma confirmação não se desfaz e não altera a caixa.
- **Número de documento da venda:** `VS` (Verbo Shop) e oito algarismos, 10 caracteres no total: `VS00000001`. É o número da venda, seguido e sem falhas em cada entidade, escrito por `sale_document`. Aparece no ponto de venda, no comprovativo, na Caixa, nos movimentos do stock, nas mensagens e nos relatórios. O prefixo diz a origem do documento numa auditoria: não se muda nem se usa noutro tipo de documento. Procurar aceita o número inteiro ou só os algarismos.
- **Dia da caixa:** muda às 05:00 de Lisboa, para uma vigília não cortar a caixa a meio. Uma caixa de outro dia tem de se fechar antes de vender.
- **Formas de pagamento:** Dinheiro, Cartão e MB WAY criam-se na primeira abertura do ponto de venda ou da Caixa e mudam-se no menu Caixa. Só a que «entra na gaveta e dá troco» conta para o fecho. Cada venda guarda o nome da forma de pagamento desse dia.
- **Livros** mostra todos os livros ativos. Um livro esgotado ou sem preço vê-se com a etiqueta **Esgotado** ou **Sem preço**, depois dos disponíveis, e não se junta à venda. Sem preço, o valor não aparece e o servidor recusa a venda, mesmo com a venda sem stock ligada. «Mais vendidos» conta os últimos 180 dias.
- **Leitor:** uma sequência rápida de teclas com Enter é uma leitura. Junta o livro com o cursor em qualquer sítio e nunca escreve no valor recebido nem na contagem. O ISBN de 10 algarismos também é aceite.
- **Teclado no ecrã** próprio: com um leitor USB ligado, o Windows pensa que há teclado e não mostra o dele.
- O menu **Caixa** mostra cada caixa com as contas, a contagem, os movimentos e as vendas.
- **Desconto:** em percentagem, por livro ou em toda a venda, com 5 %, 10 % ou outro valor. Cada livro tem uma só percentagem: a dele, se existir, ou a da venda. Num livro em campanha vale o desconto maior. Nunca se somam, para 10 % mais 10 % não passarem do limite. O arredondamento é por linha, com meio cêntimo para cima, e a mesma conta corre no ecrã e no servidor. O limite aplica-se à percentagem, não ao valor arredondado, e muda-se no menu Caixa, em **Definições** (Editar). Um total de zero é recusado: um livro oferecido regista-se como oferta.
- **Dois pagamentos:** até duas formas diferentes por venda. O primeiro é o valor certo; só o último, se for em dinheiro, dá troco. A soma tem de ser igual ao total calculado no servidor.
- **Espera:** a venda fica só nesse equipamento, com um nome opcional, e não reserva os livros. É do equipamento e não da pessoa: quem fecha a caixa vê o aviso das vendas em espera de todos. Retomar uma com outra venda no ecrã troca as duas.
- **Anulação:** Eliminar no Ponto de venda, com motivo, a venda inteira, de qualquer dia e com a caixa aberta. Os livros voltam ao stock ao custo da venda. O dinheiro sai da caixa aberta e é recusado se não houver que chegue. O que foi pago por cartão ou MB WAY devolve-se primeiro no terminal ou na aplicação, e a pessoa confirma que o fez.
- **Contas depois de anular:** `bookstore_sales.voided_cash_session_id` guarda a caixa onde se anulou. A caixa da venda, já fechada, não muda; a anulação conta na caixa onde foi feita, que pode ficar com o total vendido negativo.
- **Crédito:** cada entidade tem uma forma de pagamento a crédito, criada pelo sistema. No menu Caixa muda-se o nome e a ordem; inativa, já não se vende a crédito, mas as dívidas continuam a receber-se. Não se elimina nem entra na gaveta. Pagar logo uma parte é dividir a venda em dois pagamentos. O que falta fica numa linha de pagamento a crédito, sempre a última da venda: as linhas seguintes são dívidas recebidas.
- **Cliente:** procura-se por nome ou telefone, a partir de duas letras. O servidor devolve até dez nomes e o que cada um já deve. Das pessoas dos Contactos só vem o fim do telefone; de quem já comprou a crédito com nome e telefone vem o número inteiro. O equipamento nunca recebe a lista de pessoas, e os nomes não ficam nos registos do servidor. Quem não está nos Contactos fica com nome e telefone na venda, e entre essas vendas o mesmo telefone conta como a mesma pessoa. Se o telefone for de alguém dos Contactos, o ecrã avisa e mostra o que essa pessoa deve, mas não junta as duas. Quem sai dos Contactos continua a dever.
- **Dívidas:** quem tem Criar recebe-as no ponto de venda, com a caixa aberta, uma venda de cada vez, no todo ou em parte. O pedido leva a dívida que se via no ecrã: repetir é recusado, porque a dívida já desceu. Uma dívida não se paga a crédito.
- **Crédito nas contas da caixa:** a venda conta no total do dia em que se fez; o dinheiro da dívida conta na caixa onde se recebeu e aparece à parte das vendas em dinheiro. Recebido − devolvido = total vendido − crédito líquido + dívidas recebidas. Anular uma venda a crédito devolve só o que foi pago e acaba com a dívida.
- **Comprovativo:** vai por email (`receipts.py`). Com uma pessoa na venda (check-in ou cliente dos Contactos) segue sozinho quando o pagamento, ou a dívida, fica registado: para o email dos dados dela ou, sem ele, o da conta. Sem pessoa, o fim da venda tem um campo de email opcional. Na lista de vendas volta a enviar-se, também para outro endereço. Traz sempre «Documento interno. Não serve de fatura.» e, quando é o caso, as dívidas recebidas, o que falta pagar e se a venda foi anulada. O cabeçalho e o rodapé mudam-se no menu Caixa, em **Definições**.
- **Email e privacidade:** o ecrã só recebe o endereço escondido (`a•••@dominio`). Um endereço escrito à mão serve para um envio: não se guarda, e os registos do servidor só levam o tipo do erro. O envio é um pedido à parte, depois de a venda estar gravada e com a ligação à base de dados já livre: se falhar, a venda não muda e o ecrã deixa repetir. Só quem tem Criar no Ponto de venda envia, e só vendas da própria loja.
- **Impressora:** opção em **Definições**, desligada (`bookstore_settings.receipt_printing`). Ligada, o ponto de venda mostra também **Imprimir**, pelo browser, em papel de 80 mm; a largura e o corte definem-se no controlador da impressora.
- **Fim da venda:** mostra a forma de pagamento, o valor e «Comprovativo de venda n.º». O total só se repete quando o número grande é o troco ou a dívida.
- **WhatsApp:** fica para quando o envio estiver pronto; precisa de um modelo de mensagem aprovado pela Meta.
- **Relatórios:** só leitura (`reports.py`). Quem tem Exibir no menu Relatórios vê tudo, com custos, margem e nomes de quem deve; o acesso muda-se nos perfis de autorização. Vendas e Livros pedem um período, que começa no mês atual; Stock e Dívidas são os de agora.
- **Contas dos relatórios:** o dia é o da caixa, que acaba às 05:00 de Lisboa. Uma anulação desconta no dia em que se anulou, por isso um mês já entregue não muda. Recebido, já sem as devoluções = total vendido − vendido a crédito + dívidas recebidas.
- **Margem:** vendas menos o custo gravado em cada linha da venda, arredondado por linha, para dar a mesma soma por livro, autor, editora ou categoria. O IVA não se separa, porque o sistema não o guarda, e as perdas e ofertas não entram. O ecrã avisa se se vendeu algum livro sem custo conhecido.
- **Stock parado:** com exemplares e sem venda nem compra há 90, 180 ou 365 dias. «Esgotados ou no mínimo» usa a regra do Catálogo e só conta livros ativos.
- **Excel:** cada relatório transfere-se em `.xlsx`, com a tabela numa folha e o resumo noutra. As Dívidas levam nomes, mas nunca telefones. Um título ou nome começado por «=» fica como texto.
- **Check-in, pontos e vouchers:** `docs/specs/livraria-pontos-v1.md`. No cabeçalho, quem vende aparece só com o logotipo da loja, antes de «Sair»; o nome fica no título.
- **Uma loja para várias entidades, nome e logótipo da loja:** `docs/specs/livraria-entidades-v1.md`.
- Um menu pode abrir a rota de um módulo: a ligação entre menu, módulo e rota está em `appgenesis/modules/menus.py`. O nome, o ícone, a ordem e a secção continuam em Definições > Menu.
- O menu lateral e a rota usam a mesma regra (`resolve_visible_menu_keys_v1`): o que não aparece no menu responde 403. Vale também para quem tem a função com todos os menus, se a entidade não tiver o módulo.
- `scripts/modules/setup_bookstore.py` cria o módulo, a secção e os menus; com `--activate <Nº>` ativa-o numa entidade. O acesso das pessoas dá-se nos perfis de autorização.
- Cada ligação entre tabelas leva o `entity_id`: a base de dados recusa juntar dados de entidades diferentes. Também recusa duas caixas abertas, uma venda repetida, um total errado e uma anulação sem motivo.
- Uma venda por terminar fica guardada no equipamento, para não se perder se a página recarregar.

## 6. Etapas

Cada etapa é um PR: testes, CI, merge, backup, produção e validação na entidade 1001. O módulo só fica visível em produção para a entidade que o tiver ativo.

| # | Etapa | Fica pronto quando |
|---|---|---|
| 1 | **Base:** módulo, menus, permissões, tabelas e migration | O menu aparece a quem tem acesso; os outros recebem 403 |
| 2 | **Catálogo:** livros, listas e capas | Um livro com capa é criado, editado e inativado |
| 3 | **Compras e stock:** compras, custo médio e acertos | O stock é igual à soma dos movimentos |
| 4 | **Importação** da folha, com simulação antes de gravar | O relatório lista o que entra e o que precisa de correção |
| 5 | **POS e caixa:** abrir caixa, vender em dinheiro, cartão e MB WAY, fechar | Um culto simulado na entidade 1001 fecha com diferença zero |
| 6 | **POS completo,** em duas partes: 6A, desconto, dois pagamentos, espera e anulação; 6B, crédito e comprovativo | Cada caso passa no ecrã tátil real |
| 7 | **Relatórios e entrega à Tesouraria,** em duas partes: 7A, relatórios e Excel; 7B, entrega confirmada por outra pessoa | Vendas, margem e stock batem com os movimentos |
| 8 | **Arranque:** um domingo em paralelo com a folha, depois só o Gênesis | Os dois totais são iguais; a folha passa a só leitura |

Testes obrigatórios: dois POS a vender o último livro ao mesmo tempo, envio repetido, arredondamento de descontos, anulação depois do fecho, isolamento entre entidades e acesso sem permissão. O Adam é avaliado em cada etapa (secção 19 do `AGENTS.md`).

## 6.1 App (etapa 1: API)

O app usa o mesmo serviço do site, em `/api/mobile/v1/bookstore/pos/` (`appgenesis/routes/mobile_bookstore_pos.py`):

| Pedido | Faz |
|---|---|
| `GET /estado` | O estado do ecrã, como o site |
| `POST /venda` | Registar venda (idempotente pelo `request_id`) |
| `POST /abrir`, `/movimento`, `/fechar` | Caixa, com as regras do site |

Acesso: o mesmo do site (módulo ativo na entidade, função com o menu, ações). Sem token: 401. Sem acesso: 403 `PEDIDO_RECUSADO`. Erro de negócio: 409 `POS_RECUSADO`, com o estado atual.

Os ecrãs do app vêm na etapa 2. Sem internet não se vende.

### 6.2 App (etapa 2: ecrã do ponto de venda)

- Menu `livraria_pos` abre `/pos` no app (`OWN_SCREENS` em `menu.tsx`); os outros menus da Livraria continuam desativados no app.
- Pesquisa por título, autor, editora ou código; leitura do código de barras/ISBN pela câmara (`pos.tsx`).
- Carrinho e total em centimos (`src/pos.ts`, mesmo arredondamento do servidor). Quantidade limitada ao stock, salvo venda sem stock.
- Pagamento com as formas do site; em dinheiro, troco só com valor entregue igual ou acima do total.
- Sem ligação, a venda não avança; uma nova tentativa reutiliza o `request_id`, por isso não duplica a venda.
- Recusa de negócio (409 `POS_RECUSADO`) mostra a mensagem e recarrega o estado.

### 6.3 App (etapa 4: consulta do catálogo)

- Menu `livraria_catalogo` abre `/catalogo` no app (`OWN_SCREENS` em `menu.tsx`). Só com a ação Exibir do menu no site.
- API `GET /api/mobile/v1/bookstore/catalogo` (`appgenesis/routes/mobile_bookstore_catalog.py`): livros ativos, com autor, editora, categoria, preço, stock, disponibilidade e códigos. Sem token responde 401.
- Pesquisa por título, autor, editora ou código, e leitura de código de barras/ISBN pela câmara: mostra a ficha do livro. Não vende nem altera stock.
- Sem ligação, não há pesquisa.
- Caixa e Compras e stock continuam só no site.

### 6.4 App (etapa 3: caixa)

- Menu `livraria_caixa` abre `/caixa` no app (`OWN_SCREENS` em `menu.tsx`). Ver a caixa pede só o menu; abrir, movimentar e fechar pedem a ação Criar, como no POS.
- API `/api/mobile/v1/bookstore/caixa` (`appgenesis/routes/mobile_bookstore_caixa.py`): estado, `abrir`, `movimento` (reforço ou retirada, com motivo) e `fechar` (contagem por nota e moeda, entrega à Tesouraria, nota obrigatória com diferença). Mesmas contas do servidor (`cash_service`).
- Sem ligação, não se mexe na caixa. Caixa de outro dia: fecha-se antes de vender.

### 6.5 App (Scanner de livros)

Busca no site do fornecedor (app): depois da leitura, o ecrã tem o campo **Fornecedor** (primeiro fornecedor ativo com site) e **Procurar no site**. A pesquisa usa o título, porque o site só aceita título; o ISBN igual sobe ao topo da lista. Cada resultado é escolhido pela pessoa. Se tiver capa no site, essa capa substitui a foto; a foto fica só sem capa no site. Endpoints: `POST /api/mobile/v1/bookstore/catalogo/procurar` e `POST /api/mobile/v1/bookstore/catalogo/capa-encontrada`. Sem Criar, nada disto responde.

Código lido no Catálogo que não está no catálogo: abre o formulário do Scanner com o código (ISBN-13 978/979 vai para o ISBN, o resto para o código de barras), sem fotografias. A pessoa escreve o título e procura no site do fornecedor; sem resultado, guarda à mão. A câmara só conta a primeira leitura.

Busca automática: ao escrever o título (três letras ou mais), o app procura no site do fornecedor sozinho, depois de 0,8 segundos. Não procura de novo o título que acabou de ser escolhido. Sem título, o ISBN sozinho não pesquisa, porque o site só pesquisa por título. O botão Procurar no site continua para repetir a busca.

- No Catálogo do app, **Scanner de livros** abre `/scanner`. Só aparece a quem tem Criar no menu e com `ANTHROPIC_API_KEY` no servidor: `GET /bookstore/catalogo` devolve `scanner` com as categorias ativas, ou `null`.
- A câmara abre no próprio app: fotografia da capa e depois da contracapa (ou **Ler só com a capa**). A leitura é a mesma do site.
- `POST /bookstore/catalogo/scanner` (`capa`, `contracapa`) devolve os valores lidos, as notas e a capa recortada, e não grava. Livro com o mesmo código: diz qual é e volta à câmara. Falha: 422 `LEITURA_RECUSADA`.
- A pessoa confirma e escreve o preço. `POST /bookstore/catalogo/livros` grava pelo mesmo caminho do formulário do site. Recusa: 409 `LIVRO_RECUSADO` e o que foi escrito fica no ecrã.
- Autor e editora vão pelo nome: um nome que já existe usa esse registo; outro é criado com o livro. Com um nome parecido, o app oferece o que já existe.
- O stock mínimo fica a zero. Altera-se no site, tal como qualquer livro já guardado.
- O Check-in lê só o QR do ponto de venda: não lê livros.

## 7. Importação da folha

Separador **Importar** do Catálogo, para quem tem Criar no Catálogo e em Compras e stock. A pessoa transfere a folha em `.xlsx`, simula, lê o relatório e só depois importa. O ficheiro não fica no servidor nem entra no Git, porque tem contactos de pessoas.

**Simular é importar e desfazer no fim.** O relatório não pode prometer o que a gravação recusa. Ao importar, o servidor refaz a conta: se a folha ou o Catálogo mudaram desde a simulação, não grava e mostra o novo relatório.

| Assunto | Regra |
|---|---|
| O que se lê | `TITULOS`, `DB_COMPRAS` e `DB_VENDAS`. Os separadores de contactos (`EmailLideres`, `SendEmail`) nunca se leem |
| Livro que já existe | Nunca muda. Reconhece-se pelo ISBN ou código de barras e, sem ISBN, pelo título |
| Coluna ISBN com outro código de barras | As Bíblias brasileiras trazem um código começado por 789. Com 13 dígitos e dígito de controlo certo, vai para o Código de barras do livro e vale como o ISBN |
| ISBN inválido | O livro entra sem ISBN e fica no relatório |
| Dois títulos com o mesmo código | Nenhum entra, nem as compras deles, até corrigir |
| Preço de venda | Valor de capa da compra mais recente; sem compra, o da última venda; sem nenhum, o livro entra inativo. Uma compra com data ou estado por corrigir só dá o preço em último caso |
| Compras | Uma por data e editora, que fica como fornecedor. Só linhas com `STATUS` concluído. Entram com a data original e somam ao stock |
| Repetir | A linha da folha (`ID_TABLE`) fica em `bookstore_purchase_lines.import_key`: importar outra vez só traz o que falta. Se uma linha já importada mudar de livro ou de quantidade na folha, o relatório avisa e nada muda. Uma compra importada e depois anulada não volta a entrar; regista-se de novo no Gênesis |
| Vendas antigas | Não entram: a Livraria começa o histórico de vendas no Gênesis (decisão de 2026-12-28). O stock que veio das compras não desconta essas vendas; a contagem física do arranque acerta-o. O relatório mostra as vendas a crédito, sem nomes, para não se perder nenhuma dívida |
| Capas | Escolhem-se as imagens da pasta `TITULOS_Images`; cada uma vai para o livro com esse nome de ficheiro. Nunca substitui uma capa. Pode fazer-se mais tarde, simulando a folha outra vez |

Limites: 5 MB por folha e 5000 linhas por separador.

Depois de importar, o stock mostra tudo o que foi comprado. A **contagem física** da estante, no dia do arranque, define o stock real (Compras e stock, Inventário).

## 8. Decisões

Os pontos 4, 5 e 6 foram decididos pelo dono do projeto em 2026-12-28, como na proposta. O ponto 1 continua em aberto e impede as vendas reais.

| # | Pergunta | Proposta, se não houver outra indicação |
|---|---|---|
| 1 | **Fiscal:** como é hoje emitida a fatura das vendas? | O Gênesis entrega só um comprovativo interno, sem valor de fatura, e guarda o número do documento emitido no programa atual. **A contabilista tem de confirmar antes da primeira venda real.** |
| 2 | **Equipamento:** marca, sistema, resolução, impressora, gaveta e leitor? | Página web em Chrome ou Edge, 1366×768, leitor USB em modo teclado. Sem impressora: o comprovativo vai por email |
| 3 | O terminal de cartão é separado do ecrã? | Sim: cobra-se no terminal e confirma-se no POS |
| 4 | Quanto desconto pode dar quem vende? | Até 10%; acima disso, só quem tem a ação Editar |
| 5 | Pode vender-se um livro com stock a zero? | Não |
| 6 | "Crédito" quer dizer pagar depois? | Sim, com cliente obrigatório: uma pessoa dos Contactos, ou nome e telefone. Pode pagar uma parte logo; não há limite, e o ecrã mostra quanto a pessoa já deve |
| 7 | A internet da igreja é estável? | Sim. Se não for, a venda sem internet passa a ser uma etapa própria |
| 8 | Quem recebe o fecho na Tesouraria? | O fecho fica à espera de confirmação de quem tiver acesso ao menu Caixa |

Sobre o ponto 1: o art. 4.º do Decreto-Lei 28/2019 obriga a programa certificado em certas condições, entre elas o volume de negócios. Há dispensas para algumas entidades sem fins lucrativos, mas não encontrei orientação para este caso. Fontes: [FAQ da AT](https://info.portaldasfinancas.gov.pt/pt/apoio_contribuinte/Novas_regras_faturacao/Documents/FAQ_DL28_2019_2019_10_01.pdf), [regras de faturação da AT](https://info.portaldasfinancas.gov.pt/pt/apoio_ao_contribuinte/Negocios/Faturacao/Regras_de_faturacao/Paginas/default.aspx), [OCC, faturação de entidades sem fins lucrativos](https://www.occ.pt/index.php/pt-pt/noticias/faturacao-esnl).
