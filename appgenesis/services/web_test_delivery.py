"""Teste individual pelo socket da entidade, sem reenvio automático."""
from dataclasses import dataclass, field
import os
import re

import httpx


################################################################################
# (1) PILOTO INDIVIDUAL POR ENTIDADE
################################################################################

def prepare_web_test(number, configuration):
    ticket = os.getenv("WA_WEB_TEST_ID", "")
    recipient = configuration.get("test_recipient_phone", "")
    if (type(number) is not int or number <= 0 or str(number) != os.getenv("WA_WEB_TEST_ENTITY")
            or not re.fullmatch(r"[a-f0-9]{32}", ticket)
            or not configuration.get("enabled") or not configuration.get("department_name")
            or not isinstance(recipient, str) or not re.fullmatch(r"[1-9][0-9]{7,14}", recipient)):
        return None
    return WebTest(number, recipient, ticket)


@dataclass(frozen=True)
class WebTest:
    number: int
    recipient: str = field(repr=False)
    ticket: str = field(repr=False)

    def send(self, message):
        if not message.strip() or len(message.encode("utf-16-le")) > 8192:
            return False, None, "invalid"
        try:
            transport = httpx.HTTPTransport(uds=f"/run/wa/{self.number}/api.sock", retries=0)
            with httpx.Client(transport=transport, timeout=30, trust_env=False,
                              base_url=f"http://localhost/v1/{self.number}/") as client:
                prior = client.post("receipt", json={"id": self.ticket}).raise_for_status().json()
                if prior != {"status": "missing"}:
                    return False, None, "reserved"
                if client.post("status", json={}).raise_for_status().json() != {"state": "ready"}:
                    return False, None, "offline"
                result = client.post("send", json={
                    "id": self.ticket, "recipient": self.recipient, "message": message,
                }).raise_for_status().json()
                if isinstance(result, dict) and result.get("status") in ("sent", "delivered", "read", "played"):
                    return True, self.ticket, None
        except (httpx.HTTPError, OSError, ValueError):
            pass
        return False, None, "unconfirmed"
