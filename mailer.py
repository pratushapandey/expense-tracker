"""Sends email through any SMTP provider."""

import smtplib
import ssl
import threading
import time
from email.message import EmailMessage

import certifi

import steps


def connect(config):
    """A signed-in connection to the mail server."""
    host, port = config["SMTP_HOST"], config["SMTP_PORT"]
    secure = ssl.create_default_context(cafile=certifi.where())  # some computers' Python has no certificates of its own
    if port == 465:
        server = smtplib.SMTP_SSL(host, port, timeout=20, context=secure)
    else:
        server = smtplib.SMTP(host, port, timeout=20)
    try:
        if port != 465:
            server.starttls(context=secure)
        if config["SMTP_USER"]:
            server.ehlo()
            if "PLAIN" in server.esmtp_features.get("auth", "").split():
                # login() would try other ways after a refusal, and Gmail hangs up on those, which hides the real reason.
                server.user, server.password = config["SMTP_USER"], config["SMTP_PASSWORD"]
                server.auth("PLAIN", server.auth_plain)
            else:
                server.login(config["SMTP_USER"], config["SMTP_PASSWORD"])
    except BaseException:
        server.close()
        raise
    return server


last_check = {"for": None, "at": 0, "refused": False}


def refused(config):
    """Does the mail server turn down our address and password? Remembered for ten minutes. Being offline doesn't count."""
    settings = tuple(config[name] for name in ("SMTP_HOST", "SMTP_PORT", "SMTP_USER", "SMTP_PASSWORD"))
    if last_check["for"] != settings or time.time() - last_check["at"] > 600:
        try:
            connect(config).close()
            no = False
        except smtplib.SMTPAuthenticationError as error:
            no = 500 <= error.smtp_code < 600  # 4xx means "try again later"
        except (OSError, smtplib.SMTPException):
            no = False
        last_check.update({"for": settings, "at": time.time(), "refused": no})
    return last_check["refused"]


def send(app, to, subject, body, wait=False):
    """Send in the background, so a slow mail server never holds up the page. With wait, return whether it was sent."""
    config = app.config
    if to.endswith(".invalid"):  # a demo account
        return False
    if not config["SMTP_HOST"]:
        if app.debug:
            app.logger.warning("No SMTP_HOST set, so this email was not sent.\nTo: %s\nSubject: %s\n\n%s", to, subject, body)
        else:
            app.logger.error("An email could not be sent because SMTP_HOST is not set.")
        return False

    message = EmailMessage()
    message["From"] = f"Cashlume <{config['MAIL_FROM']}>"
    message["To"] = to
    message["Subject"] = subject
    message.set_content(body)

    def deliver():
        try:
            with connect(config) as server:
                server.send_message(message)
            steps.write("email", "Sent")
            return True
        except (OSError, smtplib.SMTPException):
            app.logger.exception("Could not send an email")
            return False

    if wait or not config["BACKGROUND_THREADS"]:
        return deliver()
    threading.Thread(target=deliver, daemon=True).start()
