"""Cifra Fernet para vetores e recortes faciais. A chave vem de ATTENDANCE_DATA_KEY (env), nunca da BD."""

from __future__ import annotations

import struct
from typing import Sequence

from cryptography.fernet import Fernet, InvalidToken

from appgenesis.config.settings import settings


class AttendanceKeyMissingError(RuntimeError):
    """ATTENDANCE_DATA_KEY ausente ou invalida."""


class AttendanceDataError(ValueError):
    """Dados cifrados invalidos: chave errada, token adulterado ou payload mal formado."""


def _fernet() -> Fernet:
    key = settings.ATTENDANCE_DATA_KEY
    if not key:
        raise AttendanceKeyMissingError("ATTENDANCE_DATA_KEY nao configurada.")
    try:
        return Fernet(key.encode())
    except ValueError as exc:
        raise AttendanceKeyMissingError("ATTENDANCE_DATA_KEY invalida.") from exc


def encrypt_bytes(data: bytes) -> bytes:
    return _fernet().encrypt(data)


def decrypt_bytes(token: bytes) -> bytes:
    try:
        return _fernet().decrypt(token)
    except InvalidToken as exc:
        raise AttendanceDataError("Dados cifrados invalidos.") from exc


def encode_vector(vec: Sequence[float]) -> bytes:
    return encrypt_bytes(struct.pack(f"<{len(vec)}f", *vec))


def decode_vector(blob: bytes) -> list[float]:
    raw = decrypt_bytes(blob)
    if len(raw) % 4:
        raise AttendanceDataError("Vetor com tamanho invalido.")
    return list(struct.unpack(f"<{len(raw) // 4}f", raw))
