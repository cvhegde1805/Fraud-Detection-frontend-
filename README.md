# 🛡️ FraudShield — AI Fraud Detection System

A full-stack fraud detection simulator with a dark glassy UI, role-based access control, and a Gradient Boosting ML model that learns per-customer transaction trends.

## Features

### ML Engine
- **Gradient Boosting Classifier** (scikit-learn, 200 estimators)
- **Per-customer trend analysis**: Z-score on transaction amounts, unusual hour detection, location anomaly detection
- **Feature engineering**: amount z-score, hour flag, unusual location, night transaction, category encoding, day of week
- 8 customers × ~100 transactions = ~876 records with ~8% synthetic fraud rate

### User Roles
| Feature | Admin | User |
|---|---|---|
| Dashboard | ✅ All banks / filtered | ✅ Selected bank only |
| Transactions | ✅ Full (with fraud scores) | ✅ No fraud scores |
| Customers | ✅ All customers | ✅ Bank-filtered |
| ML Predictor | ✅ Yes | ❌ No |
| Analytics | ✅ Yes | ❌ No |

### UI
- 🌑 Deep dark theme with glassmorphism
- 💎 Glassy elevated buttons throughout
- 📊 Live charts (Chart.js) for categories & hourly distribution
- ⚡ Real-time ML prediction with animated confidence ring
- 📱 Responsive layout

## Quick Start

### Prerequisites
- Python 3.8+
- pip

### Run (Mac/Linux)
```bash
chmod +x start.sh
./start.sh
```

### Run (Windows)
```cmd
start.bat
```

### Manual Start
```bash
pip install -r requirements.txt
cd backend
python generate_and_train.py   # Train model (once)
python app.py                   # Start API on :5050
```
Then open `frontend/index.html` in your browser.

## Credentials
| Username | Password | Role |
|---|---|---|
| admin | admin123 | Admin (full access) |
| user | user123 | User (bank-filtered) |

## Project Structure
```
fraud-detector/
├── backend/
│   ├── app.py                  # Flask REST API
│   ├── generate_and_train.py   # Data gen + model training
│   └── models/                 # Generated model artifacts
│       ├── fraud_model.pkl
│       ├── scaler.pkl
│       ├── customer_stats.json
│       ├── encoders.json
│       └── transactions.json
├── frontend/
│   ├── index.html
│   ├── style.css
│   └── app.js
├── requirements.txt
├── start.sh
├── start.bat
└── README.md
```

## ML Model Details

**Gradient Boosting Classifier** parameters:
- n_estimators: 200
- learning_rate: 0.05
- max_depth: 5
- subsample: 0.8

**Features used for prediction**:
1. `amount_zscore` — How many std deviations from customer's normal spend
2. `hour_flag` — Is this outside the customer's usual transaction hours?
3. `unusual_location` — Is location different from customer's common location?
4. `amount` — Raw transaction amount
5. `hour` — Hour of day (0–23)
6. `day_of_week` — Day (0=Monday)
7. `category_enc` — Encoded transaction category
8. `is_night` — Is it between 11pm–4am?

## API Endpoints
| Method | Endpoint | Auth | Description |
|---|---|---|---|
| POST | /api/login | None | Authenticate |
| GET | /api/banks | Any | List banks |
| GET | /api/customers | Any | Customer list |
| GET | /api/transactions | Any | Transaction list |
| GET | /api/stats | Any | Aggregate statistics |
| GET | /api/customer/:id/profile | Any | Customer profile |
| POST | /api/predict | Admin | Real-time ML prediction |
