# Multiplicar unificado (v1)

Substitui Campos Quantidade (`count`). Um só recurso: **Multiplicar**.

## Modos

| Modo | Origem | Itens | Máximo |
|------|--------|-------|--------|
| Livre (`multiply`) | Ocupação = Multiplicar no campo | Utilizador escolhe valores | 10 |
| Opções únicas (`multiply_unique`) | Condição = Multiplicar com opções únicas (lista) | Cada item escolhe uma opção; opções usadas saem das seguintes | nº de opções |

## Grupo de campos

- Uma regra Multiplicar repete **um ou mais** campos (`repeated_field_keys`).
- Campos do grupo devem estar no **mesmo cabeçalho** (`header_key`).
- Campo base de Condição: sempre um só.

## Regra gravada (`process_quantity_fields`)

```json
{
  "key": "mult_<chave_do_primeiro_campo>",
  "label": "...",
  "mode": "multiply | multiply_unique",
  "quantity_field_key": "",
  "repeated_field_keys": ["campo_a", "campo_b"],
  "header_key": "custom_...",
  "max_items": 10,
  "item_label": "..."
}
```

`quantity_field_key` fica vazio (sem campo numérico).

## Validação (servidor)

- Campos existem e são do processo.
- Todos os campos do grupo têm o mesmo `header_key`.
- `max_items` entre 1 e 50; `multiply_unique` usa nº de opções.
- Campo que já é grupo de outra regra Multiplicar é rejeitado.

## Só leitura e Chave única (por campo do grupo)

Em Configuração dos campos > Campos do grupo Multiplicar, cada campo do grupo (incluindo o próprio campo, que aparece sempre marcado) tem dois vistos:

- **Só leitura** (`read_only_fields`): o campo mostra o valor de cada linha e não se edita.
- **Chave única** (`unique_fields`): a combinação dos campos marcados não se pode repetir entre linhas. Ex.: Departamento + Cargo (o mesmo departamento com outro cargo é permitido).

Chave única é validada no servidor ao gravar (Meus dados, processos e Contactos). A gravação é recusada com a mensagem "a linha N repete ... de outra linha". Linhas com a chave vazia não contam. A comparação ignora maiúsculas e espaços nas pontas. Pedido sem os vistos preserva o valor gravado.

Fonte Contactos (`read_only_source`): cada linha é um registo de `entity_department_memberships` com os campos pela ordem do grupo: 1.º departamento, 2.º cargo (sempre Só leitura em Meus dados), 3.º disponibilidade, 4.º ligação de escala. Em Contactos, a regra `departamento_cargo` usa a mesma ordem. O líder edita departamento e cargo; disponibilidade e ligação aparecem Só leitura.

## Migração

- `qty_*` (count) convertidos para `multiply` com o mesmo grupo (Q5-a: nº de itens = valor gravado).
- Campo numérico de quantidade deixa de existir no formulário.
- Remoção de Campos Quantidade ocorre só após migração validada em PRD (PR C).

## Fora de escopo deste spec

Layout visual do editor (PR B).
