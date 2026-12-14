# Abas de consulta (v1)

Uma aba de consulta mostra, num processo tipo lista, os registos de outra aba que cumprem uma condição. Não grava nem copia registos.

## Configuração
Definições > configurar o menu > Campos Subsequentes > **Nova aba de consulta** (`menu_config.query_tabs`):

| Campo | Para quê |
|---|---|
| Nome da aba | texto da aba; vazio numa aba existente remove-a |
| Aba de origem | aba cujos registos se mostram |
| Campo da condição e Valor | ex.: Informar incidente na aula = Sim (num campo sim/não escreve-se "Sim" ou "Não") |
| Colunas | nenhuma marcada = as da aba de origem |

## Comportamento
Cartões ativos e inativos como na origem. Abrir uma linha abre o mesmo registo, com as mesmas permissões; Guardar volta à aba de consulta. Não há criar nem copiar. A Condição do perfil continua a limitar os registos de cada pessoa.

## Ocultar
Perfil de autorização > **Ocultar** (abas de consulta ou de dados do processo e **Registos inativos**; nada marcado por defeito). Registos inativos: o cartão não aparece e o servidor não envia esses registos. Uma aba só desaparece se todos os perfis do utilizador com Exibir nesse menu a ocultarem; o Owner vê tudo. Numa aba de dados oculta o servidor também recusa gravar e não envia os registos dela. Código: `hidden_tab_keys_v1` e `hide_process_tabs_v1` (`access_filter.py`).

Código: `appgenesis/services/query_tabs.py`, `appendQueryTabSectionsV1` e `applyQueryTabLayoutV1`.
