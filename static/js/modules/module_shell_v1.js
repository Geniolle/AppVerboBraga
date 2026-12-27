// Paginas de modulo (templates/modules/module_shell.html): liga as listas aos componentes do Genesis.
(function (global) {
  "use strict";

  const document = global.document;

  //###################################################################################
  // (1) LISTAS: PESQUISA, RODAPE, MENU DE ACOES, CONFIRMACAO E AVISOS
  //###################################################################################

  function start() {
    const shell = global.AppGenesisProcessShell;
    shell.enhanceSearchableTableCards({ root: document });
    shell.enhanceLoadMoreTables({ root: document });
    shell.enhanceTableActionMenus({ root: document });
    shell.enhanceConfirmableActions({ root: document });
    shell.enhanceResponsiveTableColumns({ root: document });
    shell.enhanceFeedbackToasts({ source: "url" });

    // O editor em linha abre por baixo da linha: ela tem de estar visivel antes.
    document.querySelectorAll("table[data-admin-inline-edit-param]").forEach((table) => {
      const key = new URLSearchParams(global.location.search).get(table.dataset.adminInlineEditParam);
      const row = key && table.querySelector(`tr[data-record-key="${CSS.escape(key)}"]`);
      if (row) {
        shell.revealTableRow(row);
      }
    });
  }

  document.addEventListener("DOMContentLoaded", start);

  //###################################################################################
  // (2) CLICAR NA LINHA ABRE O REGISTO
  //###################################################################################

  document.addEventListener("click", (event) => {
    const row = event.target.closest("tr[data-row-edit-href]");
    if (!row || event.target.closest("a, button, form, input, select, textarea, label, summary, details, .table-actions")) {
      return;
    }
    const scroller = document.querySelector("main.content");
    try {
      // Lido por admin_subprocess_inline_editor_v1.js: a linha fica no mesmo sitio depois da recarga.
      global.sessionStorage.setItem("appgenesisRowEditScrollV1", String(scroller ? scroller.scrollTop : global.scrollY));
    } catch (error) {
      // Sem sessionStorage a pagina abre no topo; nao bloqueia.
    }
    global.location.href = row.dataset.rowEditHref;
  });
})(window);
