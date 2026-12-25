import re
from html import escape

URL_PATTERN = re.compile(r"^https?://\S+$")
BUTTON_LABEL = "Open"
BRAND = "Expense Tracker"

PAGE_STYLE = "margin:0;padding:32px 16px;background:#0b0e17;font-family:Inter,'Segoe UI',Roboto,Arial,sans-serif;"
CARD_STYLE = "max-width:520px;margin:0 auto;background:#121a2e;border:1px solid #232c47;border-radius:20px;padding:36px 32px;"
BRAND_STYLE = "margin:0 0 24px;font-size:13px;font-weight:600;letter-spacing:.08em;text-transform:uppercase;color:#6ea8ff;"
TITLE_STYLE = "margin:0 0 16px;font-size:24px;line-height:1.3;font-weight:700;color:#f4f6fb;"
TEXT_STYLE = "margin:0 0 16px;font-size:15px;line-height:1.6;color:#b4bccf;"
BUTTON_STYLE = "display:inline-block;padding:13px 28px;border-radius:12px;background:#6ea8ff;color:#0b1220;font-size:15px;font-weight:600;text-decoration:none;"
LINK_STYLE = "margin:8px 0 0;font-size:12px;line-height:1.5;color:#6f7a96;word-break:break-all;"
FOOTER_STYLE = "max-width:520px;margin:20px auto 0;text-align:center;font-size:12px;color:#6f7a96;"


def _paragraph(text: str) -> str:
    return f'<p style="{TEXT_STYLE}">{escape(text).replace(chr(10), "<br>")}</p>'


def _action(url: str) -> str:
    safe = escape(url, quote=True)
    return (
        f'<p style="margin:24px 0 8px;"><a href="{safe}" style="{BUTTON_STYLE}">{BUTTON_LABEL}</a></p>'
        f'<p style="{LINK_STYLE}">{safe}</p>'
    )


def _block(text: str) -> str:
    return _action(text) if URL_PATTERN.match(text) else _paragraph(text)


def render_html(subject: str, body: str) -> str:
    blocks = "".join(_block(part.strip()) for part in body.split("\n\n") if part.strip())
    return (
        '<!doctype html><html><body style="margin:0;background:#0b0e17;">'
        f'<div style="{PAGE_STYLE}"><div style="{CARD_STYLE}">'
        f'<p style="{BRAND_STYLE}">{BRAND}</p>'
        f'<h1 style="{TITLE_STYLE}">{escape(subject)}</h1>{blocks}</div>'
        f'<p style="{FOOTER_STYLE}">{BRAND}</p></div></body></html>'
    )
