# Lager Monitor — KMU trifft KI

**Baden Hackt 2026 · DATA UNIT AG**

> KI-gestützte Lagerüberwachung: Kamera erkennt Produkte, meldet Entnahmen und bestellt automatisch nach.

---

## Was macht das System?

Eine Webcam filmt das Regal. Das trainierte YOLO-Modell erkennt, welche Produkte gerade sichtbar sind. Fehlt ein Produkt in mehreren aufeinanderfolgenden Scans, löst das System automatisch eine Nachbestellung aus — per ERP-Webhook und Gmail-E-Mail mit CSV-Anhang.

```
Kamera filmt Regal
       ↓
YOLO erkennt Produkte (17 Bildregionen)
       ↓
Produkt mehrmals weg?
       ↓
Bestellung → Webhook (Make / Celonis) + Gmail
```

---

## Voraussetzungen

- Python 3.11+
- Webcam oder USB-Kamera
- Gmail-Konto mit [App-Passwort](https://myaccount.google.com/apppasswords) (für E-Mail-Versand)

---

## Installation

### 1. Repo klonen

```bash
git clone https://github.com/ahmojo/Badenhackt_KMU_Trifft_KI.git
cd Badenhackt_KMU_Trifft_KI
```

### 2. Abhängigkeiten installieren

```bash
pip install -r backend/requirements.txt
```

### 3. Backend starten

```bash
cd backend
python -m uvicorn main:app --host 0.0.0.0 --port 8000
```

Unter Windows einfach `start.bat` doppelklicken.

### 4. App im Browser öffnen

```
http://localhost:8000
```

---

## Erste Schritte in der App

| Schritt | Was tun |
|---|---|
| **1. Kamera** | Kamera aus Liste wählen → *Starten* |
| **2. Auto-Scan** | Checkbox *Auto-Scan (5s)* aktivieren |
| **3. Regale** | *+ Position* → Name und Produkt eingeben |
| **4. E-Mail** | Gmail-Einstellungen ausfüllen (s. unten) |

---

## Gmail für automatische Bestellmails einrichten

1. Google-Konto → **Sicherheit** → 2-Faktor-Authentifizierung aktivieren
2. [myaccount.google.com/apppasswords](https://myaccount.google.com/apppasswords) → App-Passwort erstellen
3. In der App unter *Einstellungen → E-Mail (Gmail)*:

| Feld | Wert |
|---|---|
| Gmail-Adresse | deine@gmail.com |
| App-Passwort | 16-stelliger Code (z.B. `abcd efgh ijkl mnop`) |
| Empfänger | einkauf@firma.ch |
| Firmenname | z.B. DATA UNIT AG |
| System-Name | z.B. Lager Monitor |

---

## Eigene Produkte hinzufügen

Neue Produkte lassen sich mit dem Trainingsskript einlernen:

```
Training/
  MeinProdukt_Screens/    ← ~50 Fotos des Produkts (vor echtem Regal!)
  Wand_Screens/           ← Fotos des leeren Regals (Hintergrund)
```

Dann:

```bash
python prepare_and_train.py
```

Das neue Modell wird automatisch unter `YOLO/custom-items-cls.pt` gespeichert. Backend neu starten damit es geladen wird.

**Tipp:** Fotos immer vor dem echten Einsatzort aufnehmen (gleiches Regal, gleiche Lichtverhältnisse) — sonst erkennt das Modell die Produkte nur in der Testumgebung korrekt.

---

## Projektstruktur

```
BadenHackt/
├── backend/
│   ├── main.py                 # API-Endpunkte, E-Mail, Webhook
│   ├── detector.py             # YOLO-Erkennung mit Tiling
│   ├── config.py               # Pfade, SMTP, Webhook
│   └── requirements.txt
├── frontend/
│   ├── index.html              # Oberfläche
│   ├── app.js                  # Kamera, Scan, Bestelllogik
│   └── style.css               # Dark-Theme
├── YOLO/
│   └── custom-items-cls.pt     # Trainiertes Modell
├── prepare_and_train.py        # Trainingsskript
├── start.bat                   # Windows Schnellstart
└── Bildschirmaufnahme *.mp4    # Demo-Video
```

---

## Technologien

| Komponente | Technologie |
|---|---|
| KI-Modell | YOLOv11n-cls (Ultralytics) |
| Backend | FastAPI + Python |
| Echtzeit | WebSocket |
| Bildverarbeitung | OpenCV |
| E-Mail | Gmail SMTP via smtplib |
| ERP-Anbindung | Make / Celonis Webhook |
| Frontend | HTML · CSS · Vanilla JS |

---

## API-Übersicht

Interaktive Dokumentation: **http://localhost:8000/docs**

| Methode | Endpunkt | Beschreibung |
|---|---|---|
| `POST` | `/analyse` | Kamerabild analysieren |
| `GET` | `/health` | Systemstatus |
| `POST` | `/send-order-email` | Bestellmail mit CSV senden |
| `GET` | `/load-articles` | Artikel aus ERP laden |
| `WS` | `/ws` | Echtzeit-Updates |

---

*Baden Hackt 2026 · DATA UNIT AG*
