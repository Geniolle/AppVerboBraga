"""Capas dos livros: a imagem e aberta, endireitada, reduzida e gravada de novo em WEBP.

Gravar de novo tira os dados da fotografia (local, equipamento) e recusa ficheiros que so parecem imagens.
"""

from __future__ import annotations

import secrets
from io import BytesIO
from pathlib import Path
from typing import BinaryIO

from PIL import Image, ImageOps

from appgenesis.config.settings import settings
from appgenesis.modules.bookstore.catalog import CatalogError

COVER_URL_PREFIX = "/static/bookstore/"
MAX_MB = 5  # o Nginx de producao recusa pedidos acima de 6 MB
MAX_PIXELS = 50_000_000
MAX_SIZE = (600, 900)


# ###################################################################################
# (1) GRAVAR
# ###################################################################################
def open_image(content: bytes, label: str = "A capa", size: tuple[int, int] = MAX_SIZE) -> Image.Image:
    """A imagem direita, reduzida para caber em size, sobre branco e sem os dados da fotografia."""
    if len(content) > MAX_MB * 1024 * 1024:
        raise CatalogError(f"{label} é demasiado grande. O limite é {MAX_MB} MB.")
    try:
        with Image.open(BytesIO(content), formats=("JPEG", "PNG", "WEBP")) as image:
            # Antes de abrir os pixeis: um ficheiro pequeno pode esconder uma imagem enorme.
            if image.width * image.height > MAX_PIXELS:
                raise CatalogError(f"{label} tem dimensões demasiado grandes.")
            image.draft("RGB", (size[0] * 2, size[1] * 2))
            cover = ImageOps.exif_transpose(image)
            # CMYK (capas de grafica) nao passa diretamente a RGBA.
            cover = (cover.convert("RGB") if cover.mode == "CMYK" else cover).convert("RGBA")
    except CatalogError:
        raise
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as error:
        raise CatalogError(f"{label} não é uma imagem válida. Use PNG, JPG ou WEBP.") from error
    cover.thumbnail(size, Image.Resampling.LANCZOS)
    page = Image.new("RGB", cover.size, "white")
    page.paste(cover, mask=cover.getchannel("A"))
    return page


def cover_bytes(content: bytes, label: str = "A capa") -> bytes:
    """A imagem pronta a gravar ou a mostrar."""
    output = BytesIO()
    open_image(content, label).save(output, "WEBP", quality=82)
    return output.getvalue()


def store_cover(source: BinaryIO, label: str = "A capa") -> str:
    """Grava a capa e devolve o endereco publico."""
    cover = cover_bytes(source.read(MAX_MB * 1024 * 1024 + 1), label)
    name = f"cover_{secrets.token_hex(16)}.webp"
    (settings.BOOKSTORE_COVERS_DIR / name).write_bytes(cover)
    return f"{COVER_URL_PREFIX}{name}"


# ###################################################################################
# (2) APAGAR
# ###################################################################################
def delete_cover(url: str | None) -> None:
    """Apaga o ficheiro de uma capa, so dentro da pasta das capas."""
    clean = str(url or "")
    name = clean.removeprefix(COVER_URL_PREFIX)
    if clean.startswith(COVER_URL_PREFIX) and name and name == Path(name).name:
        (settings.BOOKSTORE_COVERS_DIR / name).unlink(missing_ok=True)


__all__ = ["COVER_URL_PREFIX", "cover_bytes", "delete_cover", "open_image", "store_cover"]
