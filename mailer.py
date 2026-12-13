"""Sends email through any SMTP provider."""

import smtplib
import ssl
import threading
from email.message import EmailMessage


def send(app, to, subject, body):
    """Send in the background, so a slow mail server never holds up the page."""
    config = app.config
    if not config["SMTP_HOST"]:
        if app.debug:
            app.logger.warning("No SMTP_HOST set, so this email was not sent.\nTo: %s\nSubject: %s\n\n%s", to, subject, body)
        else:
            app.logger.error("An email could not be sent because SMTP_HOST is not set.")
        return

    message = EmailMessage()
    message["From"] = f"Cashlume <{config['MAIL_FROM']}>"
    message["To"] = to
    message["Subject"] = subject
    message.set_content(body)

    def deliver():
        host, port = config["SMTP_HOST"], config["SMTP_PORT"]
        secure = ssl.create_default_context()
        try:
            if port == 465:
                server = smtplib.SMTP_SSL(host, port, timeout=20, context=secure)
            else:
                server = smtplib.SMTP(host, port, timeout=20)
                server.starttls(context=secure)
            with server:
                if config["SMTP_USER"]:
                    server.login(config["SMTP_USER"], config["SMTP_PASSWORD"])
                server.send_message(message)
        except (OSError, smtplib.SMTPException):
            app.logger.exception("Could not send an email")

    threading.Thread(target=deliver, daemon=True).start()
