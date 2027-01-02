# Cantina e ponto de venda (v1)

**Estado:** implementado em 2027-01-01, a pedido do dono do projeto, com as premissas da Livraria (`livraria-pos-v1.md`). As decisões marcadas "por confirmar" foram tomadas na implementação.

Módulo pago **Cantina**: ponto de venda tátil, catálogo com combos, compras, stock, caixa e relatórios do Verbo Café. Substitui a folha de cálculo AppVerboCafé.

## 1. Menus e acesso

| Menu | Chave | Abre |
|---|---|---|
| Ponto de venda | `cantina_pos` | `/cantina/pos`, em ecrã inteiro |
| Catálogo | `cantina_catalogo` | artigos, combos, categorias, marcas, grupos, fornecedores, motivos de oferta e importação |
| Compras e stock | `cantina_compras` | compras e doações, faturas enviadas, inventário e movimentos |
| Caixa | `cantina_caixa` | caixas, entregas, formas de pagamento e definições |
| Relatórios | `cantina_relatorios` | vendas, artigos, ofertas, clientes, stock e dívidas, com Excel |

- Módulo `cantina` em `app_modules`, ativo por entidade. Sem módulo ou sem o menu, a rota responde 403.
- No ponto de venda: **Criar** vende, **Editar** passa o limite de desconto e **Eliminar** anula. O acesso vem das funções e perfis de autorização.
- Ligar e desligar faz-se em Administrativo → Entidade → Processos adicionais. Com a caixa aberta, não se desliga.
- Cada entidade tem a sua cantina: nada se mistura entre entidades nem com a Livraria.

## 2. O que é diferente da Livraria

| Assunto | Regra |
|---|---|
| Artigo | Nome, categoria, marca, peso ou volume, código de barras, preço, imagem e stock mínimo. Não há autor, editora nem ISBN. |
| Nomes | O artigo, o combo, o peso e a categoria ficam só com a primeira letra maiúscula («PÃO DE QUEIJO» passa a «Pão de queijo»). Na marca, cada nome começa por maiúscula («Pingo Doce»). Vale ao criar, editar e importar. |
| Código de barras | Obrigatório em todos os artigos, no ecrã, na importação e na base de dados (`cantina02`). Num combo é opcional, porque não tem stock. Depois da primeira compra, venda, perda, oferta ou contagem já não muda nem se apaga, para o stock se poder conciliar. Anular não desbloqueia. Num combo, conta a venda, e um combo sem código ainda o pode receber uma vez. Vale no ecrã e no servidor. |
| Grupo | Lista do Catálogo (separador **Grupos**), escolhida em cada artigo. No ponto de venda, os artigos do mesmo grupo ficam num só cartão, com «N tipos» e o preço mais baixo; tocar abre os tipos e tocar num junta-o à venda. Tocar outra vez num artigo que já está na venda não muda a quantidade: muda-se só em "+" e "−". A pesquisa e o leitor de código vão direitos ao artigo. Um grupo inativo, ou só com um artigo à vista, não junta nada. |
| Produto final | Cada artigo diz se é produto final (Sim, por defeito) ou matéria-prima (Não: salsicha, pão de cachorro). A matéria-prima compra-se, conta-se e pode entrar num combo, mas não aparece no ponto de venda, o servidor recusa vendê-la e pode não ter preço. |
| Combo | Artigo composto por outros, com quantidades e preço próprio. Não tem stock: vendê-lo tira do stock o que leva. Um combo não leva outro combo e não se compra nem se conta. No ponto de venda tem botão próprio (**Combos**), etiqueta «Combo» e uma só cor; as categorias mostram só artigos e «Mais vendidos» mostra tudo. Na base de dados e nos endereços continua `menus`/`is_pack`. |
| Stock | O avulso e os combos da mesma venda partilham o stock de cada artigo. O servidor volta a validar. |
| Vender sem stock | Ligado de início, porque a folha trabalha assim (20 artigos negativos). Muda-se nas Definições. |
| Compra | Embalagens × unidades por embalagem, e o total pago da linha. O custo por unidade calcula-se. |
| Doação | Compra sem valor: entra no stock a custo zero. |
| Custo | Vazio é desconhecido; zero é doado. Nos relatórios, a margem só conta o que tem custo conhecido. |
| Oferta | Registada no ponto de venda, com motivo. Sai do stock e não conta como venda nem entra na caixa. |
| Compra paga da gaveta | Movimento da caixa. Baixa o dinheiro esperado. Os artigos registam-se à parte em Compras: as duas coisas não se ligam sozinhas. |
| Preço sugerido | Com uma margem nas Definições, o Catálogo sugere um preço. Nunca muda o preço sozinho. |
| Anular | Repõe o que saiu na venda, mesmo que o combo tenha mudado depois. |

O resto segue a Livraria: uma venda é uma transação, o mesmo pedido não vende duas vezes, os totais são do servidor, nada se apaga, há uma caixa aberta por entidade e o dia da caixa muda às 05:00 de Lisboa.

**Vender a crédito:** quem fica a dever procura-se como na Livraria, entre as pessoas da entidade e as de **Entidades que compram aqui**.

### Check-in

Quem vende toca em **Check-in** e a pessoa lê o QR com a app Gênesis ou com a câmara. O ponto de venda mostra o nome dela e o que já deve.

- Só identifica quem compra: não há pontos nem vouchers. É sempre opcional.
- Vale 12 horas e uma só venda. Um check-in da Cantina não serve na Livraria, nem o contrário.
- A crédito, quem deve é a pessoa do check-in. Uma oferta não leva check-in: ele sai com a oferta e a venda seguinte pede outro.
- Não depende da Livraria. Desliga-se nas Definições.
- O QR abre `/livraria/checkin/<código>`, o mesmo endereço da Livraria, porque a app instalada só conhece esse.

### Faturas enviadas

Em **Compras e stock → Faturas**, quem tem Criar envia até 5 fotografias da mesma fatura, ou um PDF até 5 MB. O serviço Claude (Anthropic), com a chave `ANTHROPIC_API_KEY` do Scanner da Livraria, lê o fornecedor, a data, o número, o total e as linhas.

- **A leitura só preenche.** Nada entra no stock antes de alguém rever e guardar. A fatura pode ficar por rever: fotografa-se na loja e acaba-se no computador.
- O ficheiro grava-se antes de se ler. A leitura corre em segundo plano, por causa dos 60 segundos do Nginx. Se falhar ou parar mais de 6 minutos, a fatura continua lá: **Ler outra vez** ou preencher à mão.
- O serviço copia o que está impresso e o servidor faz as contas: junta o IVA quando as linhas não o têm, tira os descontos e reparte o desconto da fatura por todas as linhas. O custo é o que se pagou. Os cêntimos do arredondamento ficam na linha mais cara. Uma diferença maior aparece no ecrã, com aviso, e não impede guardar.
- Cada linha tem de ter destino: um artigo do catálogo, **Artigo novo** (código de barras obrigatório; precisa de Criar no Catálogo) ou **Ignorar**. Uma linha sem destino impede guardar.
- O artigo escolhe-se por esta ordem: código de barras impresso, o que se confirmou da última vez para a mesma linha do mesmo fornecedor, sugestão do serviço (marcada «Sugestão: confirme o artigo»). O fornecedor reconhece-se pelo NIF ou, sem ele, pelo nome.
- O que se vende a peso entra como uma unidade, com aviso: a pessoa acerta as unidades.
- Uma linha com valor zero (leve 3, pague 2) entra no stock a custo zero. Sem valor, é recusada.
- Registar cria os artigos novos, a compra e a memória numa só transação. Dois separadores abertos não registam a fatura duas vezes.
- Anular a compra devolve a fatura a «por rever», com o que se tinha confirmado.
- **Descartar** apaga os ficheiros. Só antes de registar, e só quem enviou ou quem tem Eliminar.
- As páginas ficam na base de dados, e por isso no backup diário, porque as pastas de ficheiros do site são públicas. Só as abre quem tem o menu Compras e stock na mesma entidade.
- **No app (0.14.0)**, o menu Compras e stock abre as faturas: fotografar, escolher da galeria ou enviar um PDF, rever e registar, com as mesmas regras. Um código lido pela câmara que já é de um artigo escolhe esse artigo. Um PDF só se vê no site. As compras, o inventário e os movimentos ficam no site.
- O modelo é o Claude Opus 5.6 e não o do Scanner: aqui um algarismo errado é dinheiro errado.

### Comprovativo

Segue por email, como na Livraria (`livraria-pos-v1.md`): sozinho para quem fez check-in, ou para um endereço escrito no fim da venda. Reenvia-se na lista de vendas. O endereço da pessoa nunca aparece completo no ecrã. Se o envio falhar, a venda fica igual. Com a opção de impressora ligada, aparece também o botão Imprimir.

## 3. Definições

Em **Caixa → Definições**, por entidade: nome e logótipo da loja, limite de desconto, vender sem stock, quem vende pode registar ofertas, margem do preço sugerido, check-in (ligado de início), textos do comprovativo e se a loja tem impressora (desligado de início). Só na entidade Owner, **Entidades que compram aqui**: as pessoas delas fazem check-in e compram a crédito, e quem vende vê-lhes o nome. É uma lista própria, separada da da Livraria. As formas de pagamento começam com Dinheiro, TPA, MB WAY e Crédito e mudam-se no separador próprio. Os comprovativos usam o prefixo `VC`.

## 4. Dados (migrations `cantina01` a `cantina04`)

Catorze tabelas `canteen_*`, por entidade. Os check-ins ficam em `bookstore_checkins`, com a loja na coluna `shop` (`livraria` ou `cantina`).

| Tabela | Guarda |
|---|---|
| `canteen_lists` | categorias, marcas, fornecedores e motivos de oferta |
| `canteen_products`, `canteen_pack_items` | artigos e combos; o que cada combo leva |
| `canteen_purchases`, `canteen_purchase_lines` | compras e doações |
| `canteen_invoices`, `canteen_invoice_files` | faturas enviadas, o que se leu e as páginas |
| `canteen_invoice_aliases` | o nome que cada fornecedor dá a um artigo e quantas unidades traz |
| `canteen_stock_movements` | cada entrada e saída |
| `canteen_sales`, `canteen_sale_lines`, `canteen_sale_payments` | vendas e ofertas |
| `canteen_cash_sessions`, `canteen_cash_movements` | caixas, reforços, retiradas e compras pagas da gaveta |
| `canteen_payment_methods`, `canteen_settings` | configuração |
| `canteen_buyer_entities` | entidades que compram na Cantina da Owner |

## 5. Código

| Parte | Ficheiro |
|---|---|
| Regras | `appgenesis/modules/canteen/` |
| Rotas | `appgenesis/routes/canteen/` |
| Ecrãs | `templates/modules/canteen/`, `static/js/modules/canteen/`, `static/css/modules/canteen/canteen.css` |
| Partilhado com a Livraria | acesso, relatórios, leitura da folha, capas, clientes e CSS base |
| Instalação | `scripts/modules/setup_canteen.py` |
| Testes | `tests/test_cantina_*.py`; no CI correm também em Postgres (`CANTINA_TEST_DATABASE_URL`) |

## 6. Instalar

```bash
python scripts/modules/setup_canteen.py --activate <Nº da entidade>
```

Cria a secção, os menus e três motivos de oferta. Não dá acesso a ninguém: escolhem-se as funções e os perfis em Administrativo.

### Dar acesso

Sem função, o menu não aparece a ninguém, nem à Owner. Na entidade da Cantina, em Administrativo:

1. Quem tem uma função com todos os menus já vê a Cantina.
2. Para quem só vende: criar o perfil de autorização «Cantina: vendas», com o menu Ponto de venda da Cantina e as ações Exibir e Criar.
3. Criar a função «Vendedor da Cantina», com esse perfil e as pessoas.
4. Para quem gere: um perfil por menu, com Exibir, Criar, Editar e Eliminar.

## 7. Fora da v1

Pontos, vouchers, campanhas, scanner de artigos, procura de artigos em sites, os outros ecrãs no app móvel e ligação automática entre a compra da gaveta e Compras.

## 8. Importação da folha

**Catálogo → Importar**: escolher o Excel da AppVerboCafé, ver a simulação e confirmar. A folha não é alterada.

| Separador | O que entra |
|---|---|
| `VC_PRODUTOS`, `VC_STOCK` | artigos e preço de venda. Sem preço, o artigo entra inativo. |
| `VC_PACK` | só os combos ativos |
| `VC_COMPRAS` | compras e doações, juntas por fatura ou por dia e fornecedor |
| `VC_VENDAS` | nada se grava. A página lista as vendas a crédito, para ver se falta receber alguma. |

- Um artigo que só aparece nas compras é criado como matéria-prima, com aviso. Uma linha com erro fica de fora, com o número da linha.
- Repetir a importação não duplica: cada linha de compra guarda o `ID_TABLE` da folha.
- As vendas antigas não entram. O stock fica com tudo o que se comprou, por isso **é preciso fazer um inventário antes de começar a vender**.
- Com a folha de 2026-12-31: 50 artigos (1 inativo, sem preço), 5 combos, 53 compras com 67 linhas e 25 vendas a crédito para rever.

### Coluna a coluna

| Folha | Na Cantina |
|---|---|
| `VC_PRODUTOS`: ARTIGO, MARCA, PESO/VOLUME, CATEGORIA, EAN | nome, marca, peso ou volume, categoria e código de barras |
| `VC_PRODUTOS`: IMG PRODUTO | imagem do artigo: a importação mostra as que faltam e recebe os ficheiros |
| `VC_PRODUTOS`: PRODUTO FINAL | produto final; a falso, o artigo entra como matéria-prima |
| `VC_PRODUTOS`: STATUS | não entra: o estado vem do preço |
| `VC_STOCK`: PREÇO DE VENDA | preço do artigo |
| `VC_STOCK`: STOCK ATUAL, STATUS | não entram: o stock é a soma dos movimentos |
| `VC_PACK`: MENU COMBINADO, PRODUTO/EAN/QUANTIDADE 1 a 10, PREÇO FINAL, ATIVO | nome, artigos, quantidades e preço do combo; só os ativos |
| `VC_PACK`: PREÇO UNIDADE, PREÇO SUGERIDO, DESCONTO CONCEDIDO, ALARMISTICA | não entram: o Catálogo calcula o custo e o valor avulso |
| `VC_COMPRAS`: DATA, Nº FACTURA, FORNECEDOR, ARTIGO, EAN | data, fatura, fornecedor e artigo da compra |
| `VC_COMPRAS`: QUANTIDADE, QUANTIDADE DE UNIDADES, VALOR PAGO | embalagens, unidades por embalagem e total da linha |
| `VC_COMPRAS`: FORMA DE PAGAMENTO | `DOAÇÃO` entra como doação; o resto, como compra |
| `VC_COMPRAS`: MARGEM DE LUCRO, PREÇO SUGERIDO | margem única nas Definições, com preço sugerido no Catálogo |
| `VC_COMPRAS`: VALOR DA UNIDADE, UNIDADE MEDIDA, FRAÇÃO, STOCK | não entram: o custo por unidade calcula-se |
| `VC_VENDAS`: MENU BOX e PRODUTO 1 a 5, quantidades e preços | linhas da venda, sem limite de cinco |
| `VC_VENDAS`: FORMA DE PAGAMENTO, TOTAL RECEBIDO, TROCO, NOME | pagamentos, entregue, troco e cliente a crédito |
| `VC_VENDAS`: TIPO `DOAÇÃO`, DESCRIÇÃO DA DOAÇÃO | oferta com motivo |
| `VC_VENDAS`: `DOAÇÃO DI` como pagamento | forma de pagamento, se for precisa: cria-se no separador próprio |
| `VC_VENDAS`: STATUS DA TESOURARIA, DOC. SOMA | entregas da caixa, com o valor confirmado por quem recebe; a ligação ao SOMA fica fora |
| `Integração Vendas`: SALDO INICIAL, totais por forma, COMPRAS, DEVOLUÇÃO, CAIXA FINAL, REPASSE | abertura, resumo, compras da gaveta, devoluções, fecho e entregas da caixa |
| `Financeiro`: DATA, MONTANTE, DESCRIÇÃO | compra paga da gaveta |
| `Financeiro`: Nº RECIBO, IMAGEM DO RECIBO, NOME RECEBEDOR | não entram: escrevem-se na descrição; a fotografia do recibo fica fora da v1 |
| USEREMAIL, IDUSER, TIMESTAMP | quem e quando ficam gravados em cada registo novo |

Os dados de `VC_VENDAS`, `Integração Vendas` e `Financeiro` não se importam: a tabela diz onde cada coisa passa a registar-se.

## 9. Por confirmar com o dono do projeto

1. Entidade onde a Cantina fica ativa: a mesma da Livraria.
2. Vender sem stock ligado de início.
3. Ofertas permitidas a quem vende.
4. Vendas antigas da folha de fora, como na Livraria.
