"""Seleção do transporte da Agenda a partir da configuração da entidade."""
from dataclasses import dataclass, field

from appgenesis.domains.webhooks.agenda_delivery import send_agenda_message


################################################################################
# (1) MÉTODO E DESTINO DA ENTIDADE
################################################################################

SESSION_FIELD = "custom_message_session"
ACTIONS = ("status", "start", "qr", "stop")
TRANSPORT_FIELD = "custom_message_transport"
CLOUD_API = "cloud_api"
WHATSAPP_WEB = "whatsapp_web"
_CHANNELS = {
    "test": ("enabled", "test_recipient_phone"),
    "weekly": ("scheduled_enabled", "scheduled_recipient"),
}
_CLOUD_FIELDS = ("access_token", "phone_number_id", "graph_api_version", "template_name", "template_language")


def transport_key(extra):
    # Só os registos anteriores à introdução do campo herdam o método original.
    return extra.get(TRANSPORT_FIELD, CLOUD_API)


@dataclass(frozen=True)
class AgendaDelivery:
    entity_id: int
    channel: str
    recipient: str = field(repr=False)
    credentials: dict = field(repr=False)

    def send(self, message):
        if not message or not message.strip():
            raise ValueError("Resumo vazio.")
        success, mid, error = send_agenda_message(
            self.entity_id, self.channel, self.recipient, message, **self.credentials
        )
        return bool(success and mid), mid, error


def prepare_delivery(entity_id, channel, configuration, *, entity_number=None):
    """Bloquear métodos indisponíveis antes de reservar a semana ou contactar o fornecedor."""
    method = transport_key(configuration.get("additional_values", {}))
    if method == WHATSAPP_WEB and channel == "test" and entity_number is not None:
        from appgenesis.services.web_test_delivery import prepare_web_test

        return prepare_web_test(entity_number, configuration)
    if method != CLOUD_API:
        return None
    enabled, destination = _CHANNELS[channel]
    if not configuration.get(enabled) or not configuration.get("department_name"):
        return None
    recipient = configuration.get(destination)
    if not recipient or not all(configuration.get(key) for key in _CLOUD_FIELDS):
        return None
    return AgendaDelivery(entity_id, channel, recipient, {k: configuration[k] for k in _CLOUD_FIELDS})
