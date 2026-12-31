"""Ordem A a Z de nomes visiveis (menus, abas): sem distinguir maiusculas nem acentos."""

from __future__ import annotations

import unicodedata


def chave_ordem_nome_v1(value: object) -> str:
    text = unicodedata.normalize("NFD", str(value or "").strip().casefold())
    return "".join(char for char in text if not unicodedata.combining(char))
