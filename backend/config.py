"""
Lager Monitor – Konfiguration
Alle einstellbaren Parameter zentral verwaltet.
"""
import os
from pathlib import Path

ROOT = Path(__file__).parent.parent

# ── Modell ─────────────────────────────────────────────────────
MODEL_PATH  = ROOT / "YOLO" / "custom-items-cls.pt"
MAPPING_PATH = ROOT / "YOLO" / "classification_item_mapping.json"
CLS_CONFIDENCE = float(os.getenv("CLS_CONFIDENCE", "0.50"))
DEVICE = os.getenv("YOLO_DEVICE", "cpu")

# ── API ────────────────────────────────────────────────────────
HOST = os.getenv("HOST", "0.0.0.0")
PORT = int(os.getenv("PORT", "8000"))
_cors_origins = [
    origin.strip()
    for origin in os.getenv("CORS_ORIGINS", "").split(",")
    if origin.strip()
]
if "*" in _cors_origins:
    raise RuntimeError("CORS_ORIGINS must list explicit origins; '*' is not allowed")
CORS_ORIGINS = _cors_origins
ADMIN_TOKEN = os.getenv("ADMIN_TOKEN", "").strip()

# ── Webhook ────────────────────────────────────────────────────
ORDER_WEBHOOK_URL = os.getenv("ORDER_WEBHOOK_URL", "").strip()
ARTICLES_URL = os.getenv("ARTICLES_URL", "").strip()

# ── E-Mail ─────────────────────────────────────────────────────
SMTP_HOST = os.getenv("SMTP_HOST", "smtp.gmail.com")
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_USER = os.getenv("SMTP_USER", "").strip()
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "").strip()
SMTP_TO = os.getenv("SMTP_TO", "").strip()
MAIL_COMPANY_NAME = os.getenv("MAIL_COMPANY_NAME", "Unbekannte Firma").strip()
MAIL_SYSTEM_NAME = os.getenv("MAIL_SYSTEM_NAME", "Lagerverwaltung").strip()
