"""Gera src/icons.ts a partir do catalogo de icones do site, para o app mostrar os mesmos desenhos.

Correr na raiz do repositorio: python appgenesis-mobile/scripts/generate_icons.py
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from appgenesis.services.sidebar_icon_catalog import ICON_CATALOG  # noqa: E402

# So do app: navegacao e botoes. Material Design Icons (Apache 2.0), como o catalogo.
APP_ICONS = {
    "ui-menu": '<path d="M3 18h18v-2H3v2zm0-5h18v-2H3v2zm0-7v2h18V6H3z"/>',
    "ui-back": '<path d="M20 11H7.83l5.59-5.59L12 4l-8 8 8 8 1.41-1.41L7.83 13H20v-2z"/>',
    "ui-next": '<path d="M10 6 8.59 7.41 13.17 12l-4.58 4.59L10 18l6-6z"/>',
    "ui-search": '<path d="M15.5 14h-.79l-.28-.27A6.47 6.47 0 0 0 16 9.5 6.5 6.5 0 1 0 9.5 16c1.61 0 3.09-.59 '
                 '4.23-1.57l.27.28v.79l5 4.99L20.49 19l-4.99-5zm-6 0a4.5 4.5 0 1 1 0-9 4.5 4.5 0 0 1 0 9z"/>',
    "ui-send": '<path d="M2.01 21 23 12 2.01 3 2 10l15 2-15 2z"/>',
    "ui-mic": '<path d="M12 14a3 3 0 0 0 3-3V5a3 3 0 0 0-6 0v6a3 3 0 0 0 3 3zm5-3a5 5 0 0 1-10 0H5a7 7 0 0 0 6 6.92V21h2v-3.08A7 7 0 0 0 19 11h-2z"/>',
    "ui-stop": '<path d="M6 6h12v12H6z"/>',
    "ui-plus": '<path d="M19 13h-6v6h-2v-6H5v-2h6V5h2v6h6v2z"/>',
    "ui-trash": '<path d="M6 19c0 1.1.9 2 2 2h8c1.1 0 2-.9 2-2V7H6v12zM19 4h-3.5l-1-1h-5l-1 1H5v2h14V4z"/>',
    "ui-edit": '<path d="M3 17.25V21h3.75L17.81 9.94l-3.75-3.75L3 17.25zM20.71 7.04a.996.996 0 0 0 0-1.41l-2.34-2.34a.996.996 0 0 0-1.41 0l-1.83 1.83 3.75 3.75 1.83-1.83z"/>',
    "ui-check": '<path d="M9 16.17 4.83 12l-1.42 1.41L9 19 21 7l-1.41-1.41L9 16.17z"/>',
    "ui-down": '<path d="M7.41 8.59 12 13.17l4.59-4.58L18 10l-6 6-6-6 1.41-1.41z"/>',
    "ui-prev": '<path d="M15.41 7.41 14 6l-6 6 6 6 1.41-1.41L10.83 12l4.58-4.59z"/>',
    "ui-phone": '<path d="M17 1.01 7 1c-1.1 0-2 .9-2 2v18c0 1.1.9 2 2 2h10c1.1 0 2-.9 2-2V3c0-1.1-.9-1.99-2-1.99zM17 '
                '19H7V5h10v14z"/>',
}

icons = {key: str(entry["svg"]) for key, entry in ICON_CATALOG.items()} | APP_ICONS
lines = [
    "// Gerado por scripts/generate_icons.py. Nao editar a mao.",
    "// Material Design Icons, licenca Apache 2.0. Todos em viewBox 0 0 24 24.",
    "export const ICONS: Record<string, string> = {",
    *(f"  {json.dumps(key)}: {json.dumps(svg)}," for key, svg in icons.items()),
    "};",
    "",
]
(ROOT / "appgenesis-mobile" / "src" / "icons.ts").write_text("\n".join(lines), encoding="utf-8", newline="\n")
