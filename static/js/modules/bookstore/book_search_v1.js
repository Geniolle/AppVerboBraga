// Catalogo da Livraria: procura o ISBN e a capa no site do fornecedor. So preenche campos vazios e nunca grava.
(function (document) {
  "use strict";

  // O que a pesquisa preencheu em cada formulario: escolher outro resultado limpa isso, e so isso.
  const filled = new WeakMap();
  const CONNECTION = "Sem ligação ao servidor. Tente outra vez.";

  function element(tag, className, text) {
    const node = document.createElement(tag);
    node.className = className;
    node.textContent = text || "";
    return node;
  }

  function say(box, message, isError) {
    const status = box.querySelector("[data-book-search-status]");
    status.textContent = message;
    status.classList.toggle("bookstore-search-error", Boolean(isError));
  }

  async function read(url) {
    let response;
    try {
      response = await fetch(url, { headers: { Accept: "application/json" } });
    } catch (_error) {
      throw new Error(CONNECTION);
    }
    if (response.ok) {
      return response;
    }
    const answer = await response.json().catch(() => ({}));
    throw new Error(answer.error || CONNECTION);
  }

  function coverUrl(box, token) {
    return `${box.dataset.bookSearch}/capa?${new URLSearchParams({ token })}`;
  }

  // (1) RESULTADOS
  function isbnText(isbns) {
    if (!isbns.length) {
      return "Sem ISBN no site";
    }
    return isbns.length === 1 ? `ISBN ${isbns[0]}` : `Mais do que um ISBN: ${isbns.join(", ")}`;
  }

  function resultItem(box, result) {
    const item = element("li", "bookstore-search-result");
    if (result.cover) {
      const image = element("img", "bookstore-cover");
      image.alt = "";
      image.src = coverUrl(box, result.cover);
      item.append(image);
    } else {
      item.append(element("span", "bookstore-cover bookstore-search-no-cover", "Sem capa"));
    }
    const text = element("div", "bookstore-search-text");
    text.append(element("strong", "", result.title), element("span", "", isbnText(result.isbns)));
    const button = element("button", "action-btn bookstore-search-use", "Usar");
    button.type = "button";
    button.setAttribute("aria-label", `Usar ${result.title}`);
    button.addEventListener("click", () => use(box, result));
    item.append(text, button);
    return item;
  }

  async function search(box) {
    const form = box.closest("form");
    const title = form.elements.titulo.value.trim();
    const list = box.querySelector("[data-book-search-results]");
    const button = box.querySelector("[data-book-search-button]");
    list.replaceChildren();
    if (!title) {
      say(box, "Escreva primeiro o título.", true);
      form.elements.titulo.focus();
      return;
    }
    button.disabled = true;
    say(box, "A procurar no site…");
    try {
      const query = new URLSearchParams({ fornecedor: box.querySelector("select").value, titulo: title });
      const { results, incomplete } = await (await read(`${box.dataset.bookSearch}?${query}`)).json();
      list.replaceChildren(...results.map((result) => resultItem(box, result)));
      say(box, (results.length ? "Escolha o livro certo." : "Nenhum livro parecido neste site.")
        + (incomplete ? " Algumas páginas do site não responderam: o livro pode não estar aqui." : ""));
    } catch (error) {
      say(box, error.message, true);
    } finally {
      button.disabled = false;
    }
  }

  // (2) PREENCHER O FORMULARIO
  function clearFilled(form) {
    const { isbn, cover } = filled.get(form) || {};
    const input = form.elements.capa;
    if (isbn && form.elements.isbn.value === isbn) {
      form.elements.isbn.value = "";
    }
    if (cover && input.files[0] === cover) {
      input.value = "";
      input.dispatchEvent(new Event("change", { bubbles: true }));
    }
    filled.delete(form);
  }

  function useIsbn(form, isbns) {
    const field = form.elements.isbn;
    if (!isbns.length) {
      return "O site não indica o ISBN.";
    }
    if (field.value.trim()) {
      return field.value.replace(/[\s-]/g, "") === isbns[0] && isbns.length === 1
        ? "O ISBN já era este."
        : `O ISBN que já tinha ficou. No site: ${isbns.join(", ")}.`;
    }
    if (isbns.length > 1) {
      return `O site indica mais do que um ISBN: ${isbns.join(", ")}. Confirme na contracapa e escreva o certo.`;
    }
    field.value = isbns[0];
    filled.set(form, { ...filled.get(form), isbn: isbns[0] });
    field.dispatchEvent(new Event("input", { bubbles: true }));
    return "ISBN preenchido.";
  }

  function hasCover(form) {
    return form.elements.capa.files.length > 0 || !form.querySelector("[data-cover-preview]").hidden;
  }

  // Fica registada como preenchida: escolher outro resultado pode troca-la.
  function placeCover(form, cover) {
    const input = form.elements.capa;
    const files = new DataTransfer();
    files.items.add(new File([cover], "capa.webp", { type: "image/webp" }));
    input.files = files.files;
    filled.set(form, { ...filled.get(form), cover: input.files[0] });
    input.dispatchEvent(new Event("change", { bubbles: true }));
  }

  async function useCover(box, form, token) {
    if (!token) {
      return "O site não tem a capa.";
    }
    if (hasCover(form)) {
      return "A capa que já tinha ficou.";
    }
    const cover = await (await read(coverUrl(box, token))).blob();
    if (hasCover(form)) {
      return "A capa que já tinha ficou."; // escolheu um ficheiro enquanto a imagem chegava
    }
    placeCover(form, cover);
    return "Capa preenchida.";
  }

  // (3) PARA O SCANNER: a capa do livro com este ISBN, no primeiro fornecedor que a tiver
  async function coverByIsbn(form, isbn, title) {
    const box = form.querySelector("[data-book-search]");
    const suppliers = box ? box.querySelectorAll("select option") : [];
    for (const { value } of suppliers) {
      try {
        const query = new URLSearchParams({ fornecedor: value, titulo: title });
        const { results } = await (await read(`${box.dataset.bookSearch}?${query}`)).json();
        const found = results.find((result) => result.cover && result.isbns.includes(isbn));
        if (found) {
          return await (await read(coverUrl(box, found.cover))).blob();
        }
      } catch (_error) {
        // Este fornecedor nao respondeu: tenta o seguinte.
      }
    }
    return null;
  }

  // So troca a capa que o Scanner pos: uma escolhida pela pessoa fica.
  function isFilledCover(form) {
    const { cover } = filled.get(form) || {};
    return Boolean(cover) && form.elements.capa.files[0] === cover;
  }

  window.AppGenesisBookSearchV1 = { clearFilled, coverByIsbn, hasCover, isFilledCover, placeCover };

  async function use(box, result) {
    const form = box.closest("form");
    const buttons = box.querySelectorAll("button");
    clearFilled(form);
    const isbn = useIsbn(form, result.isbns);
    buttons.forEach((button) => { button.disabled = true; });
    say(box, `${isbn} A buscar a capa…`);
    try {
      say(box, `${isbn} ${await useCover(box, form, result.cover)} Confirme e carregue em Guardar.`);
    } catch (error) {
      say(box, `${isbn} Capa: ${error.message}`, true);
    } finally {
      buttons.forEach((button) => { button.disabled = false; });
    }
  }

  document.addEventListener("click", (event) => {
    const button = event.target.closest("[data-book-search-button]");
    if (button) {
      search(button.closest("[data-book-search]"));
    }
  });
})(document);
