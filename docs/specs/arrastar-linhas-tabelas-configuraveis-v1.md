# Arrastar linhas para mudar a ordem (tabelas configuráveis) — v1

Padrão global de todas as tabelas criadas por `createConfigurableItemsManager_v1`
(`static/js/modules/configurable_items_manager_core_v1.js`) que têm Subir/Descer em Ações
(`actions.move`): Configuração dos campos, Campos adicionais, Campos Subsequentes e as outras.

- Cada linha tem uma pega (⠿) no início da primeira coluna. Só se arrasta pela pega:
  o clique na linha continua a abrir a edição.
- Enquanto arrasta, a linha fica esbatida e uma linha azul mostra onde vai cair
  (acima ou abaixo da linha por baixo do ponteiro, pela metade da altura).
- Ao largar usa `moveItemRelative_v1`, o mesmo do Subir/Descer: grava logo quando a
  tabela tem `persistOnChange`.
- Pointer events: funciona com rato e toque (a pega tem `touch-action: none`).
- Só reordena entre as linhas visíveis. Para mover para longe: Subir/Descer em Ações
  ou mais entradas por página.
- Subir/Descer em Ações mantêm-se (teclado e mover entre páginas).

Teste: `tests/test_configurable_items_drag_reorder_browser.py` (job `browser` do CI).
