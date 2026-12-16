# Registos sem duplicados e estado do registo (v1)

## Registos duplicados

- Configura-se em Definições > Menu > processo > Campos Subsequentes, bloco **Registos duplicados**: marcam-se os campos que, juntos, não podem repetir (`menu_config["unique_fields"]`). Sem campos marcados não há verificação.
- Vale para registos partilhados por entidade (`process_records`), na criação, na edição e ao reativar. Compara sem diferença de maiúsculas e acentos.
- Só contam registos **ativos**. Um duplicado que já existia continua a poder ser editado enquanto os campos da regra não mudarem.
- Não há índice único na base de dados.
- Implementação: `appgenesis/services/unique_records.py`.

## Ativar e inativar

- As listas de processo não têm botão Inativar/Ativar. O estado muda ao editar o registo, no campo **Estado**; o registo passa para o outro bloco.
- Só muda o estado quem vê e pode alterar o campo de estado no Objeto do perfil (validado no servidor).
