# Livraria: campanhas e regra dos pontos (v1)

Pedido e autorizado pelo dono do projeto em 2026-12-29. Completa `docs/specs/livraria-pos-v1.md` e `docs/specs/livraria-pontos-v1.md`.

## 1. Ideia

Cada entidade cria as suas campanhas e decide quanto vale uma compra em pontos. Enquanto uma campanha decorre, o ponto de venda aplica-a sozinho e as pessoas veem-na na app Gênesis, num aviso ao abrir.

## 2. Onde se configura

**Caixa → Campanhas**. Ver é para quem abre o menu Caixa; **Criar**, **Editar** e **Eliminar** seguem as ações do perfil nesse menu. A aba tem três cartões: Campanhas ativas, Campanhas inativas e Regra dos pontos (para quem tem Editar).

| Campo | Para que serve |
|---|---|
| Nome | Título na app, na venda e no comprovativo. Obrigatório, até 80 caracteres |
| Tipo | **Desconto**, **Pontos a multiplicar** ou **Só aviso** |
| Desconto (%) ou Multiplicar os pontos por | Acima de 0 e abaixo de 100, ou um número inteiro de 2 a 10. Um aviso não tem valor |
| Livros | Todos, ou só os de uma categoria |
| Quem recebe | Só no desconto: toda a gente ou só quem faz check-in. Os pontos são sempre de quem faz check-in |
| Primeiro dia e Último dia | Os dois contam, em dias de Lisboa |
| Estado | Uma inativa nunca vale, seja qual for a data. Só se elimina uma inativa |
| Mensagem na app | Até 300 caracteres. Obrigatória num aviso |

O estado na lista é calculado: Agendada, A decorrer, Terminada, Check-in desligado ou Inativa.

## 3. Regras

| Assunto | Regra |
|---|---|
| Várias campanhas no mesmo livro | Não se somam. Vale o maior desconto e, à parte, a maior multiplicação de pontos |
| Com o desconto de quem vende | Não se somam: vale o maior. O limite de quem vende só se aplica ao desconto que essa pessoa dá |
| Com voucher | O voucher desconta depois, sobre o que sobra |
| Quem decide o preço | O servidor. O ecrã manda a percentagem que mostrava; se já não for essa, a venda é recusada, o total é corrigido e quem vende confirma outra vez |
| Repetir o envio | O mesmo pedido devolve a mesma venda, mesmo com a campanha já acabada |
| Depois da venda | A linha guarda o desconto e o nome da campanha desse dia. Alterar ou eliminar a campanha não muda vendas |
| Check-in e pontos desligados | As campanhas de pontos e as que exigem check-in não valem nem aparecem na app. As outras continuam |
| Categoria usada numa campanha | Não se elimina; fica nos inativos |

### Regra dos pontos

- Há **pontos por cada euro** e **pontos por cada livro**. Zero não conta; com os dois, somam-se; os dois a zero não se aceitam. «Um livro, um ponto» é 0 por euro e 1 por livro.
- Pontos da venda = soma, livro a livro, de (valor pago × pontos por euro + exemplares × pontos por livro) × multiplicação da campanha. Arredonda-se para baixo, uma só vez, no fim.
- A mudança vale para as vendas seguintes. Ao mudar de euros para livros, rever também os **Pontos por voucher**: 100 pontos passam a ser 100 livros.

## 4. Na app

- `GET /api/mobile/v1/home` devolve `campaigns`: `id`, `title`, `offer`, `message` e `until`, já em texto, só com as campanhas em vigor.
- A partir da app 0.6.0, o Início mostra um aviso com as campanhas que a pessoa ainda não viu nesse telemóvel, ao abrir o app ou ao voltar a ele. Aparece uma vez por campanha e nunca por cima de outro ecrã.
- O cartão **Campanhas da livraria** fica no Início enquanto a campanha durar, também na app 0.5.0.
- Não é uma notificação push: com o app fechado, nada aparece. A base das push já existe (`docs/specs/notificacoes-push-v1.md`); enviar também as campanhas é um passo seguinte, depois de a app as receber.

## 5. Dados (migration `livraria08`)

- `bookstore_campaigns`: uma linha por campanha, sempre com a entidade.
- `bookstore_settings.points_per_book`, com 0 nas entidades que já existiam: nada muda para elas.
- `bookstore_sale_lines.campaign_name`: só quando foi a campanha a dar o desconto.

## 6. Código

| Parte | Ficheiro |
|---|---|
| Regras | `appgenesis/modules/bookstore/campaigns.py`; pontos em `points.py` e `settings.py` |
| Venda | `sales.py`, `routes/bookstore/pos.py`, `static/js/modules/bookstore/pos_v1.js` |
| Aba | `routes/bookstore/cash.py`, `templates/modules/bookstore/cash.html`, `static/js/modules/bookstore/campaigns_v1.js` |
| App | `appgenesis/services/mobile_bookstore.py`, `appgenesis-mobile/src/Campaigns.tsx` |

Fora do âmbito: campanhas por notificação push, «leve 2, pague 1», campanhas por livro ou por pessoa, e relatório por campanha.
