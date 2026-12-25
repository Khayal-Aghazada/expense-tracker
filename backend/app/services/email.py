import base64
import logging
import smtplib
from dataclasses import dataclass
from email.message import EmailMessage

from sqlalchemy.orm import Session, sessionmaker

from app.config import Settings
from app.core.crypto import Cipher, DecryptionError
from app.core.email_template import render_html
from app.core.timeutil import utc_now
from app.models.email_queue import EmailQueueItem, EmailStatus
from app.repositories.email_queue import EmailQueueRepository

logger = logging.getLogger("app.email")

MAX_ATTEMPTS = 5
DELIVERY_BATCH = 20
SMTP_TIMEOUT_SECONDS = 15
SMTP_SSL_PORT = 465
DELIVERY_ERRORS = (OSError, smtplib.SMTPException, DecryptionError)


@dataclass(frozen=True)
class Attachment:
    filename: str
    content: bytes


class EmailService:
    def __init__(self, session: Session, cipher: Cipher):
        self.repository = EmailQueueRepository(session)
        self.cipher = cipher

    def enqueue(self, to_address: str, subject: str, body: str, attachment: Attachment | None = None) -> EmailQueueItem:
        item = EmailQueueItem(to_address=to_address, subject=subject, body=self.cipher.encrypt(body))
        if attachment is not None:
            item.attachment_name = attachment.filename
            item.attachment = self.cipher.encrypt(base64.b64encode(attachment.content).decode("ascii"))
        return self.repository.add(item)


class SmtpSender:
    def __init__(self, settings: Settings):
        self.settings = settings

    @property
    def configured(self) -> bool:
        return bool(self.settings.smtp_host and self.settings.smtp_user and self.settings.smtp_password)

    def _connect(self) -> smtplib.SMTP:
        host, port = self.settings.smtp_host, self.settings.smtp_port
        if port == SMTP_SSL_PORT:
            return smtplib.SMTP_SSL(host, port, timeout=SMTP_TIMEOUT_SECONDS)
        connection = smtplib.SMTP(host, port, timeout=SMTP_TIMEOUT_SECONDS)
        connection.starttls()
        return connection

    def send(self, to_address: str, subject: str, body: str, attachment: Attachment | None = None) -> None:
        message = EmailMessage()
        message["From"] = self.settings.smtp_from or self.settings.smtp_user
        message["To"] = to_address
        message["Subject"] = subject
        message.set_content(body)
        message.add_alternative(render_html(subject, body), subtype="html")
        if attachment is not None:
            message.add_attachment(attachment.content, maintype="application", subtype="pdf", filename=attachment.filename)
        with self._connect() as connection:
            connection.login(self.settings.smtp_user, self.settings.smtp_password)
            connection.send_message(message)


def _attachment_of(item: EmailQueueItem, cipher: Cipher) -> Attachment | None:
    if item.attachment is None:
        return None
    return Attachment(item.attachment_name, base64.b64decode(cipher.decrypt(item.attachment)))


def _deliver_item(item: EmailQueueItem, sender: SmtpSender, cipher: Cipher) -> None:
    try:
        sender.send(item.to_address, item.subject, cipher.decrypt(item.body), _attachment_of(item, cipher))
    except DELIVERY_ERRORS as exc:
        item.attempts += 1
        if item.attempts >= MAX_ATTEMPTS:
            item.status = EmailStatus.FAILED.value
        logger.warning("Email %s delivery failed: %s", item.id, type(exc).__name__)
        return
    item.status = EmailStatus.SENT.value
    item.sent_at = utc_now()


def deliver_pending(session_factory: sessionmaker, settings: Settings, cipher: Cipher) -> None:
    sender = SmtpSender(settings)
    if not sender.configured:
        return
    with session_factory() as session:
        for item in EmailQueueRepository(session).pending(DELIVERY_BATCH):
            _deliver_item(item, sender, cipher)
        session.commit()
