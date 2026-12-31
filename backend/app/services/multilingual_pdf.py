"""Unicode-capable multilingual PDF generator using PyMuPDF Story + HarfBuzz shaping.

Supports English, Hindi (Devanagari with full matra/conjunct shaping), Hinglish /
Roman Hindi, mixed English/Hindi text, and the Indian Rupee symbol (₹).
Includes strict redaction of OTP codes, JWTs, Bearer tokens, credentials, and
internal diagnostic tags.
"""

from __future__ import annotations

import html as _html
import re
from datetime import datetime, timezone
from typing import Any, Iterable, Mapping

import pymupdf

_DEVANAGARI_FONT_STACK = (
    '"Nirmala UI", "Noto Sans Devanagari", "Kohinoor Devanagari", '
    '"Mangal", "Lohit Devanagari", "Segoe UI", sans-serif'
)

# Redaction patterns for sensitive values that must never appear in exported PDFs.
_BEARER_RE = re.compile(r"Bearer\s+[A-Za-z0-9\-_]+\.[A-Za-z0-9\-_]+\.[A-Za-z0-9\-_]+", re.IGNORECASE)
_JWT_RE = re.compile(r"\beyJ[A-Za-z0-9\-_]{10,}\.[A-Za-z0-9\-_]+\.[A-Za-z0-9\-_]+\b")
_DIAG_RE = re.compile(r"\[(Tool Call Result|BookingDiag|TranscriptDiag|NovaEventDiag|PerfDiag)[^\]]*\]", re.IGNORECASE)
_CRED_RE = re.compile(r"(?i)\b(password|passwd|api[_-]?key|secret|access[_-]?token|refresh[_-]?token)\s*[:=]\s*\S+")
_OTP_LABEL_NUM_RE = re.compile(
    r"(?i)\b(otp|one[\s-]?time[\s-]?password|verification\s*code|security\s*code|pin)\b"
    r"([^0-9\n]{0,30})\b(\d{4,8})\b"
)
_OTP_HI_LABEL_NUM_RE = re.compile(
    r"(ओटीपी|सत्यापन\s*कोड|वेरिफिकेशन\s*कोड)([^0-9\u0966-\u096F\n]{0,30})([0-9\u0966-\u096F]{4,8})"
)
_OTP_NUM_LABEL_RE = re.compile(
    r"(?i)\b(\d{4,8})\b([^\n]{0,20})\b(is\s+your\s+otp|is\s+your\s+verification\s+code|otp\s+code)\b"
)
_CTRL_CHARS_RE = re.compile(r"[\x00-\x08\x0B\x0C\x0E-\x1F\x7F]")


def sanitize_pdf_text(raw: Any) -> str:
    """Redact tokens, credentials, OTP codes, and diagnostics while preserving Unicode."""
    text = str(raw if raw is not None else "")
    text = _BEARER_RE.sub("[REDACTED]", text)
    text = _JWT_RE.sub("[REDACTED]", text)
    text = _DIAG_RE.sub("", text)
    text = _CRED_RE.sub(lambda m: f"{m.group(1)}=[REDACTED]", text)
    text = _OTP_LABEL_NUM_RE.sub(lambda m: f"{m.group(1)}{m.group(2)}[REDACTED]", text)
    text = _OTP_HI_LABEL_NUM_RE.sub(lambda m: f"{m.group(1)}{m.group(2)}[REDACTED]", text)
    text = _OTP_NUM_LABEL_RE.sub(lambda m: f"[REDACTED]{m.group(2)}{m.group(3)}", text)
    text = _CTRL_CHARS_RE.sub("", text)
    return text.strip()


def safe_filename_part(value: Any, fallback: str = "document") -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_-]", "_", str(value or "").strip())
    return cleaned[:80] if cleaned else fallback


def contains_devanagari(text: str) -> bool:
    return any("\u0900" <= ch <= "\u097F" for ch in (text or ""))


def _esc(val: Any) -> str:
    return _html.escape(sanitize_pdf_text(val), quote=True)


_MAX_ENTRIES = 500
_MAX_ENTRY_CHARS = 16_000
_MAX_TOTAL_CHARS = 500_000
_MAX_PDF_PAGES = 50


def _render_html_to_paginated_pdf(
    html_content: str,
    *,
    header_title: str,
    header_subtitle: str,
    header_status: str = "",
) -> bytes:
    """Render arbitrary Unicode HTML across A4 pages with PyMuPDF Story + HarfBuzz."""
    mediabox = pymupdf.paper_rect("a4")  # 595 x 842 pt
    margin_x = 40
    margin_bottom = 42
    first_page_top = 122
    cont_page_top = 54

    # Story is instantiated without an external archive/HTTP loader, preventing SSRF/external fetches.
    story = pymupdf.Story(html=html_content)
    buf = pymupdf.DocumentWriter
    import io

    out_stream = io.BytesIO()
    writer = buf(out_stream)

    page_num = 0
    more = 1
    while more:
        if page_num >= _MAX_PDF_PAGES:
            writer.close()
            raise ValueError(f"Document exceeds maximum allowed page limit ({_MAX_PDF_PAGES}).")
        page_num += 1
        top = first_page_top if page_num == 1 else cont_page_top
        where = pymupdf.Rect(margin_x, top, mediabox.width - margin_x, mediabox.height - margin_bottom)
        dev = writer.begin_page(mediabox)
        more, _ = story.place(where)
        story.draw(dev)
        writer.end_page()
    writer.close()

    # Overlay branded header & page footers cleanly on the produced PDF.
    doc = pymupdf.open(stream=out_stream.getvalue(), filetype="pdf")
    total_pages = len(doc)
    for idx, page in enumerate(doc, start=1):
        if idx == 1:
            page.draw_rect(pymupdf.Rect(0, 0, mediabox.width, 102), color=(0.06, 0.21, 0.33), fill=(0.06, 0.21, 0.33))
            page.insert_text((margin_x, 30), "BRAINMAGIC REAL ESTATE AI", fontsize=10, color=(0.75, 0.9, 1.0))
            page.insert_text((margin_x, 58), sanitize_pdf_text(header_title), fontsize=18, color=(1, 1, 1))
            meta_line = sanitize_pdf_text(header_subtitle)
            if header_status:
                meta_line = f"{meta_line}  |  {sanitize_pdf_text(header_status)}" if meta_line else sanitize_pdf_text(header_status)
            if meta_line:
                page.insert_text((margin_x, 82), meta_line, fontsize=9.5, color=(0.85, 0.95, 1.0))
        else:
            page.draw_rect(pymupdf.Rect(0, 0, mediabox.width, 38), color=(0.06, 0.21, 0.33), fill=(0.06, 0.21, 0.33))
            page.insert_text((margin_x, 24), f"BRAINMAGIC REAL ESTATE AI  -  {sanitize_pdf_text(header_title)}", fontsize=9, color=(0.85, 0.95, 1.0))

        # Footer divider + page number
        page.draw_line(
            pymupdf.Point(margin_x, mediabox.height - 30),
            pymupdf.Point(mediabox.width - margin_x, mediabox.height - 30),
            color=(0.82, 0.86, 0.91),
            width=0.6,
        )
        page.insert_text(
            (margin_x, mediabox.height - 17),
            "Confidential customer document - OTP codes and credentials redacted.",
            fontsize=7.5,
            color=(0.45, 0.50, 0.58),
        )
        page.insert_text(
            (mediabox.width - margin_x - 56, mediabox.height - 17),
            f"Page {idx} of {total_pages}",
            fontsize=8,
            color=(0.35, 0.41, 0.49),
        )

    pdf_bytes = doc.tobytes(deflate=True)
    doc.close()
    return pdf_bytes


def _property_summary_text(prop: Mapping[str, Any]) -> str:
    name = sanitize_pdf_text(
        prop.get("project_name") or prop.get("Project_Name") or prop.get("property_name") or "Property"
    )
    pid = sanitize_pdf_text(prop.get("project_id") or prop.get("Project_ID") or "")
    loc = ", ".join(
        part
        for part in [
            sanitize_pdf_text(prop.get("locality") or prop.get("Locality") or ""),
            sanitize_pdf_text(prop.get("city") or prop.get("City") or ""),
        ]
        if part
    )
    config = sanitize_pdf_text(
        prop.get("configuration") or prop.get("BHK_Options") or prop.get("configuration_type") or ""
    )
    price = sanitize_pdf_text(
        prop.get("indicative_demo_price_label")
        or prop.get("indicative_price_display")
        or prop.get("indicative_demo_price_range")
        or ""
    )
    facts = " | ".join(part for part in (pid, loc, config, price) if part)
    return f"{name} ({facts})" if facts else name


def build_conversation_pdf_bytes(
    *,
    entries: Iterable[Mapping[str, Any]],
    session_id: str | None = None,
    started_at: str | None = None,
    customer_name: str | None = None,
    customer_phone: str | None = None,
    customer_email: str | None = None,
) -> bytes:
    """Build a Unicode-safe, multi-page Conversation Transcript PDF using PyMuPDF Story."""
    raw_entries = list(entries or [])
    if len(raw_entries) > _MAX_ENTRIES:
        raise ValueError(f"Conversation exceeds maximum allowed entries ({_MAX_ENTRIES}).")
    messages = [
        e for e in raw_entries if isinstance(e, Mapping) and sanitize_pdf_text(e.get("text", ""))
    ]
    if not messages:
        raise ValueError("A non-empty conversation transcript is required.")
    total_chars = 0
    for entry in messages:
        entry_len = len(str(entry.get("text") or ""))
        if entry_len > _MAX_ENTRY_CHARS:
            raise ValueError(f"A transcript entry exceeds the maximum length ({_MAX_ENTRY_CHARS} characters).")
        total_chars += entry_len
    if total_chars > _MAX_TOTAL_CHARS:
        raise ValueError(f"Total transcript length exceeds maximum limit ({_MAX_TOTAL_CHARS} characters).")

    ts_label = sanitize_pdf_text(started_at) if started_at else datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    ref_label = sanitize_pdf_text(session_id or "Unavailable")
    name_label = sanitize_pdf_text(customer_name or "Valued Customer")
    phone_label = sanitize_pdf_text(customer_phone or "Not recorded")
    email_label = sanitize_pdf_text(customer_email or "Not recorded")

    msg_blocks: list[str] = []
    for entry in messages:
        body = _esc(entry.get("text", ""))
        if not body:
            continue
        role = str(entry.get("role") or "").lower()
        speaker = sanitize_pdf_text(entry.get("speaker") or ("Customer" if role == "user" else "Robot"))
        msg_ts = sanitize_pdf_text(entry.get("timestamp") or "")
        heading = f"{msg_ts} - {speaker}" if msg_ts else speaker
        role_color = "#0f3654" if role == "user" else "#0f766e"
        border_color = "#cbd5e1" if role == "user" else "#99f6e4"

        rich_html_parts: list[str] = []
        for part in entry.get("richParts") or []:
            if not isinstance(part, Mapping):
                continue
            kind = str(part.get("kind") or "")
            if kind == "catalogue":
                items: list[str] = []
                seen_ids: set[str] = set()
                for prop in part.get("properties") or []:
                    if not isinstance(prop, Mapping):
                        continue
                    pid = str(prop.get("project_id") or prop.get("Project_ID") or "").strip()
                    if pid and pid in seen_ids:
                        continue
                    if pid:
                        seen_ids.add(pid)
                    items.append(f'<li style="margin:2pt 0;">{_html.escape(_property_summary_text(prop))}</li>')
                if items:
                    rich_html_parts.append(
                        '<div class="rich-box"><div class="rich-title">Property recommendations discussed</div>'
                        f'<ul style="margin:3pt 0 0 14pt;padding:0;">{"".join(items)}</ul></div>'
                    )
            elif kind == "property" and isinstance(part.get("property"), Mapping):
                summary = _property_summary_text(part["property"])
                rich_html_parts.append(
                    '<div class="rich-box"><div class="rich-title">Property details discussed</div>'
                    f'<div>{_html.escape(summary)}</div></div>'
                )
            elif kind == "visitor_pass" and isinstance(part.get("booking"), Mapping):
                b = part["booking"]
                rich_html_parts.append(
                    '<div class="rich-box" style="border-left:3pt solid #0284c7;background:#f0f9ff;">'
                    '<div class="rich-title">Confirmed Appointment / Digital Visitor Pass</div>'
                    f'<div>Status: {_esc(b.get("booking_status") or b.get("status") or "Confirmed")}</div>'
                    f'<div>Visiting ID: {_esc(b.get("visiting_id") or "Unavailable")}</div>'
                    f'<div>Property: {_esc(b.get("property_name") or b.get("project_name") or "Unavailable")}</div>'
                    f'<div>Address: {_esc(b.get("property_address") or "Unavailable")}</div>'
                    f'<div>Appointment: {_esc(b.get("visit_date") or "Unavailable")} at {_esc(b.get("visit_time") or "Unavailable")}</div>'
                    f'<div>Advisor: {_esc(b.get("assigned_agent") or b.get("assigned_agent_name") or "Unavailable")}</div>'
                    '</div>'
                )

        body_html = body.replace("\n", "<br/>")
        msg_blocks.append(
            f'<div class="msg" style="border-left:3pt solid {border_color};">'
            f'<div class="speaker" style="color:{role_color};">{_html.escape(heading)}</div>'
            f'<div class="body">{body_html}</div>'
            f'{"".join(rich_html_parts)}'
            '</div>'
        )

    full_html = (
        "<!doctype html><html><head><meta charset='utf-8'><style>"
        f"body {{ font-family: {_DEVANAGARI_FONT_STACK}; font-size: 9.8pt; color: #0f172a; line-height: 1.5; margin: 0; }}"
        ".meta-card { background: #f8fafc; border: 1pt solid #e2e8f0; padding: 9pt 11pt; margin-bottom: 12pt; }"
        ".meta-row { font-size: 8.8pt; color: #334155; margin: 2pt 0; }"
        "h2 { font-size: 11.5pt; color: #0f3654; margin: 6pt 0 8pt; border-bottom: 1pt solid #e2e8f0; padding-bottom: 3pt; }"
        ".msg { padding: 4pt 0 4pt 9pt; margin-bottom: 9pt; }"
        ".speaker { font-size: 9.2pt; font-weight: bold; margin-bottom: 2pt; }"
        ".body { font-size: 9.6pt; color: #0f172a; word-wrap: break-word; }"
        ".rich-box { background: #f8fafc; border: 1pt solid #e2e8f0; padding: 6pt 8pt; margin-top: 5pt; font-size: 8.7pt; color: #1e293b; }"
        ".rich-title { font-weight: bold; color: #0f3654; margin-bottom: 2pt; }"
        "</style></head><body>"
        '<div class="meta-card">'
        f'<div class="meta-row"><strong>Conversation Reference:</strong> {_html.escape(ref_label)}</div>'
        f'<div class="meta-row"><strong>Date &amp; Time:</strong> {_html.escape(ts_label)}</div>'
        f'<div class="meta-row"><strong>Customer:</strong> {_html.escape(name_label)}</div>'
        f'<div class="meta-row"><strong>Mobile:</strong> {_html.escape(phone_label)}</div>'
        f'<div class="meta-row"><strong>Email:</strong> {_html.escape(email_label)}</div>'
        "</div>"
        "<h2>Complete Conversation Transcript</h2>"
        f"{''.join(msg_blocks)}"
        "</body></html>"
    )

    return _render_html_to_paginated_pdf(
        full_html,
        header_title="Real Estate Voice Conversation",
        header_subtitle=f"Ref: {ref_label}",
    )


def build_unicode_site_visit_pdf_bytes(booking: Mapping[str, Any]) -> bytes:
    """Build a Unicode-safe Appointment / Site Visit Confirmation PDF using PyMuPDF Story."""
    visiting_id = sanitize_pdf_text(booking.get("visiting_id") or "") or "Not recorded"
    status = sanitize_pdf_text(booking.get("booking_status") or booking.get("status") or "confirmed").upper()
    prop_name = sanitize_pdf_text(booking.get("property_name") or booking.get("project_name") or "Not recorded")
    prop_addr = sanitize_pdf_text(booking.get("property_address") or booking.get("city") or "Not recorded")
    city = sanitize_pdf_text(booking.get("city") or "Not recorded")
    visitor = sanitize_pdf_text(booking.get("customer_name") or "Valued Customer")
    phone = sanitize_pdf_text(booking.get("contact_number") or "Not recorded")
    email = sanitize_pdf_text(booking.get("customer_email") or booking.get("email") or "Not recorded")
    vdate = sanitize_pdf_text(booking.get("visit_date") or "Not recorded")
    vtime = sanitize_pdf_text(booking.get("visit_time") or "Not recorded")
    advisor = sanitize_pdf_text(booking.get("assigned_agent") or booking.get("assigned_agent_name") or "Not assigned")
    appt_type = sanitize_pdf_text(booking.get("appointment_type") or "Property Site Visit")
    notes = sanitize_pdf_text(booking.get("customer_notes") or "")

    fields = [
        ("PROPERTY", prop_name),
        ("PROPERTY ADDRESS", prop_addr),
        ("CITY", city),
        ("VISITOR NAME", visitor),
        ("PHONE NUMBER", phone),
        ("EMAIL", email),
        ("VISIT DATE", vdate),
        ("TIME SLOT (IST)", vtime),
        ("ASSIGNED ADVISOR", advisor),
        ("APPOINTMENT TYPE", appt_type),
        ("BOOKING STATUS", status),
    ]
    if notes:
        fields.append(("NOTES", notes))

    rows_html = "".join(
        '<div class="field">'
        f'<div class="label">{_html.escape(label)}</div>'
        f'<div class="value">{_html.escape(val)}</div>'
        "</div>"
        for label, val in fields
    )

    full_html = (
        "<!doctype html><html><head><meta charset='utf-8'><style>"
        f"body {{ font-family: {_DEVANAGARI_FONT_STACK}; color: #0f172a; line-height: 1.45; margin: 0; }}"
        ".id-card { background: #eff6ff; border: 1pt solid #bfdbfe; padding: 8pt 12pt; margin-bottom: 10pt; }"
        ".id-label { font-size: 7.5pt; font-weight: bold; color: #1d4ed8; letter-spacing: 0.4pt; }"
        ".id-val { font-size: 14.5pt; font-weight: bold; color: #0f172a; margin-top: 1pt; }"
        ".field { background: #f8fafc; border: 1pt solid #e2e8f0; padding: 4.5pt 9pt; margin-bottom: 4.5pt; }"
        ".label { font-size: 7.2pt; font-weight: bold; color: #64748b; }"
        ".value { font-size: 9.8pt; color: #0f172a; margin-top: 1pt; word-wrap: break-word; }"
        ".note { font-size: 8pt; color: #64748b; margin-top: 8pt; }"
        "</style></head><body>"
        '<div class="id-card">'
        '<div class="id-label">VISITING ID</div>'
        f'<div class="id-val">{_html.escape(visiting_id)}</div>'
        "</div>"
        f"{rows_html}"
        '<div class="note">Keep this Visiting ID for site visit reference. Verified digital appointment pass. '
        "Development demo appointment - not a real-world admission pass.</div>"
        "</body></html>"
    )

    return _render_html_to_paginated_pdf(
        full_html,
        header_title="DIGITAL VISITOR PASS",
        header_subtitle=f"Visiting ID: {visiting_id}",
        header_status=f"Status: {status}",
    )
