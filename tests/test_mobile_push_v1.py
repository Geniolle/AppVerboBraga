"""Notificações push do app: formato do token e corpo do envio para a Expo.

Regras: docs/specs/notificacoes-push-v1.md.
"""

from appgenesis.services.mobile_push import build_messages, is_valid_expo_token


def test_aceita_token_expo_nos_dois_formatos():
    assert is_valid_expo_token("ExponentPushToken[abc-123_XYZ]")
    assert is_valid_expo_token("ExpoPushToken[abc-123]")


def test_recusa_token_fora_do_formato_expo():
    assert not is_valid_expo_token("")
    assert not is_valid_expo_token("fcm:abc123")
    assert not is_valid_expo_token("ExponentPushToken[]")
    assert not is_valid_expo_token("ExponentPushToken[abc def]")
    assert not is_valid_expo_token("ExponentPushToken[" + "a" * 300 + "]")


def test_corpo_do_envio_leva_titulo_texto_e_destino():
    notice = {
        "title": "Para resolver",
        "body": "Confirme a sua escala de domingo",
        "data": {"menu": "escalas", "record": "12"},
    }
    messages = build_messages([("ExponentPushToken[abc]", notice)])
    assert messages == [{
        "to": "ExponentPushToken[abc]",
        "title": "Para resolver",
        "body": "Confirme a sua escala de domingo",
        "sound": "default",
        "data": {"menu": "escalas", "record": "12"},
    }]


def test_sem_data_envia_objeto_vazio():
    messages = build_messages([("ExponentPushToken[abc]", {"title": "t", "body": "b"})])
    assert messages[0]["data"] == {}
