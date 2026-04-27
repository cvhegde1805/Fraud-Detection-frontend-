from flask import Flask, jsonify, request, Response, stream_with_context
from flask_cors import CORS
import joblib, json, numpy as np, pandas as pd
import os, time, threading, traceback, io, secrets

app = Flask(__name__)
CORS(app)

BASE      = os.path.dirname(__file__)
MODEL_DIR = os.path.join(BASE, "models")
os.makedirs(MODEL_DIR, exist_ok=True)

# ── Model state ───────────────────────────────────────────────────────
_state = {}
def reload_model():
    global _state
    try:
        _state["model"]  = joblib.load(os.path.join(MODEL_DIR,"fraud_model.pkl"))
        _state["scaler"] = joblib.load(os.path.join(MODEL_DIR,"scaler.pkl"))
        with open(os.path.join(MODEL_DIR,"customer_stats.json")) as f:
            _state["customer_stats"] = json.load(f)
        enc = os.path.join(MODEL_DIR,"encoders.json")
        _state["encoders"] = json.load(open(enc)) if os.path.exists(enc) else {"category":{}}
        tx = os.path.join(MODEL_DIR,"transactions.json")
        _state["transactions"] = json.load(open(tx)) if os.path.exists(tx) else []
        _state["loaded"] = True; print("✅ Model reloaded.")
    except Exception as e:
        _state["loaded"] = False; print(f"⚠ Model load: {e}")
reload_model()

_train_job = {"running":False,"logs":[],"result":None,"error":None}

def get_model():  return _state.get("model")
def get_scaler(): return _state.get("scaler")
def get_cstats(): return _state.get("customer_stats",{})
def get_txs():    return _state.get("transactions",[])
def get_enc():    return _state.get("encoders",{"category":{}})

def _get_role(req):
    auth = req.headers.get("Authorization","")
    if auth.startswith("Bearer "):
        parts = auth[7:].split(":",1)
        if len(parts)==2: return parts[0], parts[1]
    return None, None

def _require(*roles):
    def deco(fn):
        def wrapper(*a,**kw):
            role,_ = _get_role(request)
            if role not in roles:
                return jsonify({"error":"Access denied"}), 403
            return fn(*a,**kw)
        wrapper.__name__ = fn.__name__
        return wrapper
    return deco

def build_features(tx, cid):
    from data_ingestor import get_active_features
    s  = get_cstats().get(cid,{})
    ma = s.get("mean_amount",1000); sa = s.get("std_amount",500) or 500
    amt= float(tx.get("amount",0)); h = int(tx.get("hour",12))
    base = {
        "amount":amt,"amount_log":float(np.log1p(amt)),"hour":h,
        "day_of_week":int(tx.get("day_of_week",0)),
        "is_night":1 if h in [0,1,2,3,23] else 0,
        "category_enc":float(get_enc().get("category",{}).get(tx.get("category",""),0.5)),
        "amount_zscore":(amt-ma)/sa,"balance_diff":0.0,"merchant_freq_enc":0.5,
        "city_pop_log":0.0,"geo_distance":0.0,"amount_to_balance_ratio":0.0,
    }
    return {f: base.get(f,0.0) for f in get_active_features()}

# ══════════════════════════════════════════════════════════════════════
#  AUTH
# ══════════════════════════════════════════════════════════════════════

@app.route("/api/auth/register", methods=["POST"])
def register():
    from user_store import register_normal_user
    d = request.json or {}
    ok, msg = register_normal_user(
        d.get("username","").strip(), d.get("password",""),
        d.get("name","").strip(), d.get("email","").strip(),
        d.get("phone","").strip(),
        d.get("bank_name","").strip(), d.get("account_number","").strip()
    )
    if not ok: return jsonify({"error":msg}), 400
    return jsonify({"message":msg})

@app.route("/api/auth/register-admin", methods=["POST"])
def register_admin():
    from user_store import submit_admin_request
    d = request.json or {}
    ok, msg = submit_admin_request(
        d.get("username","").strip(), d.get("password",""),
        d.get("name","").strip(), d.get("email","").strip(),
        d.get("employee_id","").strip(), d.get("bank","").strip(),
        d.get("designation","").strip()
    )
    if not ok: return jsonify({"error":msg}), 400
    auto = (msg == "AUTO_APPROVED")
    return jsonify({
        "message": "Auto-approved! You can log in now." if auto
                   else "Application submitted. You will be notified by email.",
        "auto_approved": auto
    })

@app.route("/api/auth/login", methods=["POST"])
def login():
    from user_store import (verify_password, generate_otp,
                             verify_superadmin_totp, get_current_superadmin_otp)
    from email_service import send_otp_email
    d = request.json or {}
    username      = d.get("username","").strip()
    password      = d.get("password","")
    selected_role = d.get("role","")   # 'user' | 'admin'  (hidden: superadmin)

    # Enforce role: customer tab can only log in users, admin tab only admins
    role_map = {"user":"user","admin":"admin","superadmin":"superadmin"}
    required_role = role_map.get(selected_role)

    u = verify_password(username, password, required_role=required_role)
    if not u:
        if required_role == "user":
            return jsonify({"error":"Invalid credentials. Bank officials must use the Bank Official tab."}), 401
        elif required_role == "admin":
            return jsonify({"error":"Invalid credentials. Customers must use the Customer tab."}), 401
        return jsonify({"error":"Invalid credentials"}), 401

    if not u.get("approved", True):
        return jsonify({"error":"Account pending approval. You will be notified by email."}), 403

    role = u["role"]

    # Superadmin — TOTP second factor (Google Authenticator)
    if role == "superadmin":
        return jsonify({
            "step":"totp_required", "username":username, "role":"superadmin",
            "message":"Enter the 6-digit code from your Google Authenticator app.",
            "dev_totp": get_current_superadmin_otp()  # shown in UI for first-time setup
        })

    # Admin — email OTP
    if role == "admin":
        otp   = generate_otp(username)
        email = u.get("email","")
        ok, _ = send_otp_email(email, u["name"], otp, username)
        masked = (email[:3]+"****@"+email.split("@")[-1]) if "@" in email else ""
        return jsonify({
            "step":"otp_required", "username":username, "role":role,
            "email_sent":ok, "email":masked,
            "message": f"OTP {'sent to '+masked if ok else 'shown in console (configure email in Control Panel)'}. Valid 5 min.",
            "dev_otp": otp
        })

    # Normal user — direct login
    return jsonify({"step":"done","token":f"user:{username}",
                    "role":"user","name":u["name"],"username":username,"bank":u.get("bank"),
                    "bank_name":u.get("bank_name",""),"account_number":u.get("account_number","")})

@app.route("/api/auth/verify-otp", methods=["POST"])
def verify_otp_ep():
    from user_store import verify_otp, get_user
    d = request.json or {}
    ok, msg = verify_otp(d.get("username",""), d.get("otp",""))
    if not ok: return jsonify({"error":msg}), 401
    u = get_user(d["username"])
    return jsonify({"step":"done","token":f"{u['role']}:{d['username']}",
                    "role":u["role"],"name":u["name"],"username":d["username"],"bank":u.get("bank")})

@app.route("/api/auth/verify-totp", methods=["POST"])
def verify_totp_ep():
    """Superadmin TOTP (Google Authenticator) verification."""
    from user_store import verify_superadmin_totp, get_user
    d = request.json or {}
    username = d.get("username","").strip()
    u = get_user(username)
    if not u or u.get("role") != "superadmin":
        return jsonify({"error":"Not authorised"}), 403
    if not verify_superadmin_totp(d.get("code","").strip()):
        return jsonify({"error":"Invalid authenticator code. Ensure your device time is synced."}), 401
    return jsonify({"step":"done","token":f"superadmin:{username}",
                    "role":"superadmin","name":u["name"],"username":username,"bank":None})

@app.route("/api/auth/resend-otp", methods=["POST"])
def resend_otp():
    from user_store import generate_otp, get_user
    from email_service import send_otp_email
    d = request.json or {}
    u = get_user(d.get("username",""))
    if not u or u["role"] != "admin": return jsonify({"error":"Not found"}), 404
    otp = generate_otp(d["username"])
    ok, _ = send_otp_email(u.get("email",""), u["name"], otp, d["username"])
    return jsonify({"message":"OTP resent.","dev_otp":otp,"email_sent":ok})

# ── Forgot password ────────────────────────────────────────────────────
@app.route("/api/auth/forgot-password", methods=["POST"])
def forgot_password():
    from user_store import generate_forgot_otp
    from email_service import send_reset_email
    d = request.json or {}
    email = d.get("email","").strip()
    if not email: return jsonify({"error":"Email is required."}), 400
    uname, otp, u = generate_forgot_otp(email)
    if uname:
        send_reset_email(email, u.get("name","User"), otp)
        return jsonify({
            "message":"If that email is registered, a reset OTP has been sent. Valid 10 minutes.",
            "dev_otp": otp  # shown in UI for dev mode
        })
    return jsonify({"message":"If that email is registered, a reset OTP has been sent."})

@app.route("/api/auth/verify-forgot-otp", methods=["POST"])
def verify_forgot_otp_ep():
    from user_store import verify_forgot_otp
    d = request.json or {}
    ok, msg, uname = verify_forgot_otp(d.get("email","").strip(), d.get("otp","").strip())
    if not ok: return jsonify({"error":msg}), 401
    return jsonify({"message":msg,"ok":True})

@app.route("/api/auth/reset-password", methods=["POST"])
def reset_password_ep():
    from user_store import reset_password
    d = request.json or {}
    new_pw  = d.get("new_password","")
    conf_pw = d.get("confirm_password","")
    if len(new_pw) < 6:  return jsonify({"error":"Password must be at least 6 characters."}), 400
    if new_pw != conf_pw: return jsonify({"error":"Passwords do not match."}), 400
    ok, msg = reset_password(d.get("email","").strip(), new_pw)
    if not ok: return jsonify({"error":msg}), 400
    return jsonify({"message":msg})

# ── Email config ──────────────────────────────────────────────────────
@app.route("/api/email/config", methods=["GET","POST"])
@_require("superadmin")
def email_config():
    from email_service import get_cfg, save_cfg, test_connection
    if request.method == "POST":
        d = request.json or {}
        save_cfg(d)
        if d.get("test"):
            ok, msg = test_connection(d)
            return jsonify({"saved":True,"test_ok":ok,"test_msg":msg})
        return jsonify({"saved":True})
    cfg = get_cfg()
    cfg.pop("smtp_password",None)
    return jsonify(cfg)

@app.route("/api/email/presets", methods=["GET"])
@_require("superadmin")
def email_presets():
    from email_service import get_presets
    return jsonify(get_presets())

# ── TOTP setup info ───────────────────────────────────────────────────
@app.route("/api/superadmin/totp-setup", methods=["GET"])
@_require("superadmin")
def totp_setup():
    from user_store import get_superadmin_totp_uri, get_current_superadmin_otp, SUPERADMIN_TOTP_SECRET
    return jsonify({
        "uri":     get_superadmin_totp_uri(),
        "secret":  SUPERADMIN_TOTP_SECRET,
        "current": get_current_superadmin_otp(),
        "steps": [
            "Install Google Authenticator on your phone",
            "Tap + → Enter a setup key",
            "Account name: FraudShield India",
            f"Key: {SUPERADMIN_TOTP_SECRET}",
            "Type: Time based",
            "Save and use the 6-digit code after your password"
        ]
    })

# ── Notifications ─────────────────────────────────────────────────────
@app.route("/api/notifications", methods=["GET"])
def get_notifs():
    _, uname = _get_role(request)
    if not uname: return jsonify([])
    from user_store import get_notifications
    return jsonify(get_notifications(uname))

@app.route("/api/notifications/read", methods=["POST"])
def mark_read():
    _, uname = _get_role(request)
    if not uname: return jsonify({"ok":True})
    d = request.json or {}
    nid = d.get("id")
    from user_store import mark_notification_read_or_delete, mark_notifications_read
    if nid: mark_notification_read_or_delete(uname, nid)
    else:   mark_notifications_read(uname)
    return jsonify({"ok":True})

@app.route("/api/notifications/unread-count", methods=["GET"])
def notif_count():
    _, uname = _get_role(request)
    if not uname: return jsonify({"count":0})
    from user_store import unread_count
    return jsonify({"count": unread_count(uname)})

# ══════════════════════════════════════════════════════════════════════
#  SUPER ADMIN  (passwords NEVER exposed)
# ══════════════════════════════════════════════════════════════════════

@app.route("/api/superadmin/pending", methods=["GET"])
@_require("superadmin")
def sa_pending():
    from user_store import get_pending_admins
    return jsonify(get_pending_admins())

@app.route("/api/superadmin/rejected", methods=["GET"])
@_require("superadmin")
def sa_rejected():
    from user_store import get_rejected_admins
    return jsonify(get_rejected_admins())

@app.route("/api/superadmin/approve", methods=["POST"])
@_require("superadmin")
def sa_approve():
    from user_store import approve_admin
    _, uname = _get_role(request)
    d = request.json or {}
    ok, msg = approve_admin(d.get("username"), uname, d.get("new_password"))
    if not ok: return jsonify({"error":msg}), 400
    return jsonify({"message":msg})

@app.route("/api/superadmin/reject", methods=["POST"])
@_require("superadmin")
def sa_reject():
    from user_store import reject_admin
    _, uname = _get_role(request)
    d = request.json or {}
    ok, msg = reject_admin(d.get("username"), uname, d.get("reason",""))
    if not ok: return jsonify({"error":msg}), 400
    return jsonify({"message":msg})

@app.route("/api/superadmin/admins", methods=["GET"])
@_require("superadmin")
def sa_admins():
    from user_store import list_all_admins
    return jsonify(list_all_admins())

@app.route("/api/superadmin/users", methods=["GET"])
@_require("superadmin")
def sa_users():
    from user_store import list_all_users
    return jsonify(list_all_users())

@app.route("/api/superadmin/delete", methods=["POST"])
@_require("superadmin")
def sa_delete():
    from user_store import delete_user
    d = request.json or {}
    ok, msg = delete_user(d.get("username",""))
    if not ok: return jsonify({"error":msg}), 400
    return jsonify({"message":msg})

@app.route("/api/superadmin/auto-approve", methods=["GET","POST"])
@_require("superadmin")
def sa_auto_approve():
    from user_store import get_auto_approve, set_auto_approve
    if request.method == "POST":
        d = request.json or {}
        set_auto_approve(bool(d.get("enabled",False)))
    return jsonify({"auto_approve": get_auto_approve()})

# ══════════════════════════════════════════════════════════════════════
#  BANKS
# ══════════════════════════════════════════════════════════════════════

@app.route("/api/banks", methods=["GET"])
def get_banks():
    from data_ingestor import get_banks_list
    txs   = get_txs()
    tx_bk = {t.get("bank","") for t in txs if t.get("bank")}
    all_b = list({*get_banks_list(), *tx_bk} - {""})
    return jsonify(sorted(all_b))

@app.route("/api/banks/add", methods=["POST"])
def add_bank():
    role, _ = _get_role(request)
    if role not in ("admin","superadmin"): return jsonify({"error":"Forbidden"}), 403
    from data_ingestor import add_bank as _add
    name = (request.json or {}).get("name","").strip()
    if not name: return jsonify({"error":"Bank name required"}), 400
    return jsonify({"banks": _add(name), "added": name})

@app.route("/api/banks/search", methods=["GET"])
def search_banks():
    role, _ = _get_role(request)
    if role not in ("admin","superadmin"): return jsonify({"error":"Forbidden"}), 403
    from data_ingestor import search_banks_online
    return jsonify(search_banks_online(request.args.get("q","")))

@app.route("/api/banks/delete", methods=["POST"])
@_require("superadmin")
def delete_bank():
    from data_ingestor import get_banks_list, save_banks_list
    name = (request.json or {}).get("name","").strip()
    save_banks_list([b for b in get_banks_list() if b != name])
    return jsonify({"banks": get_banks_list()})

# ══════════════════════════════════════════════════════════════════════
#  CUSTOMERS  (includes new bank+account lookup)
# ══════════════════════════════════════════════════════════════════════

@app.route("/api/customers", methods=["GET"])
def get_customers():
    role, _ = _get_role(request)
    bf  = request.args.get("bank","")
    txs = get_txs(); cs = get_cstats()
    # Build from transactions
    cust_map = {}
    for t in txs:
        cid = t.get("customer_id","")
        if cid not in cust_map: cust_map[cid] = []
        cust_map[cid].append(t)
    # Merge with customer_stats
    all_cids = set(cs.keys()) | set(cust_map.keys())
    result = []
    for cid in all_cids:
        ct   = cust_map.get(cid,[])
        bank = ct[0].get("bank","Unknown") if ct else "Unknown"
        if role == "user" and bf and bank != bf: continue
        stats = cs.get(cid)
        if stats:
            fc=stats.get("fraud_count",0); tc=stats.get("tx_count",1) or 1
            total=stats.get("total_spent",0)
        else:
            fc=sum(1 for t in ct if t.get("is_fraud")==1)
            tc=len(ct) or 1; total=sum(t.get("amount",0) for t in ct)
        result.append({
            "customer_id":   cid,
            "customer_name": ct[0].get("customer_name",cid) if ct else cid,
            "bank": bank, "tx_count": tc, "fraud_count": fc,
            "total_spent": round(total,2),
            "risk_level":  "HIGH" if fc>8 else "MEDIUM" if fc>4 else "LOW",
            "fraud_rate":  round(fc/tc*100,1)
        })
    return jsonify(result)

@app.route("/api/customers/search", methods=["GET"])
def search_customers():
    role, _ = _get_role(request)
    q  = request.args.get("q","").strip().lower()
    bf = request.args.get("bank","")
    if not q: return jsonify([])
    txs = get_txs(); cs = get_cstats()
    seen = {}
    for t in txs:
        cid = t.get("customer_id","")
        if cid and cid not in seen: seen[cid] = t
    results = []
    for cid, t in seen.items():
        name = t.get("customer_name",cid); bank = t.get("bank","Unknown")
        if role=="user" and bf and bank!=bf: continue
        if q in name.lower() or q in cid.lower() or q in bank.lower():
            stats = cs.get(cid,{})
            fc=stats.get("fraud_count",0); tc=stats.get("tx_count",1) or 1
            results.append({"customer_id":cid,"customer_name":name,"bank":bank,
                "tx_count":tc,"fraud_count":fc,"total_spent":round(stats.get("total_spent",0),2),
                "risk_level":"HIGH" if fc>8 else "MEDIUM" if fc>4 else "LOW",
                "fraud_rate":round(fc/tc*100,1)})
        if len(results)>=50: break
    return jsonify(results)

@app.route("/api/transactions", methods=["GET"])
def get_transactions():
    role, _ = _get_role(request)
    txs = [dict(t) for t in get_txs()]
    cf=request.args.get("customer_id"); bf=request.args.get("bank")
    fo=request.args.get("fraud_only")=="true"
    if cf: txs=[t for t in txs if t.get("customer_id")==cf]
    if bf: txs=[t for t in txs if t.get("bank")==bf]
    if fo: txs=[t for t in txs if t.get("is_fraud")==1]
    if role=="user":
        for t in txs: t.pop("fraud_score",None)
    return jsonify(txs[-300:])

@app.route("/api/stats", methods=["GET"])
def get_stats():
    role, _ = _get_role(request)
    bf  = request.args.get("bank","")
    txs = get_txs()
    if bf: txs=[t for t in txs if t.get("bank")==bf]
    total=len(txs); fraud=sum(1 for t in txs if t.get("is_fraud")==1)
    total_amt=sum(t.get("amount",0) for t in txs)
    fraud_amt=sum(t.get("amount",0) for t in txs if t.get("is_fraud")==1)
    by_bank,by_cat,hourly={},{},[0]*24
    for t in txs:
        b=t.get("bank","Unknown")
        by_bank.setdefault(b,{"total":0,"fraud":0,"amount":0})
        by_bank[b]["total"]+=1
        if t.get("is_fraud"): by_bank[b]["fraud"]+=1
        by_bank[b]["amount"]+=t.get("amount",0)
        c=t.get("category","unknown")
        by_cat.setdefault(c,{"total":0,"fraud":0})
        by_cat[c]["total"]+=1
        if t.get("is_fraud"): by_cat[c]["fraud"]+=1
        h=t.get("hour",0)
        if 0<=h<24: hourly[h]+=1
    r={"total_transactions":total,"fraud_transactions":fraud,
       "fraud_rate":round(fraud/total*100,2) if total else 0,
       "total_amount":round(total_amt,2),"by_category":by_cat,"hourly_distribution":hourly}
    if role in ("admin","superadmin"):
        r["fraud_amount"]=round(fraud_amt,2); r["by_bank"]=by_bank
        cs=get_cstats()
        r["customer_risk"]=[{"id":cid,"name":cid,
            "fraud_count":s.get("fraud_count",0),"tx_count":s.get("tx_count",0),
            "risk":"HIGH" if s.get("fraud_count",0)>8 else "MEDIUM" if s.get("fraud_count",0)>4 else "LOW"}
            for cid,s in list(cs.items())[:50]]
    return jsonify(r)

@app.route("/api/predict", methods=["POST"])
def predict():
    role, _ = _get_role(request)
    if role not in ("admin","superadmin"): return jsonify({"error":"Admin only"}), 403
    m,sc=get_model(),get_scaler()
    if not m: return jsonify({"error":"No model loaded."}), 503
    d=request.json or {}
    from data_ingestor import get_active_features
    feats=build_features(d,d.get("customer_id","C001"))
    X=np.array([[feats.get(f,0.0) for f in get_active_features()]])
    Xs=sc.transform(X); prob=float(m.predict_proba(Xs)[0][1])
    return jsonify({"fraud_probability":round(prob,4),"is_fraud":int(m.predict(Xs)[0]),
        "risk_level":"HIGH" if prob>0.7 else "MEDIUM" if prob>0.4 else "LOW","features":feats})

@app.route("/api/customer/<cid>/profile", methods=["GET"])
def cust_profile(cid):
    cs=get_cstats(); txs=get_txs()
    ct=[t for t in txs if t.get("customer_id")==cid]
    stats=cs.get(cid)
    if not stats and not ct: return jsonify({"error":"Not found"}),404
    if not stats:
        fc=sum(1 for t in ct if t.get("is_fraud")==1); tc=len(ct) or 1
        stats={"tx_count":tc,"fraud_count":fc,"total_spent":sum(t.get("amount",0) for t in ct),
               "mean_amount":sum(t.get("amount",0) for t in ct)/tc}
    monthly={}
    for t in ct:
        mo=t.get("timestamp","")[:7]
        monthly.setdefault(mo,{"total":0,"fraud":0,"amount":0})
        monthly[mo]["total"]+=1
        if t.get("is_fraud"): monthly[mo]["fraud"]+=1
        monthly[mo]["amount"]+=t.get("amount",0)
    fc=stats.get("fraud_count",0)
    return jsonify({"customer_id":cid,
        "name":ct[0].get("customer_name",cid) if ct else cid,
        "bank":ct[0].get("bank","Unknown") if ct else "Unknown",
        "stats":stats,"recent_transactions":sorted(ct,key=lambda x:x.get("timestamp",""),reverse=True)[:10],
        "monthly_summary":monthly,"risk_level":"HIGH" if fc>8 else "MEDIUM" if fc>4 else "LOW"})

@app.route("/api/model/info", methods=["GET"])
def model_info():
    role,_=_get_role(request)
    if role not in ("admin","superadmin"): return jsonify({"error":"Forbidden"}),403
    from data_ingestor import load_training_log,AVAILABLE_MODELS,get_active_features
    log=load_training_log(); last=log[0] if log else None; m=get_model()
    return jsonify({"model_loaded":bool(m),"model_type":type(m).__name__ if m else None,
                    "model_name":last.get("metrics",{}).get("model_name","GradientBoosting") if last else None,
                    "last_trained":last,"n_estimators":getattr(m,"n_estimators",None) if m else None,
                    "features":get_active_features(),"total_transactions":len(get_txs()),
                    "available_models":AVAILABLE_MODELS})

# ══════════════════════════════════════════════════════════════════════
#  DATASET IMPORT
# ══════════════════════════════════════════════════════════════════════

@app.route("/api/dataset/upload", methods=["POST"])
def dataset_upload():
    role, uname = _get_role(request)
    if role not in ("admin","superadmin"): return jsonify({"error":"Forbidden"}),403
    f = request.files.get("file")
    if not f: return jsonify({"error":"No file uploaded"}),400
    try:
        from data_ingestor import load_csv_from_bytes,engineer_features,get_active_features,save_datalab_entry
        raw=f.read()
        df=load_csv_from_bytes(raw,f.filename)
        df_eng=engineer_features(df.copy())
        feat_list=get_active_features()
        m,sc=get_model(),get_scaler()
        results=[]; fraud_found=0
        for i,(_, row) in enumerate(df.iterrows()):
            eng=df_eng.iloc[i]
            tx={
                "tx_id":   str(row.get("tx_id",row.get("transaction_id",f"IMP{i:05d}"))),
                "customer_id": str(row.get("customer_id",row.get("cc_num",row.get("nameorig",f"IMP_C{i%50}")))),
                "customer_name": str(row.get("customer_name",row.get("name",f"Imported Customer {i%50}"))),
                "bank":    str(row.get("bank","Imported")),
                "amount":  float(eng.get("amount",0)),
                "category":str(row.get("category",row.get("type","other"))),
                "hour":    int(eng.get("hour",12)),
                "day_of_week":int(eng.get("day_of_week",0)),
                "timestamp":str(row.get("timestamp_raw",row.get("trans_date_trans_time",row.get("date",time.strftime("%Y-%m-%d %H:%M:%S"))))),
                "location":str(row.get("location",row.get("city","Unknown"))),
                "is_fraud":int(eng.get("is_fraud",0)),
                "status": "imported"
            }
            if m and sc:
                try:
                    X=np.array([[float(eng.get(ft,0)) for ft in feat_list]])
                    prob=float(m.predict_proba(sc.transform(X))[0][1])
                    tx["fraud_score"]=round(prob,4)
                    if tx["is_fraud"]==0 and prob>0.7: tx["is_fraud"]=1
                except: tx["fraud_score"]=0.0
            if tx["is_fraud"]==1: fraud_found+=1
            results.append(tx)
        existing=get_txs(); merged=existing+results
        tx_path=os.path.join(MODEL_DIR,"transactions.json")
        with open(tx_path,"w") as fp: json.dump(merged,fp)
        _state["transactions"]=merged
        _update_customer_stats(merged)
        # Save to DataLab
        if request.form.get("datalab","true").lower()!="false":
            save_datalab_entry({
                "id": secrets.token_hex(8),
                "source_file":f.filename, "uploaded_by":uname,
                "uploaded_at":time.strftime("%Y-%m-%d %H:%M:%S"),
                "rows_imported":len(results), "fraud_detected":fraud_found,
                "fraud_rate":round(fraud_found/len(results)*100,2) if results else 0,
                "columns_detected":list(df.columns)[:20],
                "sample_rows":results[:10],
                "model_used":type(m).__name__ if m else "None"
            })
        return jsonify({"message":"Dataset imported and analysed.","rows_imported":len(results),
                        "fraud_detected":fraud_found,"fraud_rate":round(fraud_found/len(results)*100,2) if results else 0,
                        "total_transactions":len(merged),"source_file":f.filename})
    except Exception as ex:
        traceback.print_exc(); return jsonify({"error":str(ex)}),400

def _update_customer_stats(txs):
    stats={}; cust_map={}
    for t in txs:
        cid=t.get("customer_id","")
        if not cid: continue
        cust_map.setdefault(cid,[]).append(t)
    for cid,ct in cust_map.items():
        normal=[t for t in ct if t.get("is_fraud")==0]
        amounts=[t.get("amount",0) for t in normal]
        stats[cid]={
            "mean_amount":float(np.mean(amounts)) if amounts else 100.0,
            "std_amount": float(np.std(amounts)) if len(amounts)>1 else 50.0,
            "common_hours":[12],"common_location":"Unknown",
            "tx_count":len(ct),"fraud_count":sum(1 for t in ct if t.get("is_fraud")==1),
            "total_spent":sum(t.get("amount",0) for t in ct)
        }
    with open(os.path.join(MODEL_DIR,"customer_stats.json"),"w") as f: json.dump(stats,f,indent=2)
    _state["customer_stats"]=stats

@app.route("/api/dataset/stats", methods=["GET"])
def dataset_stats():
    role,_=_get_role(request)
    if role not in ("admin","superadmin"): return jsonify({"error":"Forbidden"}),403
    txs=get_txs()
    banks=sorted({t.get("bank","") for t in txs if t.get("bank")})
    return jsonify({"total":len(txs),"fraud":sum(1 for t in txs if t.get("is_fraud")==1),"banks":banks})

# ── DataLab ────────────────────────────────────────────────────────────
@app.route("/api/datalab", methods=["GET"])
def get_datalab():
    role,_=_get_role(request)
    if role not in ("admin","superadmin"): return jsonify({"error":"Forbidden"}),403
    from data_ingestor import get_datalab as _gdl
    return jsonify(_gdl())

@app.route("/api/datalab/delete", methods=["POST"])
def delete_datalab():
    role,_=_get_role(request)
    if role not in ("admin","superadmin"): return jsonify({"error":"Forbidden"}),403
    from data_ingestor import delete_datalab_entry
    d=request.json or {}
    ok=delete_datalab_entry(d.get("id",""))
    return jsonify({"ok":ok})

# ── Data Studio ────────────────────────────────────────────────────────
@app.route("/api/data/suggestions", methods=["GET"])
def data_suggestions():
    return jsonify([
        {"name":"Credit Card Fraud (MLG-ULB)","slug":"mlg-ulb/creditcardfraud","source":"kaggle","rows":"2,84,807","desc":"Anonymised credit card transactions. PCA features. Classic benchmark.","tags":["credit card","PCA","imbalanced"]},
        {"name":"PaySim Mobile Money","slug":"ealaxi/paysim1","source":"kaggle","rows":"63,00,000","desc":"Mobile money simulation. isFraud label.","tags":["mobile money","large"]},
        {"name":"Synthetic Credit Card","slug":"kartik2112/fraud-detection","source":"kaggle","rows":"13,00,000","desc":"Simulated transactions with customer & merchant data.","tags":["synthetic","beginner"]},
        {"name":"ULB Credit Card (Direct URL)","url":"https://storage.googleapis.com/download.tensorflow.org/data/creditcard.csv","source":"url","rows":"2,84,807","desc":"MLG-ULB dataset — no Kaggle auth needed.","tags":["no auth","easy"]},
    ])

@app.route("/api/data/preview-columns", methods=["POST"])
def preview_columns():
    role,_=_get_role(request)
    if role not in ("admin","superadmin"): return jsonify({"error":"Forbidden"}),403
    from data_ingestor import load_csv_from_bytes,_normalise_columns,COLUMN_MAP
    f=request.files.get("file")
    if not f: return jsonify({"error":"No file"}),400
    raw=f.read(8*1024*1024)
    try:
        df=load_csv_from_bytes(raw,f.filename)
        dn=_normalise_columns(df.copy())
        detected={col:COLUMN_MAP.get(col.strip().lower().replace(" ","_").replace("-","_"),"?") for col in df.columns}
        return jsonify({"rows":len(df),"columns":list(df.columns),"detected_mapping":detected,
                        "sample":dn.head(5).fillna("").to_dict(orient="records")})
    except Exception as ex: return jsonify({"error":str(ex)}),400

@app.route("/api/data/preview-url", methods=["POST"])
def preview_url_route():
    role,_=_get_role(request)
    if role not in ("admin","superadmin"): return jsonify({"error":"Forbidden"}),403
    from data_ingestor import download_url_dataset,_normalise_columns,COLUMN_MAP
    body=request.json or {}; url=body.get("url","").strip()
    if not url: return jsonify({"error":"No URL"}),400
    try:
        df=download_url_dataset(url)
        dn=_normalise_columns(df.copy())
        detected={col:COLUMN_MAP.get(col.strip().lower().replace(" ","_").replace("-","_"),"?") for col in df.columns}
        return jsonify({"rows":len(df),"columns":list(df.columns),"detected_mapping":detected,
                        "sample":dn.head(5).fillna("").to_dict(orient="records")})
    except Exception as ex: return jsonify({"error":str(ex)}),400

def _run_train(df, label, model_name="GradientBoosting"):
    global _train_job
    from data_ingestor import train_model,save_training_log
    logs=[]
    def log(m):
        e=f"[{time.strftime('%H:%M:%S')}] {m}"; _train_job["logs"].append(e); logs.append(e); print(e)
    try:
        log(f"Training {model_name} — {label}")
        metrics=train_model(df,model_name=model_name,log_callback=log)
        _train_job["result"]=metrics; _train_job["error"]=None
        log(f"✅ AUC={metrics['auc_roc']} F1={metrics['f1']}")
        reload_model(); _update_customer_stats(get_txs())
        save_training_log({"source":label,"timestamp":time.strftime("%Y-%m-%d %H:%M:%S"),
                           "metrics":metrics,"logs":logs[-30:]})
    except Exception as ex:
        _train_job["error"]=str(ex); log(f"❌ {ex}"); traceback.print_exc()
    finally:
        _train_job["running"]=False

@app.route("/api/train/upload", methods=["POST"])
def train_upload():
    role,_=_get_role(request)
    if role not in ("admin","superadmin"): return jsonify({"error":"Forbidden"}),403
    global _train_job
    if _train_job["running"]: return jsonify({"error":"Already training"}),409
    from data_ingestor import load_csv_from_bytes
    f=request.files.get("file")
    if not f: return jsonify({"error":"No file"}),400
    model_name=request.form.get("model","GradientBoosting")
    try: df=load_csv_from_bytes(f.read(),f.filename)
    except Exception as ex: return jsonify({"error":str(ex)}),400
    _train_job={"running":True,"logs":[],"result":None,"error":None}
    threading.Thread(target=_run_train,args=(df,f"file:{f.filename}",model_name),daemon=True).start()
    return jsonify({"status":"started"})

@app.route("/api/train/url", methods=["POST"])
def train_url():
    role,_=_get_role(request)
    if role not in ("admin","superadmin"): return jsonify({"error":"Forbidden"}),403
    global _train_job
    if _train_job["running"]: return jsonify({"error":"Already training"}),409
    from data_ingestor import download_url_dataset
    body=request.json or {}; url=body.get("url","").strip()
    model_name=body.get("model","GradientBoosting")
    if not url: return jsonify({"error":"No URL"}),400
    _train_job={"running":True,"logs":[],"result":None,"error":None}
    def job():
        try:
            df=download_url_dataset(url,log_callback=lambda m:_train_job["logs"].append(f"[{time.strftime('%H:%M:%S')}] {m}"))
            _run_train(df,f"url:{url}",model_name)
        except Exception as ex:
            _train_job["error"]=str(ex); _train_job["running"]=False
            _train_job["logs"].append(f"[{time.strftime('%H:%M:%S')}] ❌ {ex}")
    threading.Thread(target=job,daemon=True).start()
    return jsonify({"status":"started"})

@app.route("/api/train/kaggle", methods=["POST"])
def train_kaggle():
    role,_=_get_role(request)
    if role not in ("admin","superadmin"): return jsonify({"error":"Forbidden"}),403
    global _train_job
    if _train_job["running"]: return jsonify({"error":"Already training"}),409
    from data_ingestor import download_kaggle_dataset
    body=request.json or {}
    slug=body.get("dataset","").strip(); ku=body.get("username","").strip(); ak=body.get("api_key","").strip()
    model_name=body.get("model","GradientBoosting")
    if not all([slug,ku,ak]): return jsonify({"error":"dataset, username, api_key required"}),400
    _train_job={"running":True,"logs":[],"result":None,"error":None}
    def job():
        try:
            df=download_kaggle_dataset(slug,ak,ku,log_callback=lambda m:_train_job["logs"].append(f"[{time.strftime('%H:%M:%S')}] {m}"))
            _run_train(df,f"kaggle:{slug}",model_name)
        except Exception as ex:
            _train_job["error"]=str(ex); _train_job["running"]=False
            _train_job["logs"].append(f"[{time.strftime('%H:%M:%S')}] ❌ {ex}")
    threading.Thread(target=job,daemon=True).start()
    return jsonify({"status":"started"})

@app.route("/api/train/status", methods=["GET"])
def train_status():
    role,_=_get_role(request)
    if role not in ("admin","superadmin"): return jsonify({"error":"Forbidden"}),403
    return jsonify({"running":_train_job["running"],"logs":_train_job["logs"][-80:],
                    "result":_train_job["result"],"error":_train_job["error"]})

@app.route("/api/train/stream")
def train_stream():
    def generate():
        sent=0
        while True:
            logs=_train_job["logs"]
            while sent<len(logs): yield f"data: {json.dumps({'log':logs[sent]})}\n\n"; sent+=1
            if not _train_job["running"]:
                if _train_job["result"]: yield f"data: {json.dumps({'done':True,'result':_train_job['result']})}\n\n"
                elif _train_job["error"]: yield f"data: {json.dumps({'done':True,'error':_train_job['error']})}\n\n"
                break
            time.sleep(0.3)
    return Response(stream_with_context(generate()),mimetype="text/event-stream",
                    headers={"Cache-Control":"no-cache","X-Accel-Buffering":"no"})

@app.route("/api/train/history", methods=["GET"])
def train_history():
    role,_=_get_role(request)
    if role not in ("admin","superadmin"): return jsonify({"error":"Forbidden"}),403
    from data_ingestor import load_training_log
    return jsonify(load_training_log())

@app.route("/api/train/models", methods=["GET"])
def get_models():
    from data_ingestor import AVAILABLE_MODELS
    return jsonify(AVAILABLE_MODELS)

if __name__ == "__main__":
    app.run(debug=True, port=5050, threaded=True)
