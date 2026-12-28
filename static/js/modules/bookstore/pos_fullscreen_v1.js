// Ponto de venda: botao de ecra inteiro e saida. Aberto por pos_open_v1.js, vive num iframe da pagina anterior.
(function (window, document) {
  "use strict";

  const page = window.parent.document; // a propria pagina, quando se abre pelo endereco
  const button = document.querySelector("[data-pos-fullscreen]");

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
  }

  document.querySelector("[data-pos-exit]").addEventListener("click", (event) => {
    if (window.frameElement) {
      event.preventDefault();
      window.frameElement.dispatchEvent(new window.parent.CustomEvent("pos-close"));
    }
  });
})(window, document);
