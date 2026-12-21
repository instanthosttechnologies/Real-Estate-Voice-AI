"""Inline-styled HTML emails using local, bundled Brainmagic branding assets."""
from html import escape
from pathlib import Path

ASSETS = Path(__file__).with_name("email_assets")

def _e(value):
    return escape(str(value or ""), quote=True)

def _shell(title, introduction, panel, footer):
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"></head>
<body style="margin:0;background:#f3f5f6;font-family:'Segoe UI',Arial,sans-serif;color:#173044;">
<table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0" style="background:#f3f5f6"><tr><td align="center" style="padding:18px 8px">
<table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0" style="max-width:680px;background:#fff;border:1px solid #e5e7eb;"><tr><td style="padding:22px 24px">
<table role="presentation" cellspacing="0" cellpadding="0"><tr><td style="padding-right:12px"><img src="cid:brainmagic-logo" alt="Brainmagic" width="30" height="62" style="display:block;border:0"></td><td><div style="font-size:28px;font-weight:600;line-height:1.15;color:#163044">brainmagic</div><div style="font-size:14px;color:#626970;line-height:1.5">INTELLIGENT AI SOLUTIONS</div></td></tr></table>
<div style="height:1px;background:#e3e6e8;margin:20px 0 25px"></div>
<h1 style="margin:0 0 14px;text-align:center;font-size:23px;font-weight:600;color:#142b3c">{title}</h1>
<p style="font-size:16px;line-height:1.6;text-align:center;color:#536370;margin:0 0 18px">{introduction}</p>
{panel}
<h2 style="font-size:19px;font-weight:600;color:#142b3c;text-align:center;margin:23px 0 15px">Experience the Future of Real Estate Sales</h2>
<img src="cid:brainmagic-property-banner" width="630" alt="Illustrative residential development" style="display:block;width:100%;max-width:630px;height:auto;border:0;border-radius:12px;">
<p style="font-size:11px;color:#6b7280;text-align:right;margin:6px 0 10px">Illustrative property imagery</p>
<div style="font-size:15px;line-height:1.7;color:#263c4d"><p style="margin:10px 0"><span style="color:#0083a6">&#10003;</span>&nbsp; AI Property Assistance</p><p style="margin:10px 0"><span style="color:#0083a6">&#10003;</span>&nbsp; Intelligent Customer Engagement</p><p style="margin:10px 0"><span style="color:#0083a6">&#10003;</span>&nbsp; Personalised Property Recommendations</p><p style="margin:10px 0"><span style="color:#0083a6">&#10003;</span>&nbsp; Site Visit Scheduling</p></div>
<div style="height:1px;background:#e3e6e8;margin:24px 0"></div><div style="text-align:center"><p style="font-size:17px;font-weight:600;margin:0 0 17px">One AI Platform. Infinite Possibilities.</p><p style="font-size:20px;color:#0083a6;font-weight:600;margin:0 0 17px">&infin; AI</p><p><a href="https://www.brainmagicai.com/" style="font-size:17px;color:#0083a6;text-decoration:none">www.brainmagicai.com</a></p><p style="color:#666;font-size:14px;margin:18px 0 10px">Brain Magic Technova Private Limited</p><p style="color:#666;font-size:13px;margin:0">{footer}</p></div>
</td></tr></table></td></tr></table></body></html>"""

def _details(values):
    rows = "".join(f'<tr><td style="padding:7px 8px;color:#536370;font-size:14px;vertical-align:top;width:37%">{_e(label)}</td><td style="padding:7px 8px;color:#173044;font-size:14px;font-weight:600;word-break:break-word">{_e(value)}</td></tr>' for label,value in values if value)
    return '<table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="border-collapse:collapse;text-align:left">'+rows+'</table>'

def otp_email_html(code, *, minutes, customer_name=None, booking=None):
    panel = f"""<div style="background:#f4f6f7;border-radius:12px;padding:22px 15px;text-align:center"><p style="font-weight:600;font-size:16px;color:#536370;margin:0 0 15px">YOUR VERIFICATION CODE</p><p style="font-size:29px;font-weight:700;color:#007ca4;letter-spacing:6px;margin:0 0 9px">{_e(code)}</p><p style="font-size:14px;color:#536370;margin:0">Valid for {int(minutes)} minutes</p></div>"""
    if booking:
        panel += '<p style="font-weight:600;margin:20px 0 8px">Pending site visit (not yet confirmed)</p>'+_details([("Property", booking.get("property_name")),("Date",booking.get("visit_date")),("Time",booking.get("visit_time"))])
    panel += '<p style="font-size:13px;color:#536370;line-height:1.5">Enter this code in the booking verification window. Do not share it with anyone. If you did not request this, ignore this email.</p>'
    title = "Verify Your Site Visit" if booking else "Welcome to Brainmagic AI"
    intro = (f"Hello {_e(customer_name)}, " if customer_name else "") + ("use this verification code to confirm your requested site visit." if booking else "use this verification code to continue.")
    return _shell(title,intro,panel,"This is an automated verification email.")

def booking_email_html(booking):
    panel = '<div style="background:#f4f6f7;border-radius:12px;padding:18px"><p style="text-align:center;color:#007ca4;font-size:20px;font-weight:600;margin:0 0 14px">SITE VISIT PASS</p>'+_details([
        ("Booking ID",booking.get("visiting_id")),("Visitor Name",booking.get("customer_name")),("Property Name",booking.get("property_name")),("Property Address",booking.get("property_address") or booking.get("city") or "Address unavailable"),("Visit Date",booking.get("visit_date")),("Visit Time (IST)",booking.get("visit_time")),("Visit Type",booking.get("appointment_type")),("Status","Confirmed")])+ '</div>'
    return _shell("Your Site Visit Is Confirmed",f"Dear {_e(booking.get('customer_name'))}, your visit has been successfully scheduled. Please keep your booking ID for your visit.",panel,"This is an automated site visit confirmation email.")
