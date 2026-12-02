"""Shared embedded DocsBee branding for payment emails and browser previews."""
import base64
from pathlib import Path
from html import escape

LOGO_CID = "docsbee-logo"
LOGO_BYTES = (Path(__file__).resolve().parent / "assets" / "docsbee-logo.png").read_bytes()
LOGO_BASE64 = base64.b64encode(LOGO_BYTES).decode("ascii")
LOGO_DATA_URI = "data:image/png;base64," + LOGO_BASE64


def logo_header():
    return f'<div style="background:#ffffff;color:#19263d;padding:16px 20px;border-bottom:1px solid #e1e7ef"><img src="{LOGO_DATA_URI}" alt="DocsBee logo" width="42" height="42" style="vertical-align:middle;margin-right:10px"><strong style="font-size:20px;vertical-align:middle">DocsBee</strong></div>'


def delivery_html(text, html=None):
    if html is None:
        paragraphs = "".join("<p>" + escape(p).replace("\n", "<br>") + "</p>" for p in text.split("\n\n"))
        html = '<!doctype html><html lang="en"><body style="background:#f5f7fb;font-family:Arial,sans-serif;color:#19263d"><div style="max-width:560px;background:white;margin:24px auto;border:1px solid #e1e7ef;border-radius:10px">' + logo_header() + '<div style="padding:24px;line-height:1.6">' + paragraphs + '</div></div></body></html>'
    return html.replace(LOGO_DATA_URI, "cid:" + LOGO_CID)
