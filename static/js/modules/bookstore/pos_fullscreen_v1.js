// Ponto de venda: botao de ecra inteiro e saida. Aberto por pos_open_v1.js, vive num iframe da pagina anterior.
(function (window, document) {
  "use strict";

  const page = window.parent.document; // a propria pagina, quando se abre pelo endereco
  const button = document.querySelector("[data-pos-fullscreen]");
  // Todas as saidas: a do cabecalho e as dos ecras da caixa, que pos_v1.js desenha.
  const EXIT = 'a[href="/users/new"]';

  function show() {
    const full = Boolean(page.fullscreenElement);
    const label = full ? "Sair do ecrã inteiro" : "Ecrã inteiro";
    button.setAttribute("aria-label", label);
    button.title = label;
    button.querySelector("path").setAttribute("d", full
      ? "M9 4v5H4M15 4v5h5M9 20v-5H4M15 20v-5h5"
      : "M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5");
  }

  if (page.fullscreenEnabled) {
    button.hidden = false;
    show();
    page.addEventListener("fullscreenchange", show);
    button.addEventListener("click", () => {
      const change = page.fullscreenElement
        ? page.exitFullscreen()
        : page.documentElement.requestFullscreen({ navigationUI: "hide" });
      change.catch(() => {});
    });

    // Imprimir o comprovativo pode tirar o ecra inteiro, e o botao fica tapado nesse ecra: o toque seguinte repoe-no.
    let restore = false;
    document.addEventListener("click", (event) => {
      if (event.target.closest('[data-action="print"]')) {
        restore = restore || Boolean(page.fullscreenElement);
      } else if (restore) {
        restore = false;
        if (!page.fullscreenElement && !event.target.closest(`[data-pos-fullscreen], ${EXIT}`)) {
          page.documentElement.requestFullscreen({ navigationUI: "hide" }).catch(() => {});
        }
      }
    }, true);
  }

  document.addEventListener("click", (event) => {
    if (window.frameElement && event.target.closest(EXIT)) {
      event.preventDefault();
      window.frameElement.dispatchEvent(new window.parent.CustomEvent("pos-close"));
    }
  });
})(window, document);
