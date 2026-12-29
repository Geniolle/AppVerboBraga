# Livraria: uma loja que serve várias entidades (v1)

Pedido pelo dono do projeto em 2026-12-29: a Verbo Shop passa da entidade Nº 1001 para a Nº 1000 e só aparece lá. As pessoas da 1001 continuam a comprar com check-in, pontos, vouchers e crédito. Completa `livraria-pos-v1.md`, `livraria-pontos-v1.md` e `livraria-campanhas-v1.md`.

## 1. Regras

| Assunto | Regra |
|---|---|
| Onde está a loja | Na entidade com o módulo `livraria` ativo. Só ela tem os menus e o ponto de venda. Nas outras, os menus não aparecem e o endereço direto responde 403. |
| Quem compra | As pessoas da entidade da loja e as das entidades escolhidas em **Entidades que compram nesta loja**. |
| Quem pode servir outras | Só a entidade Owner. Quem vende vê o nome das pessoas de outra entidade e o fim do telefone. |
| Uma entidade, uma loja | Uma entidade compra numa só loja e não pode ter a sua. A app sabe sempre qual mostrar. |
| O que quem compra vê | Os cartões da app (campanhas, pontos e vouchers) e a página do QR. Nenhum menu. |
| Tirar uma entidade | As pessoas dela deixam de fazer check-in, de aparecer na procura e de ver os cartões. Vendas, dívidas, pontos e vouchers ficam guardados, e as dívidas continuam a receber-se. |
| Pessoa | É o par entidade e pessoa. O número da pessoa repete-se entre entidades: sozinho não diz quem é. |

### Uma livraria por entidade

Decidido pelo dono do projeto em 2026-12-29. Os ecrãs e os menus são iguais para todas; catálogo, compras, stock, caixa, vendas, definições e relatórios são de cada entidade e nunca se misturam.

- Liga-se e desliga-se em **Administrativo → Entidade → Processos adicionais**, só pela Owner. O admin da entidade vê os menus se tiver uma função que os dê.
- Ao ligar, a entidade fica com a sua loja, vazia, e deixa de comprar na de outra. O que lá ficou gravado não muda.
- Desligar pede confirmação, exige a caixa fechada e não apaga nada. Ao religar, os dados voltam a aparecer.
- Tudo o que existia em 2026-12-29 pertence à entidade Nº 1000.

## 2. Configuração

**Caixa → Definições**, para quem tem Editar no menu Caixa:

- **Nome da loja** e **Logótipo da loja**: aparecem no ponto de venda, no comprovativo e no check-in. Vazios, valem os da entidade.
- **Entidades que compram nesta loja**: só na entidade Owner.

## 3. Dados (migration `livraria09`)

- `bookstore_buyer_entities`: a entidade que compra (chave) e a loja.
- `bookstore_settings`: `store_name` e `logo_path`. A imagem fica na pasta das capas.
- `bookstore_sales.customer_entity_id` e `member_entity_id` em `bookstore_checkins`, `bookstore_vouchers` e `bookstore_points`. A ligação à pessoa usa esta entidade, e não a da loja. Nos registos que já existiam ficou a entidade da loja.

**Voltar atrás:** a versão anterior da aplicação não grava pontos nem vendas com pessoa com esta migration. Antes de mudar os dados, faz-se `downgrade livraria08` e repõe-se a imagem anterior. Depois de uma pessoa de outra entidade comprar, o `downgrade` recusa: repõe-se o backup.

## 4. Mudar a loja de entidade

`scripts/modules/move_bookstore_entity.py`, dentro do contentor `web`:

```bash
python scripts/modules/move_bookstore_entity.py --de 1001 --para 1000 --loja "Verbo Shop" --vendas 8 --caixas 3
```

- Sem `--gravar` só simula: faz tudo e desfaz.
- Passam os livros, as listas, as compras, as formas de pagamento, as definições e as campanhas.
- **Apaga** as vendas, as caixas, os check-ins, os pontos e os vouchers. Serve só enquanto forem de teste. `--vendas` e `--caixas` dizem quantas se mandou apagar; havendo outras, para sem gravar.
- O stock de cada livro volta à soma das compras e das contagens. O custo médio não muda.
- Desativa o módulo na entidade antiga, ativa-o na nova e põe a antiga a comprar nela.

## 5. Código

| Parte | Ficheiro |
|---|---|
| Quem compra e que loja serve cada entidade | `appgenesis/modules/bookstore/buyers.py` (`Buyer`, `store_of`, `buyer_entities`) |
| Nome e logótipo | `settings.py` (`store_identity`) |
| App e página do QR | `appgenesis/services/mobile_bookstore.py`, `routes/bookstore/checkin.py` |
| Ligar e desligar | `appgenesis/services/entity_module_toggles.py` |
| Testes | `tests/test_livraria_entidades_v1.py`, `tests/test_livraria_duas_lojas_v1.py` |
