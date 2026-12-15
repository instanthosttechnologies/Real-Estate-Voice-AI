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

def send_booking_confirmation(email, booking):
    # Accept only a real persisted booking result. SMTP success = accepted by server, not inbox delivery.
    if not booking.get("saved") or not booking.get("booking_confirmed") or not booking.get("visiting_id"):
        raise ValueError("Booking is not confirmed.")
    _secret()
    plain=(f"Site visit confirmed. Booking ID: {booking['visiting_id']}\n"
        f"Visitor: {booking.get('customer_name','')}\nProperty: {booking.get('property_name','')}\n"
        f"Address: {booking.get('property_address') or booking.get('city') or 'Unavailable'}\n"
        f"Date: {booking.get('visit_date','')}\nTime (IST): {booking.get('visit_time','')}")
    _send_branded_email(email,"Site Visit Confirmed | Brainmagic Real Estate AI",plain,booking_email_html(booking))
