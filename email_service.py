"""Branded email rendering and configurable SMTP/local-capture transports."""

from __future__ import annotations

import html
import os
import re
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formataddr, parseaddr
from pathlib import Path
from urllib.parse import urlencode, urlsplit


PRODUCT_LABELS = {
    "vehicle": "Wren Electric Vehicle",
    "shock_absorber": "Regenerative Shock Absorber",
    "both": "Both WREN products",
}
CATEGORY_LABELS = {
    "electric_vehicle": "Electric vehicle enquiry",
    "regenerative_shock_absorber": "Regenerative shock absorber enquiry",
    "business_partnership": "Business partnership",
    "manufacturer_collaboration": "Automotive manufacturer collaboration",
    "research_development": "Research and development",
    "dealership_distribution": "Dealership and distribution interest",
    "general": "General enquiry",
}


def _escape(value):
    return html.escape(str(value or ""), quote=True)


def _format_date(value):
    return str(value or "").replace("T", " ").replace("Z", " UTC")


def _site_url(value):
    value = (value or "").strip().rstrip("/")
    if not value:
        return ""
    try:
        parsed = urlsplit(value)
        if (
            parsed.scheme not in {"http", "https"}
            or not parsed.hostname
            or parsed.username
            or parsed.password
            or parsed.query
            or parsed.fragment
        ):
            return ""
    except ValueError:
        return ""
    if (
        os.environ.get("APP_ENV", "development").lower() == "production"
        and parsed.scheme != "https"
    ):
        return ""
    return value


def _brand_template(title, intro, rows, footer, action=None, footer_link=None):
    rows_html = "".join(
        (
            '<tr><td style="padding:14px 0;border-top:1px solid #3a4140;'
            'color:#aeb5af;font-size:12px;letter-spacing:.08em;'
            'text-transform:uppercase;overflow-wrap:anywhere">'
            + _escape(label)
            + '</td><td align="right" style="padding:14px 0;border-top:1px solid #3a4140;'
            'color:#f5f3ed;font-size:14px;font-weight:600;'
            'overflow-wrap:anywhere;word-break:break-word">'
            + _escape(value)
            + "</td></tr>"
        )
        for label, value in rows
    )
    action_html = ""
    if action:
        action_html = (
            '<p style="margin:28px 0 0"><a href="'
            + _escape(action[1])
            + '" style="display:inline-block;padding:13px 18px;background:#c8f36b;'
            'color:#202526;text-decoration:none;font-size:13px;font-weight:700">'
            + _escape(action[0])
            + "</a></p>"
        )
    footer_link_html = ""
    if footer_link:
        footer_link_html = (
            '<p style="margin:12px 0 0"><a href="'
            + _escape(footer_link[1])
            + '" style="color:#c8f36b;font-size:12px">'
            + _escape(footer_link[0])
            + "</a></p>"
        )
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        "<title>"
        + _escape(title)
        + '</title></head><body style="margin:0;background:#151819;color:#f5f3ed;'
        'font-family:Arial,Helvetica,sans-serif;-webkit-font-smoothing:antialiased">'
        '<table role="presentation" width="100%" cellspacing="0" cellpadding="0" '
        'style="background:#151819"><tr><td align="center" style="padding:32px 14px">'
        '<table role="presentation" width="100%" cellspacing="0" cellpadding="0" '
        'style="max-width:600px;background:#202526;border:1px solid #3a4140">'
        '<tr><td style="padding:28px 30px;border-bottom:1px solid #3a4140">'
        '<div style="color:#f5f3ed;font-size:16px;font-weight:800;letter-spacing:.16em">'
        "WREN <span style=\"color:#c8f36b\">ELECTRIC</span></div>"
        '<div style="margin-top:5px;color:#aeb5af;font-size:10px;letter-spacing:.13em">'
        "ELECTRIC MOBILITY</div></td></tr>"
        '<tr><td style="padding:38px 30px 34px">'
        '<p style="margin:0 0 12px;color:#c8f36b;font-size:11px;letter-spacing:.14em;'
        'text-transform:uppercase">WREN ELECTRIC</p>'
        '<h1 style="margin:0;color:#f5f3ed;font-size:26px;line-height:1.25;'
        'font-weight:600">'
        + _escape(title)
        + '</h1><p style="margin:18px 0 26px;color:#d0d2cc;font-size:15px;'
        'line-height:1.7">'
        + _escape(intro)
        + '</p><table role="presentation" width="100%" cellspacing="0" cellpadding="0" '
        'style="width:100%;table-layout:fixed">'
        + rows_html
        + "</table>"
        + action_html
        + '<p style="margin:28px 0 0;color:#aeb5af;font-size:13px;line-height:1.7">'
        + _escape(footer)
        + "</p>"
        + footer_link_html
        + '</td></tr><tr><td style="padding:20px 30px;border-top:1px solid #3a4140;'
        'color:#929a95;font-size:11px;line-height:1.7">'
        "WREN Electric<br>This is an operational message related to your request."
        "</td></tr></table></td></tr></table></body></html>"
    )


def render_email(event, context, public_site_url=""):
    """Return subject, HTML and plain text without exposing message contents."""
    event_type = event["event_type"]
    base_url = _site_url(public_site_url)
    if os.environ.get("APP_ENV", "development").lower() == "production" and not base_url:
        raise ValueError("A verified HTTPS PUBLIC_SITE_URL is required for email links.")
    dashboard_url = f"{base_url}/admin" if base_url else "/admin"
    reference = event["reference"]

    if event_type == "waitlist_confirmation":
        product = PRODUCT_LABELS.get(context["product_interest"], "WREN Electric")
        privacy_url = f"{base_url}/privacy-policy.html" if base_url else "/privacy-policy.html"
        updates_consent = bool(context.get("updates_consent"))
        unsubscribe_url = ""
        if updates_consent:
            unsubscribe_query = urlencode(
                {"record": event["entity_id"], "token": context["unsubscribe_token"]}
            )
            unsubscribe_url = (
                f"{base_url}/unsubscribe?{unsubscribe_query}"
                if base_url
                else f"/unsubscribe?{unsubscribe_query}"
            )
        subject = "You're on the list — Welcome to WREN Electric."
        name = " ".join(context["full_name"].split())
        intro = f"Hello {name}, your waitlist registration has been received."
        rows = [
            ("Product interest", product),
            ("Registration reference", reference),
            ("Registered", _format_date(event["created_at"])),
        ]
        footer = (
            "We will share relevant product updates with you. You may opt out of "
            "optional updates at any time using the link below."
            if updates_consent
            else "Your registration is confirmed. Optional product updates are switched off."
        )
        html_body = _brand_template(
            "You're on the list.",
            intro,
            rows,
            footer,
            ("Manage product updates", unsubscribe_url) if unsubscribe_url else None,
            ("Privacy policy", privacy_url),
        )
        unsubscribe_text = (
            f"Manage product updates: {unsubscribe_url}\n\n"
            if unsubscribe_url
            else ""
        )
        text_body = (
            f"WREN ELECTRIC\n\n{intro}\n\n"
            f"Product interest: {product}\nRegistration reference: {reference}\n"
            f"Registered: {_format_date(event['created_at'])}\n\n{footer}\n"
            f"{unsubscribe_text}"
            f"Privacy policy: {privacy_url}\n\n"
            "WREN Electric. This is an operational message related to your request."
        )
        return subject, html_body, text_body

    if event_type == "enquiry_confirmation":
        product = PRODUCT_LABELS.get(context["product_interest"], "WREN Electric")
        category = CATEGORY_LABELS.get(context["category"], "General enquiry")
        privacy_url = f"{base_url}/privacy-policy.html" if base_url else "/privacy-policy.html"
        name = " ".join(context["full_name"].split())
        intro = f"Hello {name}, your enquiry has been received."
        rows = [
            ("Reference", reference),
            ("Product", product),
            ("Category", category),
            ("Submitted", _format_date(event["created_at"])),
        ]
        footer = "Thank you for contacting WREN Electric. This message confirms receipt of your enquiry."
        return (
            "Your WREN Electric enquiry has been received",
            _brand_template(
                "Enquiry received.",
                intro,
                rows,
                footer,
                footer_link=("Privacy policy", privacy_url),
            ),
            f"WREN ELECTRIC\n\n{intro}\n\n"
            f"Reference: {reference}\nProduct: {product}\nCategory: {category}\n"
            f"Submitted: {_format_date(event['created_at'])}\n\n{footer}\n"
            f"Privacy policy: {privacy_url}\n",
        )

    category = (
        "Waitlist registration"
        if event_type == "admin_waitlist_notification"
        else CATEGORY_LABELS.get(event["category"], "Product enquiry")
    )
    subject = f"New WREN lead · {category} · {reference}"
    intro = "A new lead was stored in the WREN database."
    rows = [("Reference", reference), ("Category", category)]
    footer = "Sign in to the private WREN administration dashboard to review this record."
    return (
        subject,
        _brand_template(
            "New lead received.",
            intro,
            rows,
            footer,
            ("Open administration", dashboard_url),
        ),
        f"WREN ADMINISTRATION\n\n{intro}\n\n"
        f"Reference: {reference}\nCategory: {category}\n\n"
        f"{footer}\n{dashboard_url}\n",
    )


def build_message(sender, recipient, event_id, subject, html_body, text_body):
    message = EmailMessage()
    message["From"] = sender
    message["To"] = recipient
    message["Subject"] = subject
    message["X-Wren-Event-ID"] = event_id
    message.set_content(text_body)
    message.add_alternative(html_body, subtype="html")
    return message


def _valid_address(value):
    if not isinstance(value, str) or "\r" in value or "\n" in value:
        return False
    _display, address = parseaddr(value)
    pattern = (
        r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@"
        r"(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+"
        r"[A-Za-z]{2,63}$"
    )
    return bool(
        address
        and len(address) <= 254
        and re.fullmatch(pattern, address)
        and not address.rsplit("@", 1)[0].startswith(".")
        and not address.rsplit("@", 1)[0].endswith(".")
        and ".." not in address.rsplit("@", 1)[0]
    )


def _sender_header(value):
    if not _valid_address(value):
        raise ValueError("A valid EMAIL_FROM address is required.")
    display, address = parseaddr(value)
    return formataddr((display or "WREN Electric", address))


def deliver(message, event_id, provider, settings):
    """Deliver through SMTP or capture a private, non-sending local .eml file."""
    if provider == "test":
        preview_dir = Path(settings["preview_dir"])
        preview_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        if preview_dir.parent.is_symlink() or preview_dir.is_symlink():
            raise OSError("Local email preview path must not be a symbolic link.")
        os.chmod(preview_dir, 0o700)
        preview_path = preview_dir / f"{event_id}.eml"
        flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC
        flags |= getattr(os, "O_NOFOLLOW", 0)
        descriptor = os.open(preview_path, flags, 0o600)
        with os.fdopen(descriptor, "wb") as preview:
            preview.write(message.as_bytes())
        os.chmod(preview_path, 0o600)
        return "captured"

    if provider != "smtp":
        raise ValueError("Unsupported email provider.")
    host = settings.get("smtp_host", "")
    port = settings.get("smtp_port", 0)
    if not host or not port:
        raise ValueError("SMTP host and port are not configured.")
    timeout = settings.get("timeout", 10)
    username = settings.get("smtp_user", "")
    password = settings.get("smtp_password", "")
    use_ssl = settings.get("smtp_ssl", False)
    use_starttls = settings.get("smtp_starttls", True)
    if use_ssl:
        with smtplib.SMTP_SSL(
            host, port, timeout=timeout, context=ssl.create_default_context()
        ) as client:
            if username:
                client.login(username, password)
            client.send_message(message)
    else:
        with smtplib.SMTP(host, port, timeout=timeout) as client:
            client.ehlo()
            if use_starttls:
                client.starttls(context=ssl.create_default_context())
                client.ehlo()
            if username:
                client.login(username, password)
            client.send_message(message)
    return "sent"


def configured_sender(provider="smtp"):
    sender = os.environ.get("EMAIL_FROM", "").strip()
    if (
        not sender
        and provider == "test"
        and os.environ.get("APP_ENV", "development").lower() != "production"
    ):
        sender = "WREN Electric <mailbox@example.test>"
    return _sender_header(sender)
