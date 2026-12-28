"""A single-use verification code bound to one frozen booking and one voice connection.
No readable code is stored or returned. Only the mail transport sees it.
"""
import hashlib, hmac, json, os, re, secrets, threading, time, uuid
from collections import OrderedDict
from dataclasses import dataclass
from app.core.config import settings
from app.services.otp_delivery import load_otp_environment, _send_branded_email, OTPDeliveryError
from app.services.branded_email import otp_email_html, booking_email_html

TTL_SECONDS = 300
MAX_ATTEMPTS = 5
_LOCK = threading.Lock()
_WINDOWS = OrderedDict()

_SPOKEN_OTP_DIGITS = {
    "0": "0", "०": "0", "zero": "0", "oh": "0", "शून्य": "0", "जीरो": "0", "सिफर": "0", "shunya": "0",
    "1": "1", "१": "1", "one": "1", "एक": "1", "ek": "1",
    "2": "2", "२": "2", "two": "2", "दो": "2", "do": "2",
    "3": "3", "३": "3", "three": "3", "तीन": "3", "teen": "3",
    "4": "4", "४": "4", "four": "4", "चार": "4", "chaar": "4", "char": "4",
    "5": "5", "५": "5", "five": "5", "पांच": "5", "पाँच": "5", "paanch": "5", "panch": "5",
    "6": "6", "६": "6", "six": "6", "छह": "6", "छः": "6", "chhah": "6", "che": "6", "chhe": "6",
    "7": "7", "७": "7", "seven": "7", "सात": "7", "saat": "7", "sat": "7",
    "8": "8", "८": "8", "eight": "8", "आठ": "8", "aath": "8", "ath": "8",
    "9": "9", "९": "9", "nine": "9", "नौ": "9", "nau": "9",
}


def normalize_spoken_otp_digits(text: str) -> str:
    """Convert spoken English, Hindi (Devanagari), or Hinglish OTP digits to ASCII digits."""
    raw = str(text or "").strip().lower()
    raw = raw.translate(str.maketrans("०१२३४५६७८९", "0123456789"))
    # Handle contiguous ASCII/Devanagari digit strings first
    compact = re.sub(r"[\s\-,\.।]+", "", raw)
    if re.fullmatch(r"[0-9]{6}", compact):
        return compact
    tokens = re.split(r"[\s\-,\.।]+", raw)
    digits = []
    for tok in tokens:
        if tok in _SPOKEN_OTP_DIGITS:
            digits.append(_SPOKEN_OTP_DIGITS[tok])
        elif tok.isdigit():
            digits.extend(list(tok))
    return "".join(digits)

def limit_public_request(key, limit, window):
    # Bounded in-process protection; production reverse proxy should also rate-limit public routes.
    now = time.monotonic()
    key = hashlib.sha256(key.encode()).hexdigest()
    with _LOCK:
        old = [x for x in _WINDOWS.get(key, []) if now-x < window]
        if len(old) >= limit:
            return False
        if key not in _WINDOWS and len(_WINDOWS) >= 20000:
            return False  # fail closed, not evict active protection
        _WINDOWS[key] = old+[now]
        _WINDOWS.move_to_end(key)
        for k in list(_WINDOWS)[:64]:
            if now-_WINDOWS[k][-1] > 3600:
                del _WINDOWS[k]
        return True

def _secret():
    load_otp_environment()
    secret = os.getenv("OTP_HMAC_SECRET", "")
    if len(secret) < 32 or secret.lower().startswith("change_me"):
        raise OTPDeliveryError("Booking verification is not configured.")
    if os.getenv("MOCK_OTP_DELIVERY", "").lower() in ("true","1","yes"):
        raise OTPDeliveryError("Real booking verification requires real email delivery.")
    if settings.ENVIRONMENT.lower() != "production" and not settings.OTP_REAL_EMAIL_ENABLED:
        raise OTPDeliveryError("Real booking verification is disabled.")
    return secret.encode()

@dataclass
class BookingChallenge:
    id: str
    customer_id: str
    session_id: str
    turn_id: str
    arguments: dict
    email: str
    digest: str
    expires_at: float
    attempts: int = 0
    used: bool = False
    verified: bool = False

    def _digest(self, code, key):
        payload=json.dumps([self.id,self.customer_id,self.session_id,self.turn_id,self.email,self.arguments,code],sort_keys=True,default=str,separators=(",",":"))
        return hmac.new(key,payload.encode(),hashlib.sha256).hexdigest()

    def verify(self, challenge_id, code, customer_id, session_id):
        if self.used or self.id != challenge_id or self.customer_id != str(customer_id) or self.session_id != session_id:
            return "invalid"
        if time.monotonic() >= self.expires_at:
            self.used=True
            return "expired"
        self.attempts+=1
        if re.fullmatch(r"[0-9]{6}",code) and hmac.compare_digest(self.digest,self._digest(code,_secret())):
            self.used=True
            self.verified=True
            return "verified"
        if self.attempts >= MAX_ATTEMPTS:
            self.used=True
            return "locked"
        return "invalid"

def issue_challenge(customer_id, name, email, session_id, turn_id, arguments):
    key=_secret()
    email=email.strip().lower()
    if not limit_public_request("booking:email:"+email,3,900) or not limit_public_request("booking:global",100,60):
        raise OTPDeliveryError("Too many booking code requests. Please try again later.")
    code=f"{secrets.randbelow(1_000_000):06d}"
    challenge=BookingChallenge(str(uuid.uuid4()),str(customer_id),session_id,turn_id,dict(arguments),email,"",time.monotonic()+TTL_SECONDS)
    challenge.digest=challenge._digest(code,key)
    _send_branded_email(email,"Verify Your Site Visit | Brainmagic Real Estate AI",f"Your site visit verification code is {code}. Valid for 5 minutes. Your visit is not yet confirmed.",otp_email_html(code,minutes=5,customer_name=name,booking=arguments))
    return challenge

def build_site_visit_pdf_bytes(booking: dict) -> bytes:
    """Build a standalone, verification-code-free Site Visit Confirmation PDF using PyMuPDF.

    Uses PyMuPDF's HarfBuzz-backed HTML box renderer when Devanagari/non-ASCII text is present
    so Hindi matras, conjuncts, and mixed English/Hindi text shape properly, while preserving
    the exact existing English-only layout for pure ASCII bookings.
    """
    import html as _html
    import pymupdf

    visiting_id = str(booking.get("visiting_id") or "")
    status = str(booking.get("booking_status") or booking.get("status") or "confirmed").upper()
    prop_name = str(booking.get("property_name") or booking.get("project_name") or "Not recorded")
    prop_addr = str(booking.get("property_address") or booking.get("city") or "Not recorded")
    city = str(booking.get("city") or "Not recorded")
    visitor = str(booking.get("customer_name") or "Valued Customer")
    vdate = str(booking.get("visit_date") or "Not recorded")
    vtime = str(booking.get("visit_time") or "Not recorded")
    advisor = str(booking.get("assigned_agent") or booking.get("assigned_agent_name") or "").strip()

    lines = [
        ("VISITING ID", visiting_id or "Not recorded"),
        ("PROPERTY", prop_name),
        ("ADDRESS", prop_addr),
        ("CITY", city),
        ("VISITOR NAME", visitor),
        ("APPOINTMENT DATE", vdate),
        ("CONFIRMED TIME SLOT (IST)", vtime),
    ]
    if advisor:
        lines.append(("ASSIGNED ADVISOR", advisor))

    has_devanagari = any(
        any("\u0900" <= ch <= "\u097f" for ch in val)
        for _, val in lines
    ) or any("\u0900" <= ch <= "\u097f" for ch in status)

    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.draw_rect(pymupdf.Rect(0, 0, 595, 110), color=(0.06, 0.21, 0.33), fill=(0.06, 0.21, 0.33))
    page.insert_text((40, 38), "BRAINMAGIC REAL ESTATE AI", fontsize=12, color=(0.75, 0.9, 1.0))
    page.insert_text((40, 68), "SITE VISIT CONFIRMATION PASS", fontsize=20, color=(1, 1, 1))
    page.insert_text((40, 92), f"Status: {status}" if not has_devanagari else "Status: CONFIRMED", fontsize=11, color=(0.85, 0.95, 1.0))

    if has_devanagari:
        rows_html = "".join(
            f'<div style="margin-bottom:14pt;">'
            f'<div style="font-size:8.5pt;color:#64748b;font-weight:bold;">{_html.escape(label)}</div>'
            f'<div style="font-size:12pt;color:#0f172a;margin-top:2pt;">{_html.escape(val)}</div>'
            f'</div>'
            for label, val in lines
        )
        body_html = (
            '<!doctype html><html><head><meta charset="utf-8">'
            '<style>body{font-family:"Nirmala UI","Noto Sans Devanagari","Kohinoor Devanagari","Mangal",sans-serif;'
            'margin:0;padding:0;line-height:1.5;}</style></head><body>'
            f'{rows_html}'
            '<div style="margin-top:20pt;font-size:9pt;color:#738094;">'
            'Keep this Visiting ID for site visit reference. Verified digital appointment pass.</div>'
            '</body></html>'
        )
        page.insert_htmlbox(pymupdf.Rect(40, 132, 555, 800), body_html)
    else:
        y = 145
        for label, val in lines:
            page.insert_text((40, y), label, fontsize=9, color=(0.39, 0.45, 0.55))
            page.insert_text((40, y + 16), val, fontsize=12, color=(0.06, 0.09, 0.16))
            y += 42

        page.insert_text(
            (40, min(790, y + 20)),
            "Keep this Visiting ID for site visit reference. Verified digital appointment pass.",
            fontsize=9,
            color=(0.45, 0.5, 0.58),
        )
    pdf_bytes = doc.tobytes()
    doc.close()
    return pdf_bytes


def send_booking_confirmation(email, booking):
    # Accept only a real persisted booking result. SMTP success = accepted by server, not inbox delivery.
    if not booking.get("saved") or not booking.get("booking_confirmed") or not booking.get("visiting_id"):
        raise ValueError("Booking is not confirmed.")
    import inspect
    visiting_id = str(booking["visiting_id"])
    _secret()
    plain=(f"Site visit confirmed. Visiting ID: {visiting_id}\n"
        f"Visitor: {booking.get('customer_name','')}\nProperty: {booking.get('property_name','')}\n"
        f"Address: {booking.get('property_address') or booking.get('city') or 'Unavailable'}\n"
        f"Date: {booking.get('visit_date','')}\nTime (IST): {booking.get('visit_time','')}")
    pdf_bytes = build_site_visit_pdf_bytes(booking)
    safe_id = re.sub(r"[^a-zA-Z0-9_-]", "_", visiting_id)
    sig = inspect.signature(_send_branded_email)
    if "attachments" in sig.parameters or any(p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values()):
        _send_branded_email(
            email,
            "Site Visit Confirmed | Brainmagic Real Estate AI",
            plain,
            booking_email_html(booking),
            attachments=[(f"Visitor_Pass_{safe_id}.pdf", pdf_bytes, "application", "pdf")],
        )
    else:
        _send_branded_email(email, "Site Visit Confirmed | Brainmagic Real Estate AI", plain, booking_email_html(booking))
    return True
