# Reporte financeiro privado

A página /users/new?menu=administrativo&reporte=tesouraria usa a sessão do AppGenesis. A função deve permitir exibir Administrativo, a entidade tem de ter o módulo tesouraria ativo e a conta tem de coincidir com o ID interno do utilizador autenticado e o email configurados. Sem configuração, o acesso fica fechado.

## Preparação

Usar o override docker-compose.treasury.yml em conjunto com o compose do ambiente e definir TREASURY_PRIVATE_DIR com o caminho absoluto de uma pasta privada fora do Git e da raiz pública. Nunca partilhar a pasta entre ambientes. O servidor só lê esse diretório. Usar dados sintéticos e conta de teste em staging. O exemplo de acesso.json é fictício.

```json
{"entity_number": 9999, "user_id": 321, "email": "piloto@example.invalid"}
```

Na pasta do Tesouraria-SOMA, usar o Python isolado desse projeto para executar scripts/export_treasury.py do AppGenesis. Sem argumentos testa a leitura e o cálculo. Com --destino seguido do caminho de uma pasta nova, cria CONTAORDEM.csv e T_EXTRATO.csv com as colunas utilizadas. Transferir apenas estes ficheiros por canal privado. Preservar acesso.json separado das exportações e substituir os dados em conjunto. Nunca transferir a chave do Google. Não existe sincronização automática.

## Ficheiros complementares opcionais

CSV UTF-8, separador vírgula, datas ISO e valores decimais em euros sem separador de milhar. Fornecer apenas conjuntos completos e conferidos para o período. O sistema não consegue detetar compromissos omitidos na fonte.

- compromissos.csv usa mes,plano,previsto,vencimento. Uma linha por plano de custo fixo e mês (AAAA-MM). O plano deve ser exclusivo desse compromisso. O pagamento é apurado pelas saídas validadas do mês, sem IDs repetidos.
- posicao.csv usa mes,saldo_final,reservas,outros_compromissos,media_essencial,recorrente. Uma linha por mês. Saldo final conciliado. Reservas e outros compromissos excluem valores já contados nos custos fixos em falta e não se sobrepõem. A média mensal de despesas essenciais e as receitas recorrentes são fornecidas pela Tesouraria.

O reporte é provisório. Os totais registados incluem todas as linhas, incluindo duplicados. Movimentos MVV precisam de extrato identificável. O histórico apresenta até doze meses com movimentos. A hora da exportação é a hora de modificação do ficheiro no servidor.

## Verificação

Confirmar em staging o acesso da conta piloto, recusa por URL direta para outra conta e outra entidade, ausência do menu sem entitlement e filtros de mês em desktop e telemóvel. Seguir docs/operations/production-deploy.md para o ciclo de publicação.
