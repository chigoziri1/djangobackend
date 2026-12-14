"""Email backend that delivers through Brevo's HTTP API (port 443).

Render's Free web services block outbound SMTP (ports 25/465/587), so the
default SMTP backend cannot reach smtp.gmail.com there. Brevo's transactional
API uses HTTPS, which is always allowed.

Enable it with:
    EMAIL_BACKEND=store.email_backends.BrevoEmailBackend
    BREVO_API_KEY=<v3 API key from Brevo>
    DEFAULT_FROM_EMAIL=<sender address verified in Brevo>
"""

import logging

import requests
from django.conf import settings
from django.core.mail.backends.base import BaseEmailBackend

logger = logging.getLogger(__name__)


class BrevoEmailBackend(BaseEmailBackend):
    api_url = "https://api.brevo.com/v3/smtp/email"

    def __init__(self, fail_silently=False, **kwargs):
        super().__init__(fail_silently=fail_silently)
        self.api_key = getattr(settings, "BREVO_API_KEY", None)

    def send_messages(self, email_messages):
        if not email_messages:
            return 0

        if not self.api_key:
            if not self.fail_silently:
                raise ValueError("BREVO_API_KEY is not configured.")
            return 0

        sent = 0
        for message in email_messages:
            try:
                self._send(message)
                sent += 1
            except Exception as exc:  # noqa: BLE001 - mirror BaseEmailBackend
                logger.error("Brevo email to %s failed: %s", message.to, exc)
                if not self.fail_silently:
                    raise

        return sent

    def _send(self, message):
        payload = {
            "sender": {
                "email": message.from_email,
                "name": getattr(settings, "EMAIL_SENDER_NAME", "Smart Store"),
            },
            "to": [{"email": address} for address in message.to],
            "subject": message.subject,
            "textContent": message.body,
        }

        if message.cc:
            payload["cc"] = [{"email": address} for address in message.cc]
        if message.bcc:
            payload["bcc"] = [{"email": address} for address in message.bcc]
        if message.reply_to:
            payload["replyTo"] = {"email": message.reply_to[0]}

        response = requests.post(
            self.api_url,
            json=payload,
            headers={
                "accept": "application/json",
                "content-type": "application/json",
                "api-key": self.api_key,
            },
            timeout=15,
        )

        if response.status_code >= 400:
            raise RuntimeError(
                f"Brevo API returned {response.status_code}: {response.text[:300]}"
            )
