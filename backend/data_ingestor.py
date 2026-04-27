"""
data_ingestor.py — Flexible dataset ingestion + multi-model training
Supports ANY dataset structure — auto-detects and adapts feature columns.
Models: GradientBoosting, RandomForest, XGBoost, LightGBM, LogisticRegression
"""
import os, io, json, zipfile, requests, time, traceback
import numpy as np
import pandas as pd
import joblib
from sklearn.ensemble import GradientBoostingClassifier, RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler
from sklearn.model_selection import train_test_split
from sklearn.metrics import classification_report, roc_auc_score

BASE = os.path.dirname(__file__)
MODEL_DIR = os.path.join(BASE, "models")
os.makedirs(MODEL_DIR, exist_ok=True)

TRAINING_LOG_PATH = os.path.join(MODEL_DIR, "training_log.json")
DATALAB_PATH      = os.path.join(MODEL_DIR, "datalab.json")
BANKS_PATH        = os.path.join(MODEL_DIR, "banks_list.json")

# ── DEFAULT INDIAN BANKS ──────────────────────────────────────────────
DEFAULT_BANKS = [
    "State Bank of India","HDFC Bank","ICICI Bank","Axis Bank",
    "Kotak Mahindra Bank","Punjab National Bank","Bank of Baroda","Canara Bank",
    "IndusInd Bank","YES Bank","Federal Bank","South Indian Bank",
    "IDFC First Bank","RBL Bank","Bank of India","Union Bank of India"
]

def get_banks_list() -> list:
    if os.path.exists(BANKS_PATH):
        try:
            with open(BANKS_PATH) as f:
                return json.load(f)
        except: pass
    save_banks_list(DEFAULT_BANKS)
    return DEFAULT_BANKS

def save_banks_list(banks: list):
    with open(BANKS_PATH, "w") as f:
        json.dump(sorted(set(banks)), f, indent=2)

def add_bank(name: str) -> list:
    banks = get_banks_list()
    name = name.strip()
    if name and name not in banks:
        banks.append(name)
        save_banks_list(banks)
    return get_banks_list()

# ── EXTENSIVE COLUMN MAP (works with any dataset) ─────────────────────
COLUMN_MAP = {
    # Fraud label — many names
    "is_fraud":"is_fraud","fraud":"is_fraud","class":"is_fraud","label":"is_fraud",
    "isfraud":"is_fraud","fraud_label":"is_fraud","fraudulent":"is_fraud",
    "target":"is_fraud","fraud_flag":"is_fraud","isFraud":"is_fraud",
    "fraud_ind":"is_fraud","fraudind":"is_fraud","default":"is_fraud",
    # Amount
    "amount":"amount","amt":"amount","transaction_amount":"amount","trans_amt":"amount",
    "purchaseamount":"amount","transactionamount":"amount","value":"amount",
    "purchase_amount":"amount","txn_amount":"amount","tran_amount":"amount",
    "totalamnt":"amount","total_amount":"amount","sum":"amount",
    # Time / Hour
    "time":"hour","hour":"hour","trans_time":"hour","transaction_hour":"hour",
    "trans_date_trans_time":"timestamp_raw","transaction_date":"timestamp_raw",
    "date":"timestamp_raw","timestamp":"timestamp_raw","datetime":"timestamp_raw",
    "trans_date":"timestamp_raw","dttm":"timestamp_raw",
    # Category / Type
    "category":"category","merchant_category":"category","mcc":"category",
    "type":"category","trans_type":"category","merchant_type":"category",
    "transaction_type":"category","txn_type":"category","product":"category",
    # Customer / Card
    "customer_id":"customer_id","cc_num":"customer_id","card_number":"customer_id",
    "accountid":"customer_id","account_number":"customer_id","nameorig":"customer_id",
    "user_id":"customer_id","client_id":"customer_id","card_id":"customer_id",
    "account_id":"customer_id","pan":"customer_id","cardnumber":"customer_id",
    # Merchant / Location
    "merchant":"merchant","namedest":"merchant","merchant_name":"merchant",
    "shop":"merchant","retailer":"merchant","store":"merchant",
    # Balance fields (PaySim)
    "oldbalanceorg":"oldbalanceorg","newbalanceorig":"newbalanceorig",
    "oldbalancedest":"oldbalancedest","newbalancedest":"newbalancedest",
    "oldbalanceorig":"oldbalanceorg","newbalancedest":"newbalancedest",
    # Step (PaySim)
    "step":"step",
    # City / Location
    "city":"location","state":"location","location":"location","region":"location",
    "city_pop":"city_pop","lat":"lat","long":"long","merch_lat":"merch_lat","merch_long":"merch_long",
    # Bank
    "bank":"bank","bank_name":"bank","issuer":"bank",
    # Name
    "first":"first_name","last":"last_name","name":"customer_name","cardholder":"customer_name",
    # Gender / Age
    "gender":"gender","age":"age","dob":"dob","job":"job",
}

# Core derived features — built from ANYTHING available
CORE_FEATURES = [
    "amount", "amount_log", "hour", "day_of_week", "is_night",
    "category_enc", "amount_zscore", "balance_diff", "merchant_freq_enc",
    "city_pop_log", "geo_distance", "amount_to_balance_ratio"
]

# ── COLUMN NORMALISATION ──────────────────────────────────────────────
def _normalise_columns(df: pd.DataFrame) -> pd.DataFrame:
    rename = {}
    for col in df.columns:
        key = col.strip().lower().replace(" ","_").replace("-","_").replace(".","_")
        if key in COLUMN_MAP:
            rename[col] = COLUMN_MAP[key]
    df = df.rename(columns=rename)
    return df

def _detect_and_fill(df: pd.DataFrame) -> pd.DataFrame:
    """
    Robustly auto-detect the fraud/target label from any dataset.
    Strategy (in priority order):
      1. Column already normalised to 'is_fraud'
      2. Exact name match against known label aliases (case-insensitive)
      3. Column name contains fraud-related keywords
      4. Binary numeric column (0/1 only) — pick the last one to avoid id columns
      5. Binary string column ('yes'/'no', 'true'/'false', 'fraud'/'legit')
      6. Last resort: create a synthetic all-zero label so dataset can still be imported
    """
    # 1. Already mapped
    if "is_fraud" in df.columns:
        return _clean_label(df)

    # Known label names — extended list
    LABEL_NAMES = {
        "is_fraud","fraud","class","label","isfraud","flag","target","y",
        "isFraud","fraud_label","fraudulent","fraud_flag","fraud_ind",
        "fraudind","default","chargeback","is_chargeback","scam","anomaly",
        "outcome","response","attack","is_attack","malicious","suspicious",
        "risk","high_risk","is_anomaly","ground_truth","actual","truth",
    }

    # 2. Exact match (case-insensitive)
    for col in df.columns:
        if col.strip().lower() in LABEL_NAMES:
            df = df.rename(columns={col: "is_fraud"})
            return _clean_label(df)

    # 3. Column name contains fraud keywords
    FRAUD_KEYWORDS = ["fraud","label","target","class","flag","chargeback",
                      "scam","anomal","attack","malicious","suspect","outcome"]
    for col in df.columns:
        col_lower = col.strip().lower()
        if any(kw in col_lower for kw in FRAUD_KEYWORDS):
            df = df.rename(columns={col: "is_fraud"})
            return _clean_label(df)

    # 4. Binary numeric columns (skip obvious ID/amount/time columns)
    SKIP_PATTERNS = ["id","amount","amt","time","step","hour","day","age",
                     "pop","lat","lon","zip","code","num","count","_v","_v0"]
    binary_candidates = []
    for col in df.columns:
        col_lower = col.strip().lower()
        if any(sk in col_lower for sk in SKIP_PATTERNS):
            continue
        try:
            vals = pd.to_numeric(df[col], errors="coerce").dropna()
            unique_vals = set(vals.unique())
            if unique_vals <= {0, 1, 0.0, 1.0}:
                binary_candidates.append(col)
        except: pass

    if binary_candidates:
        # Prefer last binary column (typically the target in most datasets)
        chosen = binary_candidates[-1]
        print(f"[data_ingestor] Auto-detected label column: '{chosen}' (binary 0/1)")
        df = df.rename(columns={chosen: "is_fraud"})
        return _clean_label(df)

    # 5. Binary string column
    STRING_BINARY = [
        {"yes","no"},{"true","false"},{"fraud","legit"},{"fraud","normal"},
        {"1","0"},{"positive","negative"},{"bad","good"},{"high","low"},
    ]
    for col in df.columns:
        col_lower = col.strip().lower()
        if any(sk in col_lower for sk in SKIP_PATTERNS):
            continue
        try:
            vals = set(df[col].dropna().astype(str).str.strip().str.lower().unique())
            if len(vals) == 2 and any(vals == s for s in STRING_BINARY):
                df = df.rename(columns={col: "is_fraud"})
                return _clean_label(df)
        except: pass

    # 6. Last resort — synthesise a label (assume all rows are non-fraud)
    # This lets the dataset be imported even without a label
    print("[data_ingestor] WARNING: No fraud label found. Creating synthetic label=0 for all rows.")
    df["is_fraud"] = 0
    return df


def _clean_label(df: pd.DataFrame) -> pd.DataFrame:
    """Normalise is_fraud to integer 0/1."""
    col = df["is_fraud"].copy()
    # Try numeric first
    numeric = pd.to_numeric(col, errors="coerce")
    if not numeric.isna().all():
        df["is_fraud"] = numeric.fillna(0).clip(0,1).astype(int)
        return df
    # String mapping
    mapping = {
        "1":1,"0":0,"yes":1,"no":0,"true":1,"false":1,
        "fraud":1,"legit":0,"normal":0,"genuine":0,"bad":1,"good":0,
        "positive":1,"negative":0,"high":1,"low":0,
        "t":1,"f":0,"y":1,"n":0,
    }
    df["is_fraud"] = col.astype(str).str.strip().str.lower().map(mapping).fillna(0).astype(int)
    return df

def _extract_hour(df: pd.DataFrame) -> pd.DataFrame:
    if "hour" not in df.columns:
        if "timestamp_raw" in df.columns:
            df["timestamp_raw"] = pd.to_datetime(df["timestamp_raw"], errors="coerce")
            df["hour"] = df["timestamp_raw"].dt.hour.fillna(12).astype(int)
        elif "step" in df.columns:
            df["hour"] = (df["step"] % 24).astype(int)
        else:
            df["hour"] = 12  # Default mid-day
    else:
        df["hour"] = pd.to_numeric(df["hour"], errors="coerce").fillna(12).clip(0,23).astype(int)
    return df

def _extract_dow(df: pd.DataFrame) -> pd.DataFrame:
    if "day_of_week" not in df.columns:
        if "timestamp_raw" in df.columns and hasattr(df["timestamp_raw"],"dt"):
            df["day_of_week"] = df["timestamp_raw"].dt.dayofweek.fillna(0).astype(int)
        elif "step" in df.columns:
            df["day_of_week"] = ((df["step"] // 24) % 7).astype(int)
        else:
            df["day_of_week"] = 0
    return df

def _extract_category(df: pd.DataFrame) -> pd.DataFrame:
    if "category" not in df.columns:
        # Try to use type or any string column as category
        str_cols = [c for c in df.columns if df[c].dtype == object and c not in
                    ("customer_id","customer_name","merchant","location","bank","timestamp_raw","first_name","last_name","gender","job","dob")]
        if str_cols:
            df["category"] = df[str_cols[0]].astype(str)
        else:
            df["category"] = "unknown"
    df["category"] = df["category"].astype(str).str.lower().str.strip().fillna("unknown")
    freq = df["category"].value_counts()
    max_f = freq.max() or 1
    df["category_enc"] = df["category"].map(freq).fillna(1) / max_f
    return df

def _extract_merchant(df: pd.DataFrame) -> pd.DataFrame:
    if "merchant" in df.columns:
        freq = df["merchant"].value_counts()
        max_f = freq.max() or 1
        df["merchant_freq_enc"] = df["merchant"].map(freq).fillna(1) / max_f
    else:
        df["merchant_freq_enc"] = 0.5
    return df

def _extract_balance(df: pd.DataFrame) -> pd.DataFrame:
    if "oldbalanceorg" in df.columns and "newbalanceorig" in df.columns:
        df["balance_diff"] = np.log1p((df["oldbalanceorg"] - df["newbalanceorig"]).abs().fillna(0))
        old_bal = df["oldbalanceorg"].replace(0, np.nan)
        df["amount_to_balance_ratio"] = (df["amount"] / old_bal).fillna(0).clip(0, 10)
    else:
        df["balance_diff"] = 0.0
        df["amount_to_balance_ratio"] = 0.0
    return df

def _extract_geo(df: pd.DataFrame) -> pd.DataFrame:
    # City population
    if "city_pop" in df.columns:
        df["city_pop_log"] = np.log1p(pd.to_numeric(df["city_pop"], errors="coerce").fillna(0))
    else:
        df["city_pop_log"] = 0.0
    # Geo distance between customer and merchant (if lat/long available)
    if all(c in df.columns for c in ["lat","long","merch_lat","merch_long"]):
        lat1 = pd.to_numeric(df["lat"], errors="coerce").fillna(0)
        lon1 = pd.to_numeric(df["long"], errors="coerce").fillna(0)
        lat2 = pd.to_numeric(df["merch_lat"], errors="coerce").fillna(0)
        lon2 = pd.to_numeric(df["merch_long"], errors="coerce").fillna(0)
        df["geo_distance"] = np.sqrt((lat1-lat2)**2 + (lon1-lon2)**2)
    else:
        df["geo_distance"] = 0.0
    return df

def engineer_features(df: pd.DataFrame) -> pd.DataFrame:
    """Full adaptive feature engineering — works with ANY dataset."""
    df = _normalise_columns(df.copy())
    df = _detect_and_fill(df)
    df = _clean_label(df)
    # Amount
    if "amount" not in df.columns:
        # Find first numeric column that looks like an amount
        num_cols = df.select_dtypes(include=[np.number]).columns.tolist()
        amount_like = [c for c in num_cols if c not in ("is_fraud","hour","day_of_week","step","lat","long","merch_lat","merch_long","city_pop")]
        df["amount"] = pd.to_numeric(df[amount_like[0]], errors="coerce").fillna(0) if amount_like else 0.0
    else:
        df["amount"] = pd.to_numeric(df["amount"], errors="coerce").fillna(0)
    df["amount_log"] = np.log1p(df["amount"])
    mean_a = df["amount"].mean() or 1; std_a = df["amount"].std() or 1
    df["amount_zscore"] = (df["amount"] - mean_a) / std_a
    df = _extract_hour(df)
    df = _extract_dow(df)
    df["is_night"] = df["hour"].apply(lambda h: 1 if h in [0,1,2,3,23] else 0)
    df = _extract_category(df)
    df = _extract_merchant(df)
    df = _extract_balance(df)
    df = _extract_geo(df)
    return df

def get_feature_columns(df: pd.DataFrame) -> list:
    """Return whichever core features are present (fill missing with 0)."""
    for f in CORE_FEATURES:
        if f not in df.columns:
            df[f] = 0.0
    return CORE_FEATURES

# ── MULTI-MODEL TRAINING ──────────────────────────────────────────────
AVAILABLE_MODELS = {
    "GradientBoosting": {
        "desc": "Best overall accuracy. Slower to train. Good for imbalanced data.",
        "label": "Gradient Boosting"
    },
    "RandomForest": {
        "desc": "Fast training, robust to outliers. Good baseline.",
        "label": "Random Forest"
    },
    "XGBoost": {
        "desc": "Extreme Gradient Boosting. Excellent on tabular fraud data.",
        "label": "XGBoost"
    },
    "LightGBM": {
        "desc": "Very fast, low memory. Best for large datasets.",
        "label": "LightGBM"
    },
    "LogisticRegression": {
        "desc": "Simple, interpretable. Fastest to train. Good for baselines.",
        "label": "Logistic Regression"
    },
}

def _make_model(model_name: str, n_est: int):
    if model_name == "GradientBoosting":
        return GradientBoostingClassifier(n_estimators=n_est, learning_rate=0.05,
            max_depth=5, subsample=0.8, min_samples_leaf=5, random_state=42)
    if model_name == "RandomForest":
        return RandomForestClassifier(n_estimators=n_est, max_depth=10,
            min_samples_leaf=5, n_jobs=-1, random_state=42, class_weight="balanced")
    if model_name == "XGBoost":
        from xgboost import XGBClassifier
        return XGBClassifier(n_estimators=n_est, learning_rate=0.05, max_depth=5,
            subsample=0.8, colsample_bytree=0.8, eval_metric="logloss",
            use_label_encoder=False, random_state=42, verbosity=0)
    if model_name == "LightGBM":
        from lightgbm import LGBMClassifier
        return LGBMClassifier(n_estimators=n_est, learning_rate=0.05,
            max_depth=6, num_leaves=31, random_state=42, verbose=-1,
            class_weight="balanced")
    if model_name == "LogisticRegression":
        return LogisticRegression(max_iter=1000, random_state=42,
            class_weight="balanced", solver="lbfgs")
    raise ValueError(f"Unknown model: {model_name}")

def train_model(df: pd.DataFrame, model_name: str = "GradientBoosting",
                log_callback=None) -> dict:
    def log(msg):
        if log_callback: log_callback(msg)

    if model_name not in AVAILABLE_MODELS:
        raise ValueError(f"Unknown model '{model_name}'. Choose from: {list(AVAILABLE_MODELS)}")

    log(f"Engineering features (adaptive)…")
    df = engineer_features(df)
    features = get_feature_columns(df)
    
    X = df[features].fillna(0).values
    y = df["is_fraud"].values
    fraud_n = int(y.sum()); total = len(y)
    log(f"Dataset: {total:,} rows | {fraud_n:,} fraud ({fraud_n/total*100:.2f}%) | {len(features)} features")

    if fraud_n < 5:
        raise ValueError(f"Only {fraud_n} fraud cases — need at least 5 to train.")

    X_tr, X_te, y_tr, y_te = train_test_split(X, y, test_size=0.2, stratify=y, random_state=42)
    log(f"Train: {len(X_tr):,} | Test: {len(X_te):,}")

    scaler = StandardScaler()
    X_tr_s = scaler.fit_transform(X_tr)
    X_te_s = scaler.transform(X_te)

    n_est = min(300, max(50, total // 500))
    log(f"Training {AVAILABLE_MODELS[model_name]['label']} (n_estimators={n_est if model_name!='LogisticRegression' else 'N/A'})…")
    clf = _make_model(model_name, n_est)
    clf.fit(X_tr_s, y_tr)

    y_pred = clf.predict(X_te_s)
    y_prob = clf.predict_proba(X_te_s)[:,1]
    rep = classification_report(y_te, y_pred, output_dict=True, zero_division=0)
    try: auc = roc_auc_score(y_te, y_prob)
    except: auc = 0.0

    metrics = {
        "model_name": model_name, "model_label": AVAILABLE_MODELS[model_name]["label"],
        "accuracy":  round(rep.get("accuracy",0),4),
        "precision": round(rep.get("1",{}).get("precision",0),4),
        "recall":    round(rep.get("1",{}).get("recall",0),4),
        "f1":        round(rep.get("1",{}).get("f1-score",0),4),
        "auc_roc":   round(auc,4),
        "train_size":len(X_tr), "test_size":len(X_te),
        "fraud_rate":round(fraud_n/total*100,3),
        "features":  features,
        "n_features": len(features),
    }
    log(f"✅ Accuracy={metrics['accuracy']} | AUC={metrics['auc_roc']} | F1={metrics['f1']}")

    # Feature importances (if supported)
    if hasattr(clf,"feature_importances_"):
        imp = dict(zip(features, clf.feature_importances_.tolist()))
        metrics["feature_importances"] = {k:round(v,4) for k,v in sorted(imp.items(),key=lambda x:-x[1])}
    elif hasattr(clf,"coef_"):
        imp = dict(zip(features, np.abs(clf.coef_[0]).tolist()))
        metrics["feature_importances"] = {k:round(v,4) for k,v in sorted(imp.items(),key=lambda x:-x[1])}

    log("Saving model…")
    joblib.dump(clf,    os.path.join(MODEL_DIR,"fraud_model.pkl"))
    joblib.dump(scaler, os.path.join(MODEL_DIR,"scaler.pkl"))
    # Save feature list so prediction always uses matching features
    with open(os.path.join(MODEL_DIR,"active_features.json"),"w") as f:
        json.dump({"features":features,"model_name":model_name},f)
    _rebuild_customer_stats(df)
    return metrics

def _rebuild_customer_stats(df: pd.DataFrame):
    stats = {}
    if "customer_id" in df.columns:
        for cid, g in df.groupby("customer_id"):
            cid = str(cid)
            normal = g[g["is_fraud"]==0]
            stats[cid] = {
                "mean_amount": float(normal["amount"].mean()) if len(normal) else 100.0,
                "std_amount":  float(normal["amount"].std()) if len(normal)>1 else 50.0,
                "common_hours":normal["hour"].mode().tolist()[:3] if len(normal) else [9,12,18],
                "common_location":"Unknown",
                "tx_count":  int(len(g)),
                "fraud_count":int(g["is_fraud"].sum()),
                "total_spent":float(g["amount"].sum()),
            }
    else:
        normal = df[df["is_fraud"]==0]
        stats["GLOBAL"] = {
            "mean_amount":float(normal["amount"].mean()) if len(normal) else 100.0,
            "std_amount": float(normal["amount"].std()) if len(normal)>1 else 50.0,
            "common_hours":[9,12,18], "common_location":"Unknown",
            "tx_count":int(len(df)),"fraud_count":int(df["is_fraud"].sum()),
            "total_spent":float(df["amount"].sum()),
        }
    with open(os.path.join(MODEL_DIR,"customer_stats.json"),"w") as f:
        json.dump(stats,f,indent=2)

# ── DATALAB (persistent analysis results) ────────────────────────────
def get_datalab() -> list:
    if not os.path.exists(DATALAB_PATH): return []
    try:
        with open(DATALAB_PATH) as f: return json.load(f)
    except: return []

def save_datalab_entry(entry: dict):
    lab = get_datalab()
    lab.insert(0, entry)
    lab = lab[:100]  # keep last 100
    with open(DATALAB_PATH,"w") as f:
        json.dump(lab,f,indent=2)

def delete_datalab_entry(entry_id: str) -> bool:
    lab = get_datalab()
    new_lab = [e for e in lab if e.get("id") != entry_id]
    if len(new_lab) == len(lab): return False
    with open(DATALAB_PATH,"w") as f:
        json.dump(new_lab,f,indent=2)
    return True

# ── CSV LOADING ───────────────────────────────────────────────────────
def load_csv_from_bytes(raw: bytes, filename: str="") -> pd.DataFrame:
    ext = os.path.splitext(filename.lower())[1]
    if ext == ".zip":
        with zipfile.ZipFile(io.BytesIO(raw)) as zf:
            csvs = [n for n in zf.namelist() if n.endswith(".csv")]
            if not csvs: raise ValueError("ZIP has no CSV files.")
            sizes = [(zf.getinfo(n).file_size,n) for n in csvs]
            _, chosen = max(sizes)
            raw = zf.read(chosen)
    if ext in (".xlsx",".xls"):
        return pd.read_excel(io.BytesIO(raw))
    for sep in [",",";","\t","|"]:
        try:
            df = pd.read_csv(io.BytesIO(raw), sep=sep, low_memory=False, nrows=5)
            if len(df.columns)>1:
                return pd.read_csv(io.BytesIO(raw), sep=sep, low_memory=False)
        except: continue
    raise ValueError("Cannot parse file.")

# ── DOWNLOADERS ───────────────────────────────────────────────────────
def download_kaggle_dataset(slug:str, api_key:str, api_username:str, log_callback=None) -> pd.DataFrame:
    def log(m):
        if log_callback: log_callback(m)
    if "kaggle.com" in slug:
        parts = slug.rstrip("/").split("/")
        try: idx=parts.index("datasets"); slug="/".join(parts[idx+1:idx+3])
        except: pass
    log(f"Connecting to Kaggle: {slug}")
    kaggle_dir = os.path.expanduser("~/.kaggle")
    os.makedirs(kaggle_dir, exist_ok=True)
    with open(os.path.join(kaggle_dir,"kaggle.json"),"w") as f:
        json.dump({"username":api_username,"key":api_key},f)
    os.chmod(os.path.join(kaggle_dir,"kaggle.json"),0o600)
    owner,name = slug.split("/")
    url = f"https://www.kaggle.com/api/v1/datasets/{owner}/{name}/download"
    resp = requests.get(url,auth=(api_username,api_key),headers={"User-Agent":"fraud-shield/1.0"},timeout=120)
    if resp.status_code==401: raise ValueError("Kaggle auth failed.")
    if resp.status_code==403: raise ValueError("Accept dataset terms on Kaggle.com first.")
    if resp.status_code==404: raise ValueError(f"Dataset '{slug}' not found.")
    if resp.status_code!=200: raise ValueError(f"Kaggle HTTP {resp.status_code}")
    log(f"Downloaded {len(resp.content)//1024} KB")
    with zipfile.ZipFile(io.BytesIO(resp.content)) as zf:
        csvs = [n for n in zf.namelist() if n.endswith(".csv")]
        if not csvs: raise ValueError("No CSV in zip.")
        _,chosen = max((zf.getinfo(n).file_size,n) for n in csvs)
        log(f"Using: {chosen}")
        raw = zf.read(chosen)
    df = pd.read_csv(io.BytesIO(raw), low_memory=False)
    log(f"Loaded {len(df):,} rows × {len(df.columns)} columns")
    return df

def download_url_dataset(url:str, log_callback=None) -> pd.DataFrame:
    def log(m):
        if log_callback: log_callback(m)
    log(f"Fetching: {url}")
    resp = requests.get(url,headers={"User-Agent":"Mozilla/5.0 FraudShield/1.0"},timeout=120)
    if resp.status_code!=200: raise ValueError(f"HTTP {resp.status_code}")
    log(f"Downloaded {len(resp.content)//1024} KB")
    fname = url.split("?")[0].split("/")[-1] or "data.csv"
    df = load_csv_from_bytes(resp.content,fname)
    log(f"Loaded {len(df):,} rows × {len(df.columns)} columns")
    return df

# ── BANK SEARCH (via Wikipedia/web) ──────────────────────────────────
def search_banks_online(query: str) -> list:
    """Search for bank names matching a query."""
    try:
        # Use DuckDuckGo instant answer / Wikipedia
        url = f"https://en.wikipedia.org/w/api.php"
        params = {
            "action":"opensearch","search":f"{query} bank india",
            "limit":10,"format":"json","namespace":0
        }
        r = requests.get(url,params=params,timeout=8)
        if r.status_code==200:
            data = r.json()
            titles = data[1] if len(data)>1 else []
            # Filter to only bank-like results
            banks = [t for t in titles if any(w in t.lower() for w in ["bank","financial","finance","credit"])]
            return banks[:8]
    except: pass
    return []

# ── TRAINING LOG ──────────────────────────────────────────────────────
def save_training_log(entry:dict):
    log=[]
    if os.path.exists(TRAINING_LOG_PATH):
        try:
            with open(TRAINING_LOG_PATH) as f: log=json.load(f)
        except: log=[]
    log.insert(0,entry); log=log[:20]
    with open(TRAINING_LOG_PATH,"w") as f: json.dump(log,f,indent=2)

def load_training_log()->list:
    if not os.path.exists(TRAINING_LOG_PATH): return []
    try:
        with open(TRAINING_LOG_PATH) as f: return json.load(f)
    except: return []

def get_active_features() -> list:
    path = os.path.join(MODEL_DIR,"active_features.json")
    if os.path.exists(path):
        try:
            with open(path) as f: return json.load(f).get("features", CORE_FEATURES)
        except: pass
    return CORE_FEATURES
