// Catalogo da Livraria, Scanner: fotografa o livro e preenche o formulario. Nunca grava.
(function (document) {
  "use strict";

  const dialog = document.querySelector("[data-book-scan]");
  const covers = window.AppGenesisBookSearchV1;
  const form = document.querySelector('[data-admin-subprocess="livraria-criar"] form');
  if (!dialog || !covers || !form) {
    return;
  }
  const CONNECTION = "Sem ligação ao servidor. Tente outra vez.";
  const MAX_EDGE = 1600; // o servidor nao usa mais, e as duas fotografias tem de caber num pedido
  const TEXTS = ["titulo", "isbn", "codigo_barras"];
  const LISTS = ["autor", "editora"];
  const scanForm = dialog.querySelector("[data-book-scan-form]");
  const readButton = dialog.querySelector("[data-book-scan-read]");
  const notes = form.querySelector("[data-book-scan-notes]");
  let photos = {};
  let reading = null; // o pedido em curso: fechar a janela cancela-o
  let scanNumber = 0;

  function say(message, isError) {
    const status = dialog.querySelector("[data-book-scan-status]");
    status.textContent = message;
    status.classList.toggle("bookstore-search-error", Boolean(isError));
  }

  // (1) FOTOGRAFIAS
  async function shrink(file) {
    const url = URL.createObjectURL(file);
    try {
      const image = new Image();
      image.src = url;
      await image.decode();
      const scale = Math.min(1, MAX_EDGE / Math.max(image.naturalWidth, image.naturalHeight));
      const canvas = document.createElement("canvas");
      canvas.width = Math.round(image.naturalWidth * scale);
      canvas.height = Math.round(image.naturalHeight * scale);
      canvas.getContext("2d").drawImage(image, 0, 0, canvas.width, canvas.height);
      const blob = await new Promise((resolve) => { canvas.toBlob(resolve, "image/jpeg", 0.88); });
      if (!blob) {
        throw new Error("sem imagem");
      }
      return blob;
    } finally {
      URL.revokeObjectURL(url);
    }
  }

  function showPhoto(input, blob) {
    const image = input.parentElement.querySelector("img");
    if (image.src) {
      URL.revokeObjectURL(image.src);
    }
    image.hidden = !blob;
    if (blob) {
      image.src = URL.createObjectURL(blob);
    } else {
      image.removeAttribute("src");
    }
  }

  async function choosePhoto(input) {
    const file = input.files[0];
    if (!file) {
      return; // cancelou a camara: fica a fotografia que ja tinha
    }
    say("");
    readButton.disabled = true;
    try {
      const blob = await shrink(file);
      if (input.files[0] === file) {
        photos[input.name] = blob;
        showPhoto(input, blob);
      }
    } catch (_error) {
      delete photos[input.name];
      showPhoto(input, null);
      say("Não consegui abrir esta fotografia. Use PNG, JPG ou WEBP.", true);
    } finally {
      readButton.disabled = !photos.capa || Boolean(reading);
    }
  }

  function open() {
    photos = {};
    scanForm.reset();
    dialog.querySelectorAll("[data-book-scan-photo]").forEach((input) => showPhoto(input, null));
    readButton.disabled = true;
    say("");
    dialog.showModal();
  }

  // (2) PREENCHER O FORMULARIO
  function field(name) {
    return form.elements[name].closest(".field");
  }

  function unmark(name) {
    field(name).classList.remove("bookstore-scanned");
  }

  function setValue(name, value) {
    const input = form.elements[name];
    input.value = value;
    input.dispatchEvent(new Event(input.tagName === "SELECT" ? "change" : "input", { bubbles: true }));
    field(name).classList.add("bookstore-scanned");
  }

  // O que o livro anterior deixou e a pessoa nao mudou sai, para nao misturar dois livros.
  function clearScan() {
    [...TEXTS, ...LISTS].forEach((name) => {
      if (field(name).classList.contains("bookstore-scanned")) {
        form.elements[name].value = "";
        unmark(name);
      }
    });
    form.querySelectorAll("[data-book-scan-new]").forEach((option) => {
      if (!option.selected) {
        option.remove();
      }
    });
    covers.clearFilled(form);
    notes.replaceChildren();
    form.elements.origem.value = "";
  }

  function note(text, link) {
    const line = document.createElement("p");
    line.textContent = text;
    if (link) {
      const anchor = document.createElement("a");
      anchor.href = link.url;
      anchor.textContent = link.label;
      line.append(" ", anchor);
    }
    notes.append(line);
  }

  // O que a pessoa escreveu fica, mas pode ser do livro anterior: diz-se o que foi lido.
  function noteKept(name, read) {
    const label = field(name).querySelector("label").textContent.replace("*", "").trim();
    note(`${label}: ficou o que já lá estava. No livro li «${read}».`);
  }

  function offerSimilar(name, choice) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "bookstore-scan-neutral";
    button.textContent = `Usar ${choice.similar.label}`;
    button.addEventListener("click", () => {
      setValue(name, choice.similar.value);
      button.previousElementSibling.remove();
      button.remove();
    });
    note(`${choice.label} é novo na lista. Já existe um nome parecido:`);
    notes.append(button);
  }

  function setChoice(name, choice) {
    const select = form.elements[name];
    if (!choice) {
      return;
    }
    if (select.value) {
      if (select.value !== choice.value) {
        const known = [...select.options].find((option) => option.value === choice.value);
        noteKept(name, choice.label || (known ? known.text : ""));
      }
      return;
    }
    if (choice.label) {
      const option = new Option(`${choice.label} (novo)`, choice.value);
      option.dataset.bookScanNew = "";
      select.add(option, 1);
    }
    setValue(name, choice.value);
    if (choice.similar) {
      offerSimilar(name, choice);
    }
  }

  async function setCover(book, number) {
    if (covers.hasCover(form)) {
      return;
    }
    covers.placeCover(form, await (await fetch(book.capa)).blob());
    if (!book.isbn || !book.titulo) {
      return;
    }
    // A do fornecedor costuma ser melhor. Entretanto ja se pode preencher e guardar com a fotografia.
    const cover = await covers.coverByIsbn(form, book.isbn, book.titulo);
    if (cover && number === scanNumber && covers.isFilledCover(form)) {
      covers.placeCover(form, cover);
    }
  }

  function fill(book) {
    scanNumber += 1;
    clearScan();
    form.closest("details").open = true;
    note("Confirme os campos assinalados antes de Guardar.");
    TEXTS.forEach((name) => {
      const typed = form.elements[name].value.trim();
      if (book[name] && !typed) {
        setValue(name, book[name]);
      } else if (book[name] && typed !== book[name]) {
        noteKept(name, book[name]);
      }
    });
    LISTS.forEach((name) => setChoice(name, book[name]));
    book.notes.forEach((text) => note(text));
    if (book.sameTitle) {
      note("Já existe um livro com este título:", book.sameTitle);
    }
    form.elements.origem.value = "scanner";
    setCover(book, scanNumber).catch(() => note("A capa não ficou preenchida. Escolha-a à mão."));
    form.scrollIntoView({ block: "start" });
    form.elements[form.elements.titulo.value ? "preco" : "titulo"].focus({ preventScroll: true });
  }

  // (3) LER
  async function read() {
    const body = new FormData();
    Object.entries(photos).forEach(([name, blob]) => body.append(name, blob, `${name}.jpg`));
    const request = new AbortController();
    reading = request;
    readButton.disabled = true;
    say("A ler o livro…");
    try {
      const response = await fetch(dialog.dataset.bookScan, {
        method: "POST", body, headers: { Accept: "application/json" }, signal: request.signal,
      });
      const book = await response.json().catch(() => ({}));
      if (request.signal.aborted) {
        return;
      }
      if (!response.ok || !("existing" in book)) {
        say(book.error || CONNECTION, true);
        return;
      }
      if (book.existing) {
        say(`Este livro já está no Catálogo: ${book.existing.label}. A abrir…`);
        window.location.assign(book.existing.url);
        return;
      }
      dialog.close();
      fill(book);
    } catch (_error) {
      if (!request.signal.aborted) {
        say(CONNECTION, true);
      }
    } finally {
      if (reading === request) {
        reading = null;
        readButton.disabled = !photos.capa;
      }
    }
  }

  // (4) EVENTOS
  document.querySelector("[data-book-scan-open]").addEventListener("click", open);
  dialog.querySelector("[data-book-scan-close]").addEventListener("click", () => dialog.close());
  dialog.addEventListener("close", () => {
    if (reading) {
      reading.abort();
      reading = null;
    }
  });
  scanForm.addEventListener("change", (event) => choosePhoto(event.target));
  scanForm.addEventListener("submit", (event) => {
    event.preventDefault();
    if (photos.capa && !reading) {
      read();
    }
  });
  // So o que a pessoa escreve tira a marca; o que o Scanner preenche nao e um evento de confianca.
  ["input", "change"].forEach((type) => form.addEventListener(type, (event) => {
    if (event.isTrusted && event.target.name && event.target.closest(".bookstore-scanned")) {
      unmark(event.target.name);
    }
  }));
  form.addEventListener("reset", () => {
    scanNumber += 1;
    clearScan();
  });

  // Depois de Guardar um livro lido, volta aberto para o seguinte.
  const address = new URL(window.location.href);
  if (address.searchParams.has("scanner")) {
    address.searchParams.delete("scanner");
    window.history.replaceState(null, "", address);
    open();
  }
})(document);
