"""
user_store.py — Complete user database with all features
- Superadmin: TOTP (Google Authenticator) second factor
- Admin: Email OTP
- User: Bank name + account number, direct login
- Forgot password via email OTP
- Passwords NEVER shown to superadmin
"""
import json, os, hashlib, secrets, time
import pyotp

BASE    = os.path.dirname(__file__)
DB_PATH = os.path.join(BASE, "models", "users_db.json")

SUPERADMIN_USERNAME    = "admin@super"
SUPERADMIN_PASSWORD    = "super123"
SUPERADMIN_TOTP_SECRET = "JFCCI7VJYW2FVBPHFZQQXNZJ2SBMAUGE"   # 24-char base32 padded

def _hash(pw): return hashlib.sha256(pw.encode()).hexdigest()
def _pad32(s):
    # pad to valid base32 length (multiple of 8)
    while len(s) % 8: s += "="
    return s

# ── TOTP ──────────────────────────────────────────────────────────────
def get_superadmin_totp_uri():
    totp = pyotp.TOTP(SUPERADMIN_TOTP_SECRET)
    return totp.provisioning_uri(name=SUPERADMIN_USERNAME, issuer_name="FraudShield India")

def verify_superadmin_totp(code):
    try:
        totp = pyotp.TOTP(SUPERADMIN_TOTP_SECRET)
        return totp.verify(str(code).strip(), valid_window=1)
    except: return False

def get_current_superadmin_otp():
    try:
        totp = pyotp.TOTP(SUPERADMIN_TOTP_SECRET)
        return totp.now()
    except: return "000000"

# ── DB helpers ────────────────────────────────────────────────────────
def _init_db():
    return {
        "users": {
            SUPERADMIN_USERNAME: {
                "password_hash": _hash(SUPERADMIN_PASSWORD),
                "role": "superadmin",
                "name": "Super Administrator",
                "bank": None, "approved": True,
                "created_at": time.strftime("%Y-%m-%d %H:%M:%S"),
                "employee_id": "SA001",
                "email": "superadmin@fraudshield.in",
                "auto_approve": False
            }
        },
        "pending_admins": {},
        "otp_store": {},
        "forgot_otp_store": {},
        "normal_users": {},
        "notifications": {}
    }

def _load():
    if not os.path.exists(DB_PATH):
        db = _init_db(); _save(db); return db
    with open(DB_PATH) as f: db = json.load(f)
    for key in ["notifications","forgot_otp_store","otp_store"]:
        if key not in db: db[key] = {}
    return db

def _save(db):
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    with open(DB_PATH,"w") as f: json.dump(db,f,indent=2)

# ── Safe user dict (never exposes password) ───────────────────────────
def _safe(u):
    return {k:v for k,v in u.items() if k not in ("password_hash","plain_password")}

# ── Notifications ─────────────────────────────────────────────────────
def push_notification(username, title, body, ntype="info"):
    db = _load()
    db["notifications"].setdefault(username,[])
    db["notifications"][username].insert(0,{
        "id": secrets.token_hex(8),
        "title": title, "body": body,
        "type": ntype, "read": False,
        "ts": time.strftime("%Y-%m-%d %H:%M:%S")
    })
    db["notifications"][username] = db["notifications"][username][:50]
    _save(db)

def get_notifications(username):
    return _load()["notifications"].get(username,[])

def mark_notifications_read(username):
    db = _load()
    for n in db["notifications"].get(username,[]): n["read"] = True
    _save(db)

def mark_notification_read_or_delete(username, nid):
    db = _load()
    db["notifications"][username] = [n for n in db["notifications"].get(username,[]) if n.get("id") != nid]
    _save(db)

def unread_count(username):
    return sum(1 for n in _load()["notifications"].get(username,[]) if not n["read"])

# ── Auto-approve ──────────────────────────────────────────────────────
def get_auto_approve():
    return _load()["users"].get(SUPERADMIN_USERNAME,{}).get("auto_approve",False)

def set_auto_approve(enabled):
    db = _load()
    if SUPERADMIN_USERNAME in db["users"]:
        db["users"][SUPERADMIN_USERNAME]["auto_approve"] = bool(enabled)
    _save(db)

# ── Auth ──────────────────────────────────────────────────────────────
def get_user(username):
    db = _load()
    return db["users"].get(username) or db["normal_users"].get(username)

def verify_password(username, password, required_role=None):
    """Verify credentials. required_role enforces role match."""
    db = _load()
    for store in [db["users"], db["normal_users"]]:
        u = store.get(username)
        if u and u.get("password_hash") == _hash(password):
            if required_role and u.get("role") != required_role:
                return None  # wrong role tab
            return u
    return None

# ── Registration ──────────────────────────────────────────────────────
def register_normal_user(username, password, name, email, phone,
                         bank_name="", account_number=""):
    db = _load()
    if username in db["users"] or username in db["normal_users"] or username in db["pending_admins"]:
        return False, "Username already taken."
    if any(u.get("email")==email for u in db["normal_users"].values()):
        return False, "Email already registered."
    db["normal_users"][username] = {
        "password_hash": _hash(password),
        "role": "user", "name": name,
        "email": email, "phone": phone,
        "bank_name": bank_name,
        "account_number": account_number,
        "bank": bank_name or None,
        "approved": True,
        "created_at": time.strftime("%Y-%m-%d %H:%M:%S")
    }
    _save(db)
    push_notification(SUPERADMIN_USERNAME,"New Customer Registered",
        f"{name} (@{username}) registered. Bank: {bank_name or 'N/A'}, A/C: {account_number or 'N/A'}.","info")
    return True, "Registered successfully."

def submit_admin_request(username, password, name, email, employee_id, bank, designation):
    db = _load()
    if username in db["users"] or username in db["normal_users"] or username in db["pending_admins"]:
        return False, "Username already taken."
    entry = {
        "password_hash": _hash(password),
        "role": "admin", "name": name,
        "email": email, "employee_id": employee_id,
        "bank": bank, "designation": designation,
        "approved": False, "status": "pending",
        "created_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "reviewed_at": None, "reviewed_by": None
    }
    if get_auto_approve():
        entry.update({"approved":True,"status":"approved",
                       "reviewed_at":time.strftime("%Y-%m-%d %H:%M:%S"),
                       "reviewed_by":"auto-approve"})
        db["users"][username] = entry; _save(db)
        push_notification(username,"✅ Application Approved (Auto)",
            f"Congratulations {name}! Your application for {bank} has been automatically approved. "
            f"You can now log in with username: {username}.","success")
        push_notification(SUPERADMIN_USERNAME,"Auto-Approved Admin",
            f"{name} (@{username}, {bank}) was auto-approved.","info")
        return True, "AUTO_APPROVED"
    else:
        db["pending_admins"][username] = entry; _save(db)
        push_notification(SUPERADMIN_USERNAME,"🔔 New Admin Request",
            f"{name} ({designation} at {bank}, EID:{employee_id}) applied. Username: @{username}","warning")
        return True, "Admin request submitted. Awaiting approval."

def get_pending_admins():
    db = _load()
    return [{"username":k,**_safe(v)} for k,v in db["pending_admins"].items() if v.get("status")=="pending"]

def get_rejected_admins():
    db = _load()
    return [{"username":k,**_safe(v)} for k,v in db["pending_admins"].items() if v.get("status")=="rejected"]

def approve_admin(username, reviewer, new_password=None):
    db = _load()
    p = db["pending_admins"].get(username)
    if not p: return False,"Pending admin not found."
    entry = dict(p)
    if new_password:
        entry["password_hash"] = _hash(new_password)
        # Do NOT store plain_password
    entry.update({"approved":True,"status":"approved",
                   "reviewed_at":time.strftime("%Y-%m-%d %H:%M:%S"),
                   "reviewed_by":reviewer})
    db["users"][username] = entry
    del db["pending_admins"][username]; _save(db)
    pw_note = "your registered password" if not new_password else "the password set by the administrator"
    push_notification(username,"✅ Application Approved",
        f"Congratulations {entry['name']}! Your bank official access has been APPROVED. "
        f"Log in with username: {username} and {pw_note}.","success")
    push_notification(SUPERADMIN_USERNAME,"Admin Approved",
        f"@{username} ({entry['name']}, {entry['bank']}) approved by {reviewer}.","info")
    return True, f"Admin '{username}' approved."

def reject_admin(username, reviewer, reason=""):
    db = _load()
    if username not in db["pending_admins"]: return False,"Not found."
    db["pending_admins"][username].update({
        "status":"rejected","reviewed_by":reviewer,
        "reviewed_at":time.strftime("%Y-%m-%d %H:%M:%S"),
        "reject_reason":reason
    })
    _save(db)
    push_notification(username,"❌ Application Rejected",
        f"Your access request was REJECTED. Reason: {reason or 'Not specified'}. "
        f"Contact the administrator for more details.","error")
    return True, f"Admin '{username}' rejected."

def list_all_admins():
    db = _load()
    return [{"username":k,**_safe(v)} for k,v in db["users"].items() if v.get("role")=="admin"]

def list_all_users():
    db = _load()
    return [{"username":k,**_safe(v)} for k,v in db["normal_users"].items()]

# Removed: set_admin_credentials (superadmin cannot reset passwords)

def delete_user(username):
    db = _load()
    for sn in ["users","normal_users","pending_admins"]:
        if username in db[sn]:
            if db[sn][username].get("role")=="superadmin":
                return False,"Cannot delete superadmin."
            del db[sn][username]; _save(db)
            return True,f"User '{username}' deleted."
    return False,"User not found."

# ── OTP for admins ────────────────────────────────────────────────────
def generate_otp(username):
    db = _load()
    otp = str(secrets.randbelow(900000)+100000)
    db["otp_store"][username] = {"otp":otp,"expires":time.time()+300,"attempts":0}
    _save(db)
    user = db["users"].get(username,{})
    print(f"\n{'='*52}")
    print(f"  🔐 OTP for {username} ({user.get('name','?')}) | Bank: {user.get('bank','N/A')}")
    print(f"  OTP: {otp}  (valid 5 min)")
    print(f"{'='*52}\n")
    return otp

def verify_otp(username, otp):
    db = _load()
    r = db["otp_store"].get(username)
    if not r: return False,"No OTP found. Request a new one."
    if time.time() > r["expires"]:
        del db["otp_store"][username]; _save(db); return False,"OTP expired."
    r["attempts"] += 1
    if r["attempts"] > 5:
        del db["otp_store"][username]; _save(db); return False,"Too many attempts."
    if r["otp"] != str(otp).strip():
        _save(db); return False,f"Invalid OTP. {5-r['attempts']} tries left."
    del db["otp_store"][username]; _save(db)
    return True,"OTP verified."

# ── Forgot password ───────────────────────────────────────────────────
def _find_by_email(email):
    """Return (username, user_dict, store_name) for the given email."""
    db = _load()
    email = email.strip().lower()
    for store_name, store in [("users",db["users"]),("normal_users",db["normal_users"])]:
        for uname, u in store.items():
            if u.get("email","").strip().lower() == email:
                return uname, u, store_name
    return None, None, None

def generate_forgot_otp(email):
    """Generate a reset OTP for the user with this email. Returns (username, otp, user)."""
    uname, u, _ = _find_by_email(email)
    if not uname: return None, None, None
    if u.get("role") == "superadmin": return None, None, None  # SA uses TOTP, not email reset
    db = _load()
    otp = str(secrets.randbelow(900000)+100000)
    db["forgot_otp_store"][uname] = {
        "otp": otp, "expires": time.time()+600,   # 10 min
        "attempts": 0, "email": email, "verified": False
    }
    _save(db)
    print(f"\n{'='*52}")
    print(f"  🔑 RESET OTP for {uname} ({email}): {otp}  (valid 10 min)")
    print(f"{'='*52}\n")
    return uname, otp, u

def verify_forgot_otp(email, otp):
    """Verify the reset OTP. Returns (ok, message, username)."""
    uname, u, _ = _find_by_email(email)
    if not uname: return False,"Email not found.",None
    db = _load()
    r = db["forgot_otp_store"].get(uname)
    if not r: return False,"No reset OTP requested.",None
    if time.time() > r["expires"]:
        del db["forgot_otp_store"][uname]; _save(db)
        return False,"OTP expired. Request again.",None
    r["attempts"] += 1
    if r["attempts"] > 5:
        del db["forgot_otp_store"][uname]; _save(db)
        return False,"Too many attempts.",None
    if r["otp"] != str(otp).strip():
        _save(db); return False,f"Wrong OTP. {5-r['attempts']} tries left.",None
    # Mark verified (allows password reset)
    r["verified"] = True; _save(db)
    return True,"OTP verified. Set your new password.",uname

def reset_password(email, new_password):
    """Reset password after OTP verification."""
    uname, u, store_name = _find_by_email(email)
    if not uname: return False,"Email not found."
    db = _load()
    r = db["forgot_otp_store"].get(uname)
    if not r or not r.get("verified"):
        return False,"Please verify your OTP first."
    if time.time() > r["expires"]+60:  # 1-min grace after verify
        del db["forgot_otp_store"][uname]; _save(db)
        return False,"Session expired. Start again."
    db[store_name][uname]["password_hash"] = _hash(new_password)
    # Never store plain_password
    del db["forgot_otp_store"][uname]
    _save(db)
    return True,"Password reset successfully. You can now log in."
