"""The e-mail channel (#178, docs/design/notifications.md Decisions 8 to 13).

Offered on a self-hosted server whose admin set SMTP_HOST and SMTP_FROM: main.py registers the
sender then, and the desktop app never does. A user types their address in Settings, and it's
confirmed with a 6-digit code sent to it; nothing else goes to an address before that.

An e-mail is worded in the language saved with the address (English or French). Its subject and
preview (the hidden preheader, what a mail client's list shows) never hold an amount: amounts only
appear further down the body. Logs never hold the address.
"""

import html
import logging
import secrets
import smtplib
import ssl
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage
from email.utils import formatdate, make_msgid, parseaddr

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.formatting import Formats, Lang
from app.core.security import hash_password, verify_password
from app.core.users import User
from app.platform.notifications import (
    Headline,
    Notification,
    NotificationKind,
    NotificationSettings,
    settings_of,
)

logger = logging.getLogger(__name__)

CHANNEL = "email"
SMTP_TIMEOUT_SECONDS = 30
CODE_VALID_FOR = timedelta(minutes=15)
CODE_RESEND_AFTER = timedelta(minutes=1)
CODE_ATTEMPTS = 5


def utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


# --- Words ---

TEXTS: dict[Lang, dict[str, str]] = {
    Lang.EN: {
        "weekly_subject": "Your weekly summary",
        "weekly_preheader": "How your net worth moved this week.",
        "weekly_mine": "Your accounts",
        "weekly_household": "Your household",
        "net_worth": "Net worth",
        "week_change": "This week",
        "month_change": "Since the start of the month",
        "moves": "Largest moves this week",
        "move_owner": "{account} ({owner})",
        "row": "{label}: {value}",
        "overspent_subject": "An envelope is overspent: {name}",
        "overspent_preheader": "This month's spending is over its target.",
        "overspent_body": "{name} is over its target this month.",
        "spent": "Spent this month",
        "target": "Target",
        "stale_subject": "{name} hasn't been valued for {threshold} days",
        "stale_preheader": "Record its current value to keep your net worth up to date.",
        "stale_body": "{name} was last valued on {date}, {days} days ago. Record its current value in Croesus "
                      "to keep your net worth up to date.",
        "test_subject": "Croesus notifications work",
        "test_preheader": "This is a test: nothing needs your attention.",
        "test_body": "Croesus e-mail notifications reach you at this address.",
        "footer": "You get this e-mail because you switched it on in Croesus. To stop it, switch it off in "
                  "Settings › Notifications.",
        "code_subject": "Your Croesus confirmation code",
        "code_preheader": "Confirm this address to get Croesus notifications.",
        "code_body": "Enter this code in Croesus, Settings › Notifications, to confirm this address: {code}. "
                     "It's valid for {minutes} minutes.",
        "code_footer": "Someone typed this address in Croesus's notification settings. If it wasn't you, "
                       "ignore this e-mail: nothing will be sent to you.",
    },
    Lang.FR: {
        "weekly_subject": "Votre résumé de la semaine",
        "weekly_preheader": "L'évolution de votre patrimoine net cette semaine.",
        "weekly_mine": "Vos comptes",
        "weekly_household": "Votre foyer",
        "net_worth": "Patrimoine net",
        "week_change": "Cette semaine",
        "month_change": "Depuis le début du mois",
        "moves": "Plus fortes variations de la semaine",
        "move_owner": "{account} ({owner})",
        "row": "{label} : {value}",
        "overspent_subject": "Une enveloppe est dépassée : {name}",
        "overspent_preheader": "Les dépenses du mois dépassent son objectif.",
        "overspent_body": "{name} dépasse son objectif ce mois-ci.",
        "spent": "Dépensé ce mois-ci",
        "target": "Objectif",
        "stale_subject": "{name} n'a pas été valorisé depuis {threshold} jours",
        "stale_preheader": "Saisissez sa valeur actuelle pour garder votre patrimoine à jour.",
        "stale_body": "{name} a été valorisé pour la dernière fois le {date}, il y a {days} jours. Saisissez sa "
                      "valeur actuelle dans Croesus pour garder votre patrimoine à jour.",
        "test_subject": "Les notifications Croesus fonctionnent",
        "test_preheader": "Ceci est un test : rien ne demande votre attention.",
        "test_body": "Les notifications par e-mail de Croesus vous parviennent à cette adresse.",
        "footer": "Vous recevez cet e-mail parce que vous l'avez activé dans Croesus. Pour l'arrêter, "
                  "désactivez-le dans Paramètres › Notifications.",
        "code_subject": "Votre code de confirmation Croesus",
        "code_preheader": "Confirmez cette adresse pour recevoir les notifications Croesus.",
        "code_body": "Saisissez ce code dans Croesus, Paramètres › Notifications, pour confirmer cette adresse : "
                     "{code}. Il est valable {minutes} minutes.",
        "code_footer": "Quelqu'un a saisi cette adresse dans les paramètres de notification de Croesus. Si ce "
                       "n'est pas vous, ignorez cet e-mail : rien ne vous sera envoyé.",
    },
}


def language_of(settings: NotificationSettings) -> Lang:
    try:
        return Lang(settings.email_language)
    except ValueError:
        return Lang.EN


# --- Content ---

type Rows = list[tuple[str, str]]


@dataclass(frozen=True)
class Content:
    """An e-mail before it's laid out: the subject and preheader never hold an amount (see
    `content`), the blocks below them may. A block is a paragraph or a table of rows."""

    lang: Lang
    subject: str
    preheader: str
    blocks: list[str | Rows]
    footer: str


def content(notification: Notification, lang: Lang) -> Content:
    words, formats, params = TEXTS[lang], Formats(lang), notification.params
    match notification.kind:
        case NotificationKind.WEEKLY_SUMMARY:
            currency = params["currency"]
            moves: Rows = [
                (
                    words["move_owner"].format(account=move["account_name"], owner=move["owner"])
                    if move["owner"] else move["account_name"],
                    formats.money(move["change"], currency, signed=True),
                )
                for move in params["moves"]
            ]
            blocks: list[str | Rows] = [
                words["weekly_household" if params["scope"] == "household" else "weekly_mine"],
                [
                    (words["net_worth"], formats.money(params["net_worth"], currency)),
                    (words["week_change"], formats.money(params["week_change"], currency, signed=True)),
                    (words["month_change"], formats.money(params["month_change"], currency, signed=True)),
                ],
            ]
            if moves:
                blocks += [words["moves"], moves]
            return Content(lang, words["weekly_subject"], words["weekly_preheader"], blocks, words["footer"])
        case NotificationKind.ENVELOPE_OVERSPENT:
            name, currency = params["envelope_name"], params["currency"]
            return Content(
                lang,
                words["overspent_subject"].format(name=name),
                words["overspent_preheader"],
                [
                    words["overspent_body"].format(name=name),
                    [(words["spent"], formats.money(params["spent"], currency)),
                     (words["target"], formats.money(params["target"], currency))],
                ],
                words["footer"],
            )
        case NotificationKind.STALE_VALUATION:
            name = params["account_name"]
            return Content(
                lang,
                words["stale_subject"].format(name=name, threshold=params["threshold"]),
                words["stale_preheader"],
                [words["stale_body"].format(name=name, date=formats.date(params["last_date"]), days=params["days"])],
                words["footer"],
            )
        case NotificationKind.TEST:
            return Content(lang, words["test_subject"], words["test_preheader"], [words["test_body"]], words["footer"])


def code_content(code: str, lang: Lang) -> Content:
    words = TEXTS[lang]
    minutes = int(CODE_VALID_FOR.total_seconds() // 60)
    return Content(lang, words["code_subject"], words["code_preheader"],
                   [words["code_body"].format(code=code, minutes=minutes)], words["code_footer"])


def plain_text(mail: Content) -> str:
    """The preheader first: it's what a mail client shows as the preview. A row is "label: value",
    with French's space before the colon."""
    row = TEXTS[mail.lang]["row"]
    lines = [mail.preheader, ""]
    for block in mail.blocks:
        if isinstance(block, str):
            lines += [block, ""]
        else:
            lines += [row.format(label=label, value=value) for label, value in block] + [""]
    return "\n".join([*lines, "--", mail.footer, ""])


def html_text(mail: Content) -> str:
    """Simple inline-styled HTML; every name is escaped. The preheader is hidden but read first.
    The look is set on a wrapper table's cell, not on <body>: many mail clients drop <body>'s styles."""
    esc = html.escape
    parts = [
        f'<!doctype html><html lang="{mail.lang.value}"><head><meta charset="utf-8">',
        f"<title>{esc(mail.subject)}</title></head>",
        '<body style="margin:0;padding:0">',
        '<div style="display:none;max-height:0;overflow:hidden;opacity:0">' + esc(mail.preheader) + "</div>",
        '<table role="presentation" width="100%" style="border-collapse:collapse"><tr>',
        '<td style="padding:24px;font-family:Arial,Helvetica,sans-serif;color:#1f2328;font-size:15px">',
        f'<h1 style="font-size:19px;margin:0 0 16px">{esc(mail.subject)}</h1>',
    ]
    for block in mail.blocks:
        if isinstance(block, str):
            parts.append(f'<p style="margin:0 0 12px">{esc(block)}</p>')
        else:
            rows = "".join(
                f'<tr><td style="padding:4px 16px 4px 0">{esc(label)}</td>'
                f'<td style="padding:4px 0;text-align:right;white-space:nowrap">{esc(value)}</td></tr>'
                for label, value in block
            )
            parts.append(f'<table role="presentation" style="border-collapse:collapse;margin:0 0 16px">{rows}</table>')
    parts.append(f'<p style="margin:24px 0 0;color:#656d76;font-size:12px">{esc(mail.footer)}</p>')
    parts.append("</td></tr></table></body></html>")
    return "".join(parts)


def message(mail: Content, sender: str, to: str) -> EmailMessage:
    msg = EmailMessage()
    msg["Subject"] = mail.subject
    msg["From"] = sender
    msg["To"] = to
    msg["Date"] = formatdate(localtime=True)
    msg["Message-ID"] = make_msgid(domain=parseaddr(sender)[1].rpartition("@")[2] or None)
    msg.set_content(plain_text(mail))
    msg.add_alternative(html_text(mail), subtype="html")
    return msg


# --- SMTP ---


def deliver(config: Settings, msg: EmailMessage) -> None:
    """Sends one message; raises when it didn't go out."""
    context = ssl.create_default_context()
    if config.smtp_security == "ssl":
        smtp = smtplib.SMTP_SSL(config.smtp_host, config.smtp_port, timeout=SMTP_TIMEOUT_SECONDS, context=context)
    else:
        smtp = smtplib.SMTP(config.smtp_host, config.smtp_port, timeout=SMTP_TIMEOUT_SECONDS)
    with smtp:
        if config.smtp_security == "starttls":
            smtp.starttls(context=context)
        if config.smtp_username:
            smtp.login(config.smtp_username, config.smtp_password or "")
        smtp.send_message(msg)


def confirmed_address(settings: NotificationSettings) -> str | None:
    return settings.email if settings.email and settings.email_confirmed_at else None


@dataclass(frozen=True)
class EmailSender:
    config: Settings
    channel: str = CHANNEL

    def available_for(self, db: Session, user: User) -> bool:
        return confirmed_address(settings_of(db, user.id)) is not None

    def send(self, db: Session, user: User, notification: Notification, headline: Headline) -> None:
        settings = settings_of(db, user.id)
        address = confirmed_address(settings)
        if address is None:
            raise LookupError("No confirmed address")
        deliver(self.config, message(content(notification, language_of(settings)), self.config.smtp_from,
                                     address))


# --- The address and its confirmation code ---


class TooSoon(Exception):
    """A code was sent less than CODE_RESEND_AFTER ago."""


class CodeNotSent(Exception):
    """The SMTP server refused the code's e-mail, or couldn't be reached."""


class CodeRefused(Exception):
    def __init__(self, reason: str) -> None:  # "no_code" | "expired" | "wrong_code" | "too_many_attempts"
        super().__init__(reason)
        self.reason = reason


def _clear_code(settings: NotificationSettings) -> None:
    settings.email_code_hash = None
    settings.email_code_expires_at = None
    settings.email_code_attempts = 0


def set_address(db: Session, config: Settings, user: User, address: str, lang: Lang) -> bool:
    """Saves the address and its language. A new address, or the same one not confirmed yet, gets a
    new code (TooSoon if one went out under a minute ago); the same confirmed one only changes
    language. Returns whether a code was sent. When the code can't be sent, nothing is saved
    (CodeNotSent)."""
    settings = settings_of(db, user.id)
    settings.email_language = lang.value
    if address == settings.email and settings.email_confirmed_at is not None:
        db.add(settings)
        db.commit()
        return False

    now = utcnow()
    if settings.email_code_expires_at is not None and now < settings.email_code_expires_at - CODE_VALID_FOR + CODE_RESEND_AFTER:
        db.rollback()
        raise TooSoon
    code = f"{secrets.randbelow(1_000_000):06d}"
    settings.email = address
    settings.email_confirmed_at = None
    settings.email_code_hash = hash_password(code)
    settings.email_code_expires_at = now + CODE_VALID_FOR
    settings.email_code_attempts = 0
    try:
        deliver(config, message(code_content(code, lang), config.smtp_from, address))
    except (smtplib.SMTPException, OSError) as error:
        db.rollback()
        logger.warning("Confirmation code for user %s couldn't be sent", user.id, exc_info=True)
        raise CodeNotSent from error
    db.add(settings)
    db.commit()
    return True


def confirm_address(db: Session, user: User, code: str) -> None:
    """Confirms the address with its code, or raises CodeRefused. A code expires, and it's wiped
    after CODE_ATTEMPTS wrong tries: a new one must be asked for."""
    settings = settings_of(db, user.id)
    if settings.email_code_hash is None or settings.email_code_expires_at is None:
        raise CodeRefused("no_code")
    if utcnow() >= settings.email_code_expires_at:
        _clear_code(settings)
        db.commit()
        raise CodeRefused("expired")
    if verify_password(code, settings.email_code_hash):
        settings.email_confirmed_at = utcnow()
        _clear_code(settings)
        db.commit()
        return
    settings.email_code_attempts += 1
    if settings.email_code_attempts >= CODE_ATTEMPTS:
        _clear_code(settings)
        db.commit()
        raise CodeRefused("too_many_attempts")
    db.commit()
    raise CodeRefused("wrong_code")


def remove_address(db: Session, user: User) -> None:
    settings = settings_of(db, user.id)
    settings.email = None
    settings.email_confirmed_at = None
    _clear_code(settings)
    if settings.id is not None:
        db.commit()
