# Data com calendário da entidade (v1)

- Campo tipo **Data** tem a opção **Seguir calendário da entidade (só dias de trabalho)** no Layout do campo (`use_entity_calendar`).
- Dias de trabalho = `dias_de_culto` em Dados da empresa > Dados organizativos (Calendário de trabalho).
- Com a opção ligada, o calendário só deixa escolher dias de trabalho; os outros ficam desativados.
- Campo só de leitura (Objeto em "visualizar", regra Só leitura ou Exibir detalhes): o calendário não abre.
- Sem dias configurados na entidade: sem limite.
- Servidor recusa a gravação de data fora dos dias de trabalho (`process_data.py`), mesmo que o input seja editado à mão.
- Código: `static/js/new_user/05b_calendario_entidade_v1.js`, `dados_organizativos.date_allowed_by_entity_calendar_v1`.
