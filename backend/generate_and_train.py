"""
generate_and_train.py — Indian bank simulation data + model training
Uses Indian banks, INR amounts, Indian cities, Indian customer names
"""
import numpy as np
import pandas as pd
from sklearn.ensemble import GradientBoostingClassifier
from sklearn.preprocessing import StandardScaler
import joblib
import json
import os
import random
from datetime import datetime, timedelta

random.seed(42)
np.random.seed(42)

INDIAN_BANKS = [
    "State Bank of India",
    "HDFC Bank",
    "ICICI Bank",
    "Axis Bank",
    "Kotak Mahindra Bank",
    "Punjab National Bank",
    "Bank of Baroda",
    "Canara Bank"
]

CATEGORIES = [
    "groceries", "dining", "entertainment", "travel", "utilities",
    "healthcare", "shopping", "fuel", "UPI transfer", "ATM withdrawal"
]

INDIAN_CITIES = [
    "Mumbai", "Delhi", "Bengaluru", "Hyderabad", "Chennai",
    "Kolkata", "Pune", "Ahmedabad", "Jaipur", "Lucknow"
]

INDIAN_NAMES = [
    ("Arjun Sharma", "SBI"),       ("Priya Patel", "HDFC Bank"),
    ("Rahul Verma", "ICICI Bank"), ("Sneha Reddy", "Axis Bank"),
    ("Vikram Singh", "Kotak Mahindra Bank"), ("Kavitha Nair", "Punjab National Bank"),
    ("Amit Kumar", "Bank of Baroda"), ("Deepa Iyer", "Canara Bank"),
    ("Rajesh Gupta", "HDFC Bank"), ("Ananya Krishnan", "SBI"),
    ("Suresh Rao", "ICICI Bank"),  ("Meera Joshi", "Axis Bank")
]

# INR amounts: avg spend profiles (in ₹)
CUSTOMER_PROFILES = {
    f"C{i+1:03d}": {
        "name": INDIAN_NAMES[i][0],
        "bank": INDIAN_NAMES[i][1],
        "avg_tx": random.choice([800, 1200, 2500, 4000, 6000, 1500]),
        "std_tx": random.choice([300, 500, 1000, 1500, 2000, 600]),
        "city": random.choice(INDIAN_CITIES)
    }
    for i in range(len(INDIAN_NAMES))
}

def gen_normal_tx(cid, cinfo, base_date, tx_id):
    dt = base_date + timedelta(
        days=random.randint(0, 89),
        hours=random.randint(7, 22),
        minutes=random.randint(0, 59)
    )
    amount = max(10.0, np.random.normal(cinfo["avg_tx"], cinfo["std_tx"]))
    cat = random.choices(CATEGORIES, weights=[20,12,8,6,10,6,14,10,10,4])[0]
    return {
        "tx_id": f"TXN{tx_id:06d}",
        "customer_id": cid,
        "customer_name": cinfo["name"],
        "bank": cinfo["bank"],
        "amount": round(amount, 2),
        "category": cat,
        "hour": dt.hour,
        "day_of_week": dt.weekday(),
        "timestamp": dt.strftime("%Y-%m-%d %H:%M:%S"),
        "location": cinfo["city"],
        "is_fraud": 0,
        "fraud_score": round(random.uniform(0.01, 0.15), 3),
        "status": "approved"
    }

def gen_fraud_tx(cid, cinfo, base_date, tx_id):
    dt = base_date + timedelta(
        days=random.randint(0, 89),
        hours=random.choice([0, 1, 2, 3, 23]),
        minutes=random.randint(0, 59)
    )
    fraud_type = random.choice(["high_amount", "unusual_location", "unusual_time"])
    if fraud_type == "high_amount":
        amount = round(cinfo["avg_tx"] * random.uniform(10, 30), 2)  # 10x-30x normal ₹
    else:
        amount = round(cinfo["avg_tx"] * random.uniform(4, 10), 2)

    foreign_locations = ["International", "Unknown Location", "Foreign ATM", "Overseas"]
    location = random.choice(foreign_locations) if fraud_type == "unusual_location" else cinfo["city"]
    cat = random.choice(["UPI transfer", "ATM withdrawal", "shopping"])

    return {
        "tx_id": f"TXN{tx_id:06d}",
        "customer_id": cid,
        "customer_name": cinfo["name"],
        "bank": cinfo["bank"],
        "amount": round(amount, 2),
        "category": cat,
        "hour": dt.hour,
        "day_of_week": dt.weekday(),
        "timestamp": dt.strftime("%Y-%m-%d %H:%M:%S"),
        "location": location,
        "is_fraud": 1,
        "fraud_score": round(random.uniform(0.75, 0.99), 3),
        "status": "flagged"
    }

def run():
    all_txs = []
    tx_id = 1
    base_date = datetime.now() - timedelta(days=90)

    for cid, cinfo in CUSTOMER_PROFILES.items():
        n_normal = random.randint(75, 110)
        n_fraud  = random.randint(4, 10)
        for _ in range(n_normal):
            all_txs.append(gen_normal_tx(cid, cinfo, base_date, tx_id)); tx_id += 1
        for _ in range(n_fraud):
            all_txs.append(gen_fraud_tx(cid, cinfo, base_date, tx_id)); tx_id += 1

    df = pd.DataFrame(all_txs).sort_values("timestamp").reset_index(drop=True)

    cat_enc = {c: i for i, c in enumerate(CATEGORIES)}
    df["category_enc"] = df["category"].map(cat_enc).fillna(0)

    # Per-customer stats
    customer_stats = {}
    for cid, group in df.groupby("customer_id"):
        normal = group[group["is_fraud"] == 0]
        customer_stats[cid] = {
            "mean_amount": float(normal["amount"].mean()),
            "std_amount":  float(normal["amount"].std()) if len(normal) > 1 else 500.0,
            "common_hours": normal["hour"].mode().tolist()[:3] if len(normal) else [9,12,18],
            "common_location": normal["location"].mode()[0] if len(normal) else "Mumbai",
            "tx_count":    int(len(group)),
            "fraud_count": int(group["is_fraud"].sum()),
            "total_spent": float(group["amount"].sum()),
        }

    # Feature engineering
    def make_features(row, cs):
        cid = row["customer_id"]
        s   = cs.get(cid, {})
        ma  = s.get("mean_amount", 1000)
        sa  = s.get("std_amount", 500) or 500
        amt = row["amount"]
        h   = row["hour"]
        ch  = s.get("common_hours", [9,12,18])
        ul  = 0 if row["location"] == s.get("common_location","") else 1
        return {
            "amount":            amt,
            "amount_log":        float(np.log1p(amt)),
            "hour":              h,
            "day_of_week":       row["day_of_week"],
            "is_night":          1 if h in [0,1,2,3,23] else 0,
            "category_enc":      float(cat_enc.get(row["category"],0)),
            "amount_zscore":     (amt - ma) / sa,
            "balance_diff":      0.0,
            "merchant_freq_enc": 0.5,
        }

    FEATURES = ["amount","amount_log","hour","day_of_week","is_night",
                "category_enc","amount_zscore","balance_diff","merchant_freq_enc"]

    feats = pd.DataFrame([make_features(r, customer_stats) for _, r in df.iterrows()])
    X = feats[FEATURES].values
    y = df["is_fraud"].values

    scaler = StandardScaler()
    X_s = scaler.fit_transform(X)

    model = GradientBoostingClassifier(
        n_estimators=200, learning_rate=0.05, max_depth=5,
        subsample=0.8, min_samples_leaf=5, random_state=42
    )
    model.fit(X_s, y)
    print(f"Model accuracy: {model.score(X_s,y):.4f}")

    MODEL_DIR = os.path.join(os.path.dirname(__file__), "models")
    os.makedirs(MODEL_DIR, exist_ok=True)
    joblib.dump(model,  os.path.join(MODEL_DIR, "fraud_model.pkl"))
    joblib.dump(scaler, os.path.join(MODEL_DIR, "scaler.pkl"))
    with open(os.path.join(MODEL_DIR, "customer_stats.json"), "w") as f:
        json.dump(customer_stats, f, indent=2)
    with open(os.path.join(MODEL_DIR, "encoders.json"), "w") as f:
        json.dump({"category": {c: i for i,c in enumerate(CATEGORIES)}}, f, indent=2)

    df_out = df.drop(columns=["category_enc"])
    df_out.to_json(os.path.join(MODEL_DIR, "transactions.json"), orient="records", indent=2)

    total = len(df); fraud_n = int(y.sum())
    print(f"Generated {total} transactions, {fraud_n} fraud ({fraud_n/total*100:.1f}%)")
    print(f"Banks: {INDIAN_BANKS[:8]}")

if __name__ == "__main__":
    run()
