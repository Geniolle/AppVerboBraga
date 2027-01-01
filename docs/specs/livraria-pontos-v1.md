# Livraria: check-in por QR, pontos e vouchers (v1)

Plano autorizado pelo dono do projeto em 2026-12-29. Completa `docs/specs/livraria-pos-v1.md`.

## 1. Ideia

Quem compra na livraria faz **check-in** no ponto de venda com o telemóvel. A venda fica ligada a essa pessoa. Com o check-in, a compra dá **pontos**; ao chegar aos pontos definidos, sai sozinho um **voucher** de desconto, que a pessoa vê na app Gênesis e usa numa compra seguinte. Sem check-in vende-se como antes, com os mesmos toques, e não há pontos.

## 2. Percurso

1. Quem vende toca em **Check-in**, na barra de cima do ponto de venda. Aparece um QR Code.
2. A pessoa lê o QR na app Gênesis (cartão **Pontos da livraria**, no Início). Também serve a câmara do telemóvel: abre uma página do site que passa para a app ou, com a sessão do site aberta, confirma ali.
3. O ponto de venda mostra o nome, os pontos e os vouchers da pessoa por cima da venda, com um botão para tirar.
4. Quem vende pode aplicar um voucher. O total desce logo.
5. No fim, o ecrã e o comprovativo dizem quantos pontos a compra deu.

## 3. Regras

| Assunto | Regra |
|---|---|
| QR Code | Serve uma vez, para uma pessoa, durante 5 minutos. Na base de dados fica só o hash. Ler o QR não basta: grava-se quando a pessoa confirma. Na app, ler dentro do leitor já é confirmar. |
| Loja | O QR da Cantina usa a mesma página, sem pontos (`docs/specs/cantina-pos-v1.md`). Um código de uma loja não serve na outra. |
| Check-in feito | Vale 12 horas e uma só venda. Acompanha a venda posta em espera e sai quando ela acaba ou é limpa. |
| Quem pode | Conta ativa, com pessoa associada, da entidade do ponto de venda ou de uma entidade que compre nesta loja (`docs/specs/livraria-entidades-v1.md`). Não precisa de nenhum menu da Livraria. A conta de suporte não faz check-in. |
| Pontos | Pelo valor pago, já com descontos, pelo número de livros ou pelos dois (`docs/specs/livraria-campanhas-v1.md`). O número fixa-se na venda: mudar a regra não muda o passado. |
| Venda a crédito | Com check-in, quem deve é a pessoa do check-in. Os pontos entram quando a dívida fica toda paga. |
| Voucher | É um desconto, não um pagamento: caixa e relatórios continuam certos. Divide-se pelos livros em proporção. Um por venda. Não conta para o limite de desconto de quem vende. |
| Emissão | Automática, ao chegar aos pontos definidos; os pontos descem nesse momento. Valor, compra mínima e validade ficam os do dia da emissão. |
| Anular | Tira os pontos da venda e devolve o voucher usado nela, com a validade que tinha. Se o saldo ficar negativo, cancelam-se vouchers por usar. Se já foram usados, o saldo fica negativo e as compras seguintes compensam. Uma anulação nunca é recusada por causa dos pontos. |
| Repetir o envio | O mesmo pedido devolve a mesma venda, mesmo com o check-in e o voucher já gastos. |

## 4. Configuração

**Caixa → Campanhas → Regra dos pontos**, por entidade, para quem tem Editar no menu Caixa:

| Campo | Valor inicial |
|---|---|
| Check-in e pontos | Desligado |
| Pontos por cada euro | 1 |
| Pontos por cada livro | 0 |
| Pontos por voucher | 100 |
| Valor do voucher | 5,00 € |
| Compra mínima para usar o voucher | 10,00 € (sempre maior do que o valor do voucher) |
| Validade do voucher, em dias | 90 |

Desligar esconde o check-in e o cartão da app. Pontos e vouchers ficam guardados.

## 5. Dados (migration `livraria07`)

- `bookstore_checkins`: hash do QR, quem o criou, validade, pessoa e hora da confirmação.
- `bookstore_vouchers`: número por entidade, pessoa, valor, compra mínima, validade, pontos que custou, usado em, cancelado em.
- `bookstore_points`: extrato com sinal (`earn`, `earn_void`, `voucher`, `voucher_void`). O saldo é a soma. Cada venda e cada voucher só entram uma vez por tipo.
- `bookstore_sales`: `checkin_id` (único), `voucher_id` e `points`. `bookstore_sale_lines`: `voucher_amount`, a parte do voucher dentro do desconto da linha.
- `bookstore_settings`: os campos da secção 4 (`points_per_book` veio com `livraria08`).

## 6. Privacidade

- O ponto de venda só recebe o nome, os pontos, os vouchers e a dívida de quem fez check-in, e nunca a lista de pessoas.
- A venda guarda só a ligação à pessoa. Cada pessoa vê apenas os seus pontos e vouchers.
- Antes de confirmar, a página diz o que a loja passa a ver.

## 7. Onde se vê quem comprou

**Relatórios → Clientes**, com período e Excel: compras, total, última compra, pontos e vouchers por usar de cada pessoa. As anulações descontam no dia em que foram feitas. As vendas sem cliente aparecem só no resumo.

## 8. Código

| Parte | Ficheiro |
|---|---|
| Regras | `appgenesis/modules/bookstore/points.py`; definições em `settings.py` |
| Ligação à venda, à dívida e à anulação | `sales.py`, `credit.py` |
| Pedidos do ponto de venda | `routes/bookstore/pos.py` (`/livraria/pos/checkin`) |
| Página do QR | `routes/bookstore/checkin.py` (`/livraria/checkin/{código}`) |
| App | `POST /api/mobile/v1/bookstore/checkin`; cartão em `mobile_home.py`, com `scan` quando a app deve mostrar o leitor |

## 9. Entrega

1. Servidor, ponto de venda, relatório, definições e logótipo da entidade na barra (em vez do nome).
2. App 0.5.0, com o leitor de QR. Depois do servidor, porque a app de testes usa a produção.

As campanhas vieram depois: `docs/specs/livraria-campanhas-v1.md`.

Fora do âmbito: aniversários, pontos em atividades que não são compras e envio de notificações.
