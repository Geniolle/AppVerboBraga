# Pendências no Home e no sino (v1)

## Regra
Fica na configuração do processo (`menu_config.pending_rule`), editada em Definições > configurar o menu > Campos Subsequentes > **Pendências no Home e no sino**. Só aparece em processos tipo lista.

| Chave | Significado |
|---|---|
| `field_key`, `value` | o que abre a pendência (ex.: Informar incidente = Sim) |
| `done_field_key`, `done_value` | o que a fecha (ex.: Status incidente = Concluído) |
| `title` | título do bloco no Home (vazio = nome do menu) |

Pendente = registo ativo, com o campo que abre no valor indicado e o campo que fecha ainda sem o seu. Acentos e maiúsculas não contam; num campo sim/não escreve-se "Sim" ou "Não".

## Quem vê
Só pelas permissões, nunca pelo nome da função: menu visível, ação **Editar**, Condição "todos os registos" e Objeto com alteração do campo que fecha nos registos de outras pessoas.

## Onde aparece
- Home: um bloco por processo, com as colunas de **Exibir na lista** mais o campo que fecha, e o botão **Abrir** (`?open_record=<id>`).
- Sino: soma as pendências ao número do suporte; havendo pendências, abre o Home.

Sair da pendência é concluir, não é ver. Sem email nem WhatsApp. Código: `appgenesis/services/pending_records.py`.
