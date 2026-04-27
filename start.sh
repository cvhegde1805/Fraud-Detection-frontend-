#!/bin/bash
echo "================================================"
echo "  FraudShield — AI Fraud Detection System"
echo "================================================"

cd "$(dirname "$0")"

if ! command -v python3 &>/dev/null; then
  echo "ERROR: Python 3 required."; exit 1
fi

echo "[1/3] Installing dependencies..."
pip install -r requirements.txt -q

echo "[2/3] Training base model (runs once)..."
cd backend
python generate_and_train.py

echo "[3/3] Starting API on http://localhost:5050"
echo ""
echo "  Open:  frontend/index.html in your browser"
echo "  Login: admin/admin123 (full access) | user/user123"
echo ""
echo "  Data Studio: Import from Kaggle, URL, or file upload"
echo "               to retrain the ML model on your data!"
echo ""
python app.py
