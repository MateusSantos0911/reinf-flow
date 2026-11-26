from __future__ import annotations

import smtplib
from email.message import EmailMessage

from .config import settings


def send_password_reset(email: str, reset_url: str) -> bool:
    if not settings.smtp_host or not settings.smtp_from:
        return False
    message = EmailMessage()
    message["Subject"] = "Redefinição de senha — Mensageria EFD-Reinf"
    message["From"] = settings.smtp_from
    message["To"] = email
    message.set_content(
        "Foi solicitada uma redefinição de senha para sua conta na Mensageria EFD-Reinf.\n\n"
        f"Abra este endereço em até 30 minutos:\n{reset_url}\n\n"
        "Se você não fez esta solicitação, ignore esta mensagem."
    )
    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as client:
        if settings.smtp_starttls:
            client.starttls()
        if settings.smtp_username:
            client.login(settings.smtp_username, settings.smtp_password or "")
        client.send_message(message)
    return True

