@echo off
echo ================================================
echo   FraudShield - AI Fraud Detection System
echo ================================================
cd /d "%~dp0"
echo [1/3] Installing dependencies...
pip install -r requirements.txt -q
echo [2/3] Training base model...
cd backend
python generate_and_train.py
echo [3/3] Starting API on http://localhost:5050
echo.
echo   Open:  frontend\index.html in your browser
echo   Login: admin/admin123 or user/user123
echo   Data Studio: Retrain model with Kaggle or URL datasets!
echo.
python app.py
