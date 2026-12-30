////////////////////////////////////////////////////////////////////////////////
// (1) AÇÕES CONFIGURADAS COM RESPOSTA PRIVADA E IMAGEM TEMPORÁRIA
////////////////////////////////////////////////////////////////////////////////
(() => {
  for (const group of document.querySelectorAll("[data-private-actions]")) {
    const labels = JSON.parse(group.dataset.labels);
    const image = group.querySelector("img");
    const status = group.querySelector("output");
    let timer;
    let active;
    function clear() {
      clearTimeout(timer);
      active?.abort();
      active = null;
      image.hidden = true;
      image.removeAttribute("src");
      status.textContent = "";
    }
    window.addEventListener("pagehide", clear);
    document.addEventListener("visibilitychange", () => { if (document.hidden) clear(); });
    document.addEventListener("click", event => { if (!group.contains(event.target)) clear(); });
    group.addEventListener("click", async event => {
      const button = event.target.closest("[data-private-action]");
      if (!button || button.disabled || active) return;
      clear();
      const request = new AbortController();
      active = request;
      try {
        const response = await fetch(group.dataset.privateActions + encodeURIComponent(button.dataset.privateAction), {
          method: "POST", cache: "no-store", mode: "same-origin", redirect: "error",
          headers: {"X-Entity-Number": group.dataset.entity}, signal: request.signal
        });
        if (!response.ok) throw new Error(response.status === 409 ? "disabled" : "failed");
        const result = await response.json();
        if (request.signal.aborted || !group.getClientRects().length) return;
        status.textContent = labels[result.state] || "";
        if (result.image?.startsWith("data:image/png;base64,")) {
          image.src = result.image;
          image.hidden = false;
          timer = setTimeout(clear, 20000);
        }
      } catch (error) {
        if (!request.signal.aborted) status.textContent = labels[error.message === "disabled" ? "disabled" : "failed"] || "";
      } finally {
        if (active === request) active = null;
      }
    });
  }
})();
