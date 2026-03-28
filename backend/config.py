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
CORS_ORIGINS = os.getenv("CORS_ORIGINS", "*").split(",")

# ── Webhook ────────────────────────────────────────────────────
WEBHOOK_BASE = os.getenv(
    "WEBHOOK_BASE",
    "https://hook.eu1.make.celonis.com/79j69cp1aesv98zwozwgpduz86hk71rr?ItemCode="
)

# ── E-Mail ─────────────────────────────────────────────────────
SMTP_HOST = os.getenv("SMTP_HOST", "smtp.gmail.com")
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
