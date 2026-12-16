# Registos vencidos passam a inativos (v1)

Opção por processo de lista: **Definições > menu > Campos Subsequentes > Registos vencidos**, "Passar a inativos quando a data passar" (um campo de data do processo). Guardada em `menu_config["expiry_date_field"]`; sem campo não há regra.

- Vencido = data **anterior** a hoje (hora de Lisboa). No próprio dia continua ativo.
- Sem data ou data inválida: ativo.
- O estado é calculado na leitura (`process_records_service`), nada se grava: mudar a data para o futuro devolve o registo aos ativos.
- Vencido não se reativa à mão; altera-se a data.
- Vencido conta como inativo em todo o lado, incluindo "Eliminar" (só nos inativos).

Implementação: `appgenesis/services/expiry_records.py`.
