// Abre o ponto de venda em ecra inteiro, por cima da pagina atual.
// Mudar de pagina cancela sempre o ecra inteiro, por isso o ponto de venda abre num iframe no proprio toque.
// Sem ecra inteiro no aparelho (iPhone), a ligacao funciona como antes.
(function (window, document) {
  "use strict";

  const PATHS = ["/livraria/pos", "/cantina/pos"];

  // Volta a pagina onde a pessoa estava, lida outra vez: as vendas mudaram o stock e a caixa.
  async function close(url) {
    if (document.fullscreenElement) {
      await document.exitFullscreen().catch(() => {});
    }
    window.location.assign(url || window.location.href.split("#")[0]);
  }

  function open(url) {
    const frame = document.createElement("iframe");
    frame.title = "Ponto de venda";
    frame.src = url;
    frame.style.cssText = "position:fixed;inset:0;z-index:2147483647;width:100%;height:100%;border:0;background:#fff";
    frame.addEventListener("pos-close", () => close());
    frame.addEventListener("load", () => {
      let place = null;
      try {
        place = frame.contentWindow.location;
        if (place.href === "about:blank") {
          return;
        }
      } catch (_error) {
        place = null; // sem ligacao: a pagina de erro do browser
      }
      if (!place || !PATHS.includes(place.pathname)) {
        close(place ? place.href : url); // por exemplo, a entrada, quando a sessao terminou
        return;
      }
      frame.contentWindow.focus(); // o teclado e o leitor escrevem no ponto de venda
    });
    window.AppGenesisSidebarGlobalRefreshV1?.stop();
    // O teclado nao pode chegar a pagina de tras. Ao sair, ela e lida de novo.
    [...document.body.children].forEach((child) => { child.inert = true; });
    document.documentElement.style.overflow = "hidden";
    document.body.append(frame);
    // Recusado pelo aparelho, o ponto de venda ocupa na mesma toda a janela.
    document.documentElement.requestFullscreen({ navigationUI: "hide" }).catch(() => {});
  }

  document.addEventListener("click", (event) => {
    const link = event.target.closest(PATHS.map((path) => `a[href="${path}"]`).join(","));
    if (!link || !document.fullscreenEnabled || event.defaultPrevented
      || event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) {
      return;
    }
    event.preventDefault();
    open(link.href);
  });
})(window, document);
