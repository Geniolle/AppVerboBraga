# Mercadorias (v1)

**Estado:** aprovada pelo dono do projeto em 2027-01-01. Em construção por etapas (secção 9): etapas 1 a 5 feitas. O módulo ainda não está instalado nem ativo em nenhuma entidade.

Módulo **Mercadorias**: stock dos produtos dos cabazes e do material de uso ou consumo da igreja. Substitui as abas "Mercadorias" e "Mercadorias Stock" da AppVerboBraga (AppSheet).

## 1. Porquê

Na app atual o produto é texto escrito em cada movimento. Os 402 movimentos têm 78 nomes, com repetições parecidas, 4 produtos com stock negativo, 6 produtos em duas categorias e nenhuma indicação de para onde foi a saída.

## 2. Âmbito

**Dentro da v1:** lista de produtos com foto, entradas, saídas com vários produtos, inventário, anulação, avisos de stock mínimo e de validade, três relatórios com Excel, uso no telemóvel pelo site.

**Fora da v1:** modelos de cabaz já preenchidos, nome da família apoiada, ligação à Tesouraria, avisos por WhatsApp ou email, código de barras, ecrãs na app Genesis instalada, controlo por lote.

## 3. Menus

Secção **Mercadorias**, com três menus. Nome, ícone, ordem e secção mudam-se em Definições > Menu.

| Menu | Chave | Rota | O que tem |
|---|---|---|---|
| Produtos | `mercadorias_produtos` | `/mercadorias/produtos` | Separadores **Produtos** (foto, categoria, stock atual, mínimo e disponibilidade), **Categorias**, **Motivos de saída** e **Definições** (dias de aviso da validade) |
| Movimentos | `mercadorias_movimentos` | `/mercadorias/movimentos` | Botões Entrada, Saída e Inventário; lista dos movimentos |
| Relatórios | `mercadorias_relatorios` | `/mercadorias/relatorios` | Stock atual, movimentos do período (por produto, motivo de saída ou departamento), falta comprar |

Os ecrãs seguem o padrão do projeto: ativos e inativos em cards separados, pesquisa, edição por baixo da linha, rodapé Mais / Menos, Guardar antes de Cancelar.

## 4. Regras

### 4.1 Produto
- Nome e categoria obrigatórios. Foto e stock mínimo opcionais.
- Uma só categoria por produto. Categorias iniciais: **Cabaz** e **Material de uso ou consumo**.
- O tamanho vai no nome ("Arroz 1 kg"). Não há dois produtos com o mesmo nome, sem contar maiúsculas, acentos nem espaços a mais.
- As fotos podem tirar-se na hora, no telemóvel.
- Um produto com movimentos não se elimina, só se inativa. Só se inativa com stock zero.

### 4.2 Entrada
- Data, origem (**Compra** ou **Doação**) e uma ou mais linhas com produto, quantidade e validade opcional.
- Numa compra, o fornecedor e o valor total pago são opcionais. Uma doação não tem valor.

### 4.3 Saída
- Data, **motivo** e **departamento** obrigatórios, e uma ou mais linhas com produto e quantidade.
- Os motivos são uma lista editável. Iniciais: Cabaz, Limpeza, Ceia, Estragado ou fora de prazo.
- Os departamentos são os da entidade, em Definições > Departamentos. Um departamento com saídas registadas não se elimina, só se inativa.
- Se um produto não tiver stock suficiente, toda a saída é recusada e o ecrã mostra quanto há de cada um.
- Por baixo do campo de notas aparece o aviso: "Não escreva nomes de pessoas ou famílias apoiadas."

### 4.4 Inventário
- Mostra os produtos com o stock do sistema; escreve-se a quantidade contada. Linhas vazias não contam.
- Guardar cria um acerto com a diferença e pede motivo.
- Se o stock mudou durante a contagem, esse produto tem de ser contado outra vez.

### 4.5 Quantidades e enganos
- Só unidades inteiras, maiores do que zero.
- Um movimento não se edita nem se apaga. Anula-se com motivo: o stock é reposto e o registo fica visível como anulado, com quem e quando.
- Anular uma entrada é recusado se deixasse o stock negativo.

### 4.6 Validade
- É um aviso aproximado, porque não se regista que unidade saiu. O cálculo assume que sai primeiro o que expira primeiro.
- "Expira em breve" começa 30 dias antes. O número muda-se nas Definições do módulo.

### 4.7 Avisos no Home e no sino
- Stock abaixo do mínimo e validade próxima ou ultrapassada.
- Só para quem tem **Editar** em Movimentos. O aviso desaparece quando a situação se resolve.
- No site aparecem como cartões no Home e no sino. Na app Genesis aparecem só como cartões no Início, sem botão Abrir, sem contar no sino e sem notificação.

## 5. Acesso

O acesso vem só das funções e perfis de autorização. Nenhum cargo ou departamento fica escrito no código. O servidor valida módulo, menu, ação e entidade em cada pedido.

| Menu | Exibir | Criar | Editar | Eliminar |
|---|---|---|---|---|
| Produtos | ver | novo produto | mudar produto, listas e definições | eliminar inativo sem movimentos |
| Movimentos | ver | entrada e saída | inventário | anular |
| Relatórios | ver e transferir Excel | | | |

**Configuração inicial na 1001:** Compras e Diaconato com Exibir nos três menus e Criar em Movimentos. Um responsável com todas as ações. Uma função local sem departamento nem cargo e com perfil de sistema `default` vale para todas as pessoas da entidade: estas funções têm de ter departamento ou cargo, ou perfil de sistema `super_user`.

## 6. Dados

Migration Alembic nova. Todas as tabelas têm `entity_id`; nada se mistura entre entidades.

| Tabela | Guarda |
|---|---|
| `supplies_settings` | dias de aviso da validade |
| `supplies_lists` | categorias e motivos |
| `supplies_products` | nome, categoria, foto, stock mínimo, stock atual, estado |
| `supplies_documents` | cada entrada, saída ou inventário: número, data, origem ou motivo, departamento, fornecedor, valor, notas, quem registou, anulação |
| `supplies_movements` | uma linha por produto do documento: quantidade com sinal e validade. Anular junta as linhas contrárias |

A base de dados recusa stock negativo, nomes repetidos, saídas sem motivo ou departamento, doações com valor e ligações entre entidades. As categorias, os motivos e os 30 dias iniciais criam-se ao ativar o módulo, pelo script ou em Processos adicionais (`appgenesis/modules/supplies/defaults.py`).

O stock atual só muda com um movimento, na mesma transação e com o produto bloqueado, para dois registos ao mesmo tempo não gastarem o mesmo stock. O mesmo pedido enviado duas vezes não grava duas vezes.

## 7. O que se reutiliza

| Necessidade | Já existe |
|---|---|
| Módulo ativável e menus | `appgenesis/modules/menus.py`, `scripts/modules/setup_canteen.py` como modelo |
| Regras de stock e de inventário | padrão de `appgenesis/modules/canteen/stock.py` |
| Fotos e fotografia tirada na hora | `appgenesis/modules/bookstore/covers.py` e o campo já usado na Livraria |
| Excel | `appgenesis/modules/bookstore/reports_excel.py` |
| Aspeto dos ecrãs | CSS e componentes da Livraria e da Cantina |

**Avisos:** `appgenesis/modules/supplies/alerts.py`, ligado em `appgenesis/services/home_cards.py`. Foi o primeiro módulo a avisar no Home e no sino.

## 8. Dados iniciais

- Importam-se só os produtos, com nomes e categorias revistos. Os movimentos antigos ficam na folha.
- A lista revista é aprovada pelo dono do projeto antes de ser carregada. A rever: "Massa espirais , Óleo" (não é um produto), "Torttilhas", "Salsichas" e "Salsicha lata", os vários feijões, e os 6 produtos com duas categorias (Copo, Feijão preto enlatado, Leite, Papel higiénico, Papel higiénico húmido, Sabonete líquido).
- As fotos não se importam. Tiram-se na primeira contagem.
- O stock começa a zero e entra com a **primeira contagem real**, feita em Inventário.
- O menu antigo **Stock** da 1001 (0 registos) é desativado, sem ser apagado.

## 9. Etapas

Cada etapa é um PR com testes, CI verde e validação.

| # | Etapa | Fica pronta quando |
|---|---|---|
| 1 | Base: módulo, tabelas, menus e acesso | Sem módulo ou sem perfil, a rota responde 403 |
| 2 | Produtos, categorias, motivos e definições | Cria, edita, inativa e fotografa no telemóvel |
| 3 | Entradas, saídas, inventário e anulação | O stock bate sempre com a soma dos movimentos, também com dois registos em simultâneo |
| 4 | Relatórios e Excel | Os totais batem com os movimentos |
| 5 | Avisos no Home e no sino | Só o responsável os vê, e desaparecem quando resolvidos |
| 6 | Carga dos produtos, acessos e ativação na 1001 | Primeira contagem feita e menu Stock antigo desativado |

Em cada etapa avalia-se também o Adam (`docs/adam/COVERAGE.md`), como pede o `AGENTS.md`. Alterações de dados em produção só com backup e registo no roadmap.

## 10. Escolhas confirmadas com a aprovação

1. Motivo inicial "Estragado ou fora de prazo", para as perdas terem registo próprio.
2. Departamento obrigatório em todas as saídas.
3. As fotos da app antiga não se importam.
4. Só se inativa um produto com stock zero.
