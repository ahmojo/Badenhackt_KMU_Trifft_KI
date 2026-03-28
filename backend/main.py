"""
KI Lagerhaltung – FastAPI Backend
Baden Hackt 2026 · DATA UNIT AG
"""

import io
import csv
import json
import asyncio
import aiohttp
import smtplib
import numpy as np
import cv2

from datetime import datetime
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.mime.application import MIMEApplication
from fastapi import FastAPI, File, UploadFile, WebSocket, WebSocketDisconnect, Query, Body, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from typing import List, Optional
from pathlib import Path

from detector import YOLODetector
from config import WEBHOOK_BASE, SMTP_HOST, SMTP_PORT, CORS_ORIGINS

# ── App ────────────────────────────────────────────────────────
app = FastAPI(
    title="Lager Monitor API",
    version="1.0.0",
    description="""
## KI-gestützte Lagerhaltung – Baden Hackt 2026

Echtzeit-Produkterkennung mit YOLOv11n-cls und automatischer Nachbestellung.

### Funktionsweise
- **POST /analyse** – Bild analysieren, Produkte erkennen
- **GET /health** – Systemstatus prüfen
- **POST /send-order-email** – Bestellung per Gmail senden
- **WebSocket /ws** – Echtzeit-Updates für alle Clients

Swagger UI verfügbar unter `/docs`
    """,
)


@app.on_event("startup")
async def startup_event():
    """Detector beim Start laden damit die Meldungen sofort erscheinen."""
    get_detector()
    print("[Backend] Detector geladen und bereit.")

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── Serve frontend ─────────────────────────────────────────────
FRONTEND = Path(__file__).parent.parent / "frontend"

@app.get("/")
async def root():
    return FileResponse(str(FRONTEND / "index.html"))

@app.get("/style.css")
async def css():
    return FileResponse(str(FRONTEND / "style.css"), media_type="text/css")

@app.get("/app.js")
async def js():
    return FileResponse(str(FRONTEND / "app.js"), media_type="application/javascript")

# ── YOLO Detector (lazy loaded) ────────────────────────────────
detector: Optional[YOLODetector] = None
articles_cache: List[dict] = []
ws_clients: List[WebSocket] = []

def get_detector() -> YOLODetector:
    global detector
    if detector is None:
        detector = YOLODetector()
    return detector

# ── WebSocket ──────────────────────────────────────────────────
@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket):
    await ws.accept()
    ws_clients.append(ws)
    try:
        while True:
            await asyncio.sleep(30)
            try:
                await ws.send_json({"type": "ping"})
            except Exception:
                break
    except WebSocketDisconnect:
        pass
    finally:
        if ws in ws_clients:
            ws_clients.remove(ws)

async def broadcast(msg: dict):
    dead = []
    for client in ws_clients:
        try:
            await client.send_json(msg)
        except Exception:
            dead.append(client)
    for d in dead:
        ws_clients.remove(d)

# ── Image Analysis ─────────────────────────────────────────────

# Tracks last known detection per shelf to avoid duplicate orders
_last_detection: dict = {}

@app.post("/analyse")
async def analyse_image(
    image: UploadFile = File(...),
    confidence: float = Query(0.5, ge=0.1, le=0.95),
    shelf_id: str = Query("", description="Optionale Regal-ID für Zuordnung")
):
    """
    Nimmt einen JPEG-Frame entgegen und führt YOLO-Klassifikation aus.

    - Erkanntes Produkt → fill_level = 1.0 (Regal hat Ware)
    - Nichts erkannt    → fill_level = 0.0 (Regal leer)

    Das Bild wird in 17 überlappende Regionen aufgeteilt (Tiled Classification),
    sodass mehrere Produkte gleichzeitig erkannt werden können.

    Args:
        image: JPEG-Bilddatei als Multipart-Upload
        confidence: YOLO-Konfidenz-Schwellwert (0.1–0.95, Standard: 0.5)
        shelf_id: Optionale Regal-ID für die Zuordnung der Erkennung

    Returns:
        JSON mit Liste der erkannten Produkte inkl. Label, Konfidenz, Item-Code
    """
    raw = await image.read()
    arr = np.frombuffer(raw, dtype=np.uint8)
    frame = cv2.imdecode(arr, cv2.IMREAD_COLOR)

    if frame is None:
        raise HTTPException(status_code=400, detail="Ungültiges Bild – konnte nicht dekodiert werden.")

    det = get_detector()
    detections = det.detect(frame, confidence=confidence)

    # shelf_id allen Detektionen zuweisen
    for d in detections:
        d["shelf_id"] = shelf_id or None

    await broadcast({"type": "detection", "detections": detections})
    return {"detections": detections}


async def _trigger_order(item_code: str, item_name: str, shelf_id: str = ""):
    """Sendet Bestellung an Make/Celonis Webhook."""
    import urllib.parse
    url = WEBHOOK_BASE + urllib.parse.quote(item_code)
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(url, timeout=aiohttp.ClientTimeout(total=10)) as resp:
                body = await resp.text()
                await broadcast({
                    "type": "order_sent",
                    "order": {
                        "product_code": item_code,
                        "product_name": item_name,
                        "status": "sent" if resp.status == 200 else "error",
                        "http_status": resp.status,
                    }
                })
    except Exception as e:
        await broadcast({"type": "order_error", "message": str(e)})

# ── Product Lookup ─────────────────────────────────────────────
@app.get("/product")
async def product_lookup(q: str):
    """Search cached articles by code or name."""
    q_lower = q.lower()
    results = [
        a for a in articles_cache
        if q_lower in (a.get("ItemCode") or "").lower()
        or q_lower in (a.get("ItemName") or "").lower()
    ]
    if results:
        return results[0]
    return None

# ── Load Articles from ERP Webhook ────────────────────────────
@app.get("/load-articles")
async def load_articles(url: str):
    """Fetch all articles from Make/Celonis webhook and cache them."""
    global articles_cache
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(url, timeout=aiohttp.ClientTimeout(total=15)) as resp:
                data = await resp.json(content_type=None)
                if isinstance(data, list):
                    articles_cache = data
                elif isinstance(data, dict) and "value" in data:
                    articles_cache = data["value"]
                elif isinstance(data, dict) and "articles" in data:
                    articles_cache = data["articles"]
                else:
                    articles_cache = [data]
        await broadcast({"type": "articles_loaded", "articles": articles_cache})
        return {"articles": articles_cache, "count": len(articles_cache)}
    except Exception as e:
        return {"error": str(e), "articles": [], "count": 0}

# ── Mapping reload ─────────────────────────────────────────────
@app.post("/reload-mapping")
async def reload_mapping():
    """Lädt classification_item_mapping.json neu ohne Neustart."""
    det = get_detector()
    det.reload_mapping()
    return {"status": "ok", "mapping": det.mapping}

# ── Order E-Mail mit CSV-Anhang ────────────────────────────────
@app.post("/send-order-email")
async def send_order_email(payload: dict = Body(...)):
    """Generiert eine Bestell-CSV und sendet sie per E-Mail."""
    orders   = payload.get("orders", [])
    cfg      = payload.get("email_config", {})

    if not orders:
        return {"status": "error", "message": "Keine Bestellungen vorhanden"}

    smtp_host    = cfg.get("smtp_host", SMTP_HOST)
    smtp_port    = int(cfg.get("smtp_port", SMTP_PORT))
    smtp_user    = cfg.get("smtp_user", "").strip()
    smtp_pass    = cfg.get("smtp_pass", "").strip()
    smtp_to      = cfg.get("smtp_to",   "").strip()
    company_name = cfg.get("company_name", "").strip() or "Unbekannte Firma"
    system_name  = cfg.get("system_name",  "").strip() or "Lagerverwaltung"

    if not smtp_user or not smtp_to:
        return {"status": "error",
                "message": "E-Mail nicht konfiguriert (Absender/Empfänger fehlt)"}

    # CSV generieren
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["ArtikelNr","Artikelname","Nachbestellmenge",
                     "Aktueller Bestand","Mindestbestand","Regalposition","Datum"])
    now_str = datetime.now().strftime("%d.%m.%Y %H:%M")
    for o in orders:
        writer.writerow([
            o.get("product_code", ""),
            o.get("product_name", ""),
            o.get("reorder_qty", 5),
            o.get("current_stock", 0),
            o.get("min_stock", 3),
            o.get("shelf_name", ""),
            now_str,
        ])
    csv_bytes = buf.getvalue().encode("utf-8-sig")   # BOM für Excel

    # E-Mail aufbauen
    msg = MIMEMultipart()
    msg["From"]    = smtp_user
    msg["To"]      = smtp_to
    msg["Subject"] = (f"Nachbestellung – {len(orders)} Artikel · "
                      f"{datetime.now().strftime('%d.%m.%Y')} · {company_name}")

    lines = "\n".join(
        f"  • {o.get('product_name','?')} (Nr. {o.get('product_code','?')}) "
        f"· Bestand: {o.get('current_stock','?')}% | Mindest: {o.get('min_stock','?')}% "
        f"| Regal: {o.get('shelf_name','?')}"
        for o in orders
    )
    body = (
        f"Automatische Bestellbenachrichtigung\n"
        f"{system_name} · {company_name}\n\n"
        f"Folgende {len(orders)} Artikel müssen nachbestellt werden:\n\n"
        f"{lines}\n\n"
        f"Die vollständige Bestellliste befindet sich im CSV-Anhang.\n\n"
        f"Datum: {now_str}\n"
    )
    msg.attach(MIMEText(body, "plain", "utf-8"))

    fname = f"bestellung_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
    att = MIMEApplication(csv_bytes, _subtype="csv")
    att.add_header("Content-Disposition", "attachment", filename=fname)
    msg.attach(att)

    try:
        with smtplib.SMTP(smtp_host, smtp_port, timeout=10) as srv:
            srv.starttls()
            srv.login(smtp_user, smtp_pass)
            srv.send_message(msg)
        return {"status": "ok", "message": f"E-Mail gesendet an {smtp_to}"}
    except Exception as e:
        return {"status": "error", "message": str(e)}


# ── Health ─────────────────────────────────────────────────────
@app.get("/health")
async def health():
    return {
        "status": "ok",
        "articles_cached": len(articles_cache),
        "ws_clients": len(ws_clients),
        "detector_loaded": detector is not None
    }
