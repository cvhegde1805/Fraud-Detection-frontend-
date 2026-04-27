"""
email_service.py — SMTP email for OTP and password reset
Supports Gmail App Password, Outlook, Yahoo, Zoho, custom SMTP
"""
import os, json, smtplib, ssl, socket
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart

BASE     = os.path.dirname(__file__)
CFG_PATH = os.path.join(BASE, "models", "email_config.json")

DEFAULT_CFG = {
    "smtp_host":"", "smtp_port":587,
    "smtp_user":"", "smtp_password":"",
    "sender_name":"FraudShield India", "sender_email":"",
    "use_ssl":False, "enabled":False
}

PROVIDER_PRESETS = {
    "gmail":   {"smtp_host":"smtp.gmail.com",     "smtp_port":587, "use_ssl":False,
                "note":"Use App Password (not Gmail password). Enable 2FA → Security → App passwords."},
    "outlook": {"smtp_host":"smtp.office365.com", "smtp_port":587, "use_ssl":False,
                "note":"Use your Outlook/Hotmail password."},
    "yahoo":   {"smtp_host":"smtp.mail.yahoo.com","smtp_port":587, "use_ssl":False,
                "note":"Use App Password from Yahoo account security."},
    "zoho":    {"smtp_host":"smtp.zoho.com",       "smtp_port":587, "use_ssl":False,
                "note":"Use your Zoho password."},
}

def get_cfg():
    if os.path.exists(CFG_PATH):
        try:
            with open(CFG_PATH) as f: return {**DEFAULT_CFG, **json.load(f)}
        except: pass
    return dict(DEFAULT_CFG)

def save_cfg(cfg):
    os.makedirs(os.path.dirname(CFG_PATH), exist_ok=True)
    with open(CFG_PATH,"w") as f: json.dump({**DEFAULT_CFG,**cfg},f,indent=2)

def get_presets(): return PROVIDER_PRESETS

def _send(cfg, to_email, subject, plain, html):
    """Internal send helper. Returns (ok, message)."""
    smtp_host = cfg.get("smtp_host","").strip()
    smtp_user = cfg.get("smtp_user","").strip()
    smtp_pass = cfg.get("smtp_password","").strip()
    smtp_port = int(cfg.get("smtp_port",587))
    use_ssl   = bool(cfg.get("use_ssl",False))
    sender    = cfg.get("sender_email","").strip() or smtp_user
    sname     = cfg.get("sender_name","FraudShield India")

    if not smtp_host or not smtp_user or not smtp_pass:
        return False, "SMTP not fully configured."

    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"]    = f"{sname} <{sender}>"
    msg["To"]      = to_email
    msg.attach(MIMEText(plain,"plain","utf-8"))
    msg.attach(MIMEText(html,"html","utf-8"))

    try:
        ctx = ssl.create_default_context()
        if use_ssl:
            with smtplib.SMTP_SSL(smtp_host,smtp_port,context=ctx,timeout=15) as srv:
                srv.login(smtp_user,smtp_pass)
                srv.sendmail(sender,[to_email],msg.as_string())
        else:
            with smtplib.SMTP(smtp_host,smtp_port,timeout=15) as srv:
                srv.ehlo(); srv.starttls(context=ctx); srv.ehlo()
                srv.login(smtp_user,smtp_pass)
                srv.sendmail(sender,[to_email],msg.as_string())
        return True, f"Email sent to {to_email}"
    except smtplib.SMTPAuthenticationError:
        return False,"Auth failed. For Gmail: use App Password, not your account password."
    except socket.timeout:
        return False,f"Connection timed out to {smtp_host}:{smtp_port}"
    except Exception as e:
        return False, str(e)

def send_otp_email(to_email, to_name, otp, username):
    print(f"\n{'='*56}")
    print(f"  📧 OTP → {to_email} ({to_name}) | OTP: {otp}")
    print(f"{'='*56}\n")
    if not to_email or "@" not in to_email:
        return False,"No valid email."
    cfg = get_cfg()
    if not cfg.get("enabled"):
        return False,"Email not configured (OTP shown in console)."

    subject = f"FraudShield — Your Login OTP: {otp}"
    plain   = f"Hello {to_name},\nYour FraudShield login OTP: {otp}\nValid 5 minutes. Don't share.\nUsername: {username}"
    html    = f"""<!DOCTYPE html><html><body style="background:#070d18;font-family:Arial,sans-serif;margin:0;padding:32px">
<div style="max-width:480px;margin:0 auto;background:#0d1526;border-radius:14px;border:1px solid rgba(0,212,255,0.2);overflow:hidden">
  <div style="background:linear-gradient(135deg,#0d2a3a,#1a0a3a);padding:24px 32px;text-align:center">
    <div style="font-size:1.4rem;font-weight:700;color:#00d4ff">🛡 FraudShield India</div>
    <div style="font-size:0.8rem;color:#566070;margin-top:4px">AI-Powered Banking Fraud Detection</div>
  </div>
  <div style="padding:32px">
    <p style="color:#dde4f0;margin:0 0 8px">Hello <strong>{to_name}</strong>,</p>
    <p style="color:#8899aa;font-size:0.9rem;margin:0 0 20px">Your one-time login OTP:</p>
    <div style="background:#040810;border:2px solid rgba(0,212,255,0.35);border-radius:10px;padding:24px;text-align:center;margin:0 0 20px">
      <div style="font-family:monospace;font-size:2.4rem;font-weight:700;color:#00d4ff;letter-spacing:12px">{otp}</div>
      <div style="color:#566070;font-size:0.78rem;margin-top:10px">⏱ Valid for 5 minutes only</div>
    </div>
    <p style="color:#566070;font-size:0.8rem;margin:0">Username: <strong style="color:#dde4f0">{username}</strong></p>
    <p style="color:#ef4444;font-size:0.75rem;margin:12px 0 0">⚠ Never share this OTP with anyone.</p>
  </div>
</div></body></html>"""
    return _send(cfg, to_email, subject, plain, html)

def send_reset_email(to_email, to_name, otp):
    print(f"\n{'='*56}")
    print(f"  🔑 RESET OTP → {to_email} ({to_name}) | OTP: {otp}")
    print(f"{'='*56}\n")
    if not to_email or "@" not in to_email:
        return False,"No valid email."
    cfg = get_cfg()
    if not cfg.get("enabled"):
        return False,"Email not configured (OTP shown in console)."

    subject = f"FraudShield — Password Reset OTP: {otp}"
    plain   = f"Hello {to_name},\nYour password reset OTP: {otp}\nValid 10 minutes. Don't share."
    html    = f"""<!DOCTYPE html><html><body style="background:#070d18;font-family:Arial,sans-serif;margin:0;padding:32px">
<div style="max-width:480px;margin:0 auto;background:#0d1526;border-radius:14px;border:1px solid rgba(245,158,11,0.3);overflow:hidden">
  <div style="background:linear-gradient(135deg,#2a1a00,#1a0a00);padding:24px 32px;text-align:center">
    <div style="font-size:1.4rem;font-weight:700;color:#f59e0b">🔑 Password Reset</div>
    <div style="font-size:0.8rem;color:#566070;margin-top:4px">FraudShield India</div>
  </div>
  <div style="padding:32px">
    <p style="color:#dde4f0;margin:0 0 8px">Hello <strong>{to_name}</strong>,</p>
    <p style="color:#8899aa;font-size:0.9rem;margin:0 0 20px">Your password reset OTP:</p>
    <div style="background:#040810;border:2px solid rgba(245,158,11,0.4);border-radius:10px;padding:24px;text-align:center;margin:0 0 20px">
      <div style="font-family:monospace;font-size:2.4rem;font-weight:700;color:#f59e0b;letter-spacing:12px">{otp}</div>
      <div style="color:#566070;font-size:0.78rem;margin-top:10px">⏱ Valid for 10 minutes only</div>
    </div>
    <p style="color:#ef4444;font-size:0.75rem;margin:12px 0 0">⚠ If you didn't request this, ignore this email.</p>
  </div>
</div></body></html>"""
    return _send(cfg, to_email, subject, plain, html)

def test_connection(cfg):
    h=cfg.get("smtp_host","").strip(); u=cfg.get("smtp_user","").strip()
    p=cfg.get("smtp_password","").strip(); port=int(cfg.get("smtp_port",587))
    ssl_mode=bool(cfg.get("use_ssl",False))
    if not h: return False,"SMTP host required."
    try:
        ctx = ssl.create_default_context()
        if ssl_mode:
            with smtplib.SMTP_SSL(h,port,context=ctx,timeout=10) as srv: srv.login(u,p)
        else:
            with smtplib.SMTP(h,port,timeout=10) as srv:
                srv.ehlo(); srv.starttls(context=ctx); srv.ehlo(); srv.login(u,p)
        return True, f"✅ Connected to {h}:{port}"
    except smtplib.SMTPAuthenticationError:
        return False,"❌ Auth failed. For Gmail use App Password."
    except Exception as e:
        return False, f"❌ {e}"
