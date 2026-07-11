# Projektdokumentation – Lager Monitor

**Baden Hackt 2026 · DATA UNIT AG**

---

## 1. Projektidee

Viele KMU verwalten ihren Lagerbestand noch manuell — Mitarbeitende schauen nach, zählen und bestellen per Hand. Das kostet Zeit, führt zu Fehlern und Lücken.

**Lager Monitor** löst das mit einer simplen Webcam und einem trainierten KI-Modell: Das System erkennt automatisch, welche Produkte im Regal stehen. Sobald etwas entnommen wird, löst es sofort eine Nachbestellung aus — ohne dass jemand etwas tun muss.

---

## 2. Wie die Erkennung funktioniert

### 2.1 Tiled Classification

Das Kamerabild wird in **17 überlappende Regionen** aufgeteilt:

```
┌─────────────────────────────────────────────────────┐
│                     Ganzes Bild                     │
├──────────────────────┬──────────────────────────────┤
│     Linke Hälfte     │        Rechte Hälfte         │
├────────┬─────────────┼──────────────┬───────────────┤
│ Links  │    Mitte    │    Rechts    │               │
├──┬──┬──┴──┬──┬───────┴──────┬──┬───┘               │
│Q1│Q2│ Q3  │Q4│  (+ Überlapp-Versionen für alle)    │
└──┴──┴─────┴──┴──────────────────────────────────────┘
```

Jede Region wird einzeln durch das YOLO-Modell klassifiziert. Das ermöglicht, **mehrere Produkte gleichzeitig** zu erkennen — auch wenn sie nebeneinander im Regal stehen.

Pro Klassifizierung wird das Bild zweimal durchs Modell geschickt: einmal normal, einmal kontrastverstärkt. Die Ergebnisse werden gemittelt, um Schwankungen zu reduzieren.

### 2.2 Klassen-Mapping

Das Modell gibt immer eine Klasse zurück (Softmax). Damit leere Regalbereiche nicht als Produkte erkannt werden, gibt es eine eigene Klasse **„Leer"**. Diese wird im Detektor herausgefiltert — sie taucht nie als Erkennung auf, sorgt aber dafür, dass der Hintergrund kein Produkt zugewiesen bekommt.

### 2.3 Presence Tracking

Die Bestelllogik läuft komplett im Browser:

```
1× Produkt erkannt  →  gilt als "bestätigt vorhanden"
3× nicht erkannt    →  gilt als "entnommen" → Bestellung
```

Der Zähler resettet sich bei jedem erfolgreichen Scan. So werden kurze Fehlerkennungen (z.B. durch Lichtveränderungen) automatisch ignoriert.

---

## 3. Systemarchitektur

```
┌──────────────────────────────────────────────────┐
│                  Browser (Frontend)               │
│                                                  │
│  ┌──────────┐  ┌──────────────┐  ┌────────────┐ │
│  │  Kamera  │  │ Regal-Ansicht│  │Einstellungen│ │
│  │  + Canvas│  │ + Bestellungen│  │+ E-Mail    │ │
│  └────┬─────┘  └──────────────┘  └────────────┘ │
│       │ JPEG alle 5s                              │
└───────┼──────────────────────────────────────────┘
        │ HTTP POST /analyse
        ▼
┌──────────────────────────────────────────────────┐
│                FastAPI Backend                    │
│                                                  │
│  ┌────────────────────────────────────────────┐  │
│  │              YOLO-Detektor                 │  │
│  │  17 Tiles → Klassifikation → Filter Leer  │  │
│  └────────────────────────────────────────────┘  │
│                                                  │
│  WebSocket → Live-Updates an alle Browser        │
└──────┬────────────────────────┬──────────────────┘
       │                        │
       ▼                        ▼
Make/Celonis Webhook      Gmail SMTP
(ERP-Bestellung)          (Bestellmail + CSV)
```

Webhook-Ziele, SMTP-Zugangsdaten und Empfänger werden ausschließlich über
Server-Umgebungsvariablen konfiguriert. Alle verändernden HTTP-Endpunkte
verlangen einen Bearer-Admin-Token; der Browser speichert diesen nur für die
aktuelle Sitzung. Die Artikel-API akzeptiert keine frei wählbare Ziel-URL.

---

## 4. KI-Modell

### 4.1 Basismodell

Als Grundlage dient **YOLOv11n-cls** von Ultralytics — ein schlankes Klassifikationsmodell mit ~1.5 Millionen Parametern. Es ist optimiert für CPU-Betrieb und schafft auf einem normalen Laptop mehrere Klassifikationen pro Sekunde.

### 4.2 Training

Das Modell wurde auf 5 Klassen feintrainiert:

| Klasse | Bilder | Zweck |
|---|---|---|
| Badetuch | ~93 | Produkt |
| BMW Ersatzteil | ~95 | Produkt |
| Jasskarten Deutsch | ~95 | Produkt |
| Schokolade | ~94 | Produkt |
| Leer | ~54 | Hintergrund / leeres Regal |

Trainingsdaten wurden direkt in der realen Einsatzumgebung aufgenommen (vor dem echten Holzregal), um Domain-Shift zu vermeiden. Pro Klasse wurden Bilder in verschiedenen Winkeln, Lichtverhältnissen und Positionen erfasst.

**Trainingsparameter:**
- Epochen: max. 60, EarlyStopping nach 15 ohne Verbesserung
- Bildgrösse: 224×224 px
- Batch-Grösse: 16
- Augmentierung: aktiviert
- Gerät: CPU (keine GPU nötig)

### 4.3 Warum Klassifikation statt Detection?

Klassische Object Detection (Bounding Box) braucht annotierte Trainingsdaten — d.h. für jedes Bild müssen Boxen gezeichnet werden. Das ist zeitaufwändig. Durch den Tiling-Ansatz kann das viel einfachere **Classification**-Modell genutzt werden: Bilder einfach in Ordner sortieren und trainieren.

---

## 5. Bestellprozess

### 5.1 Automatischer Trigger (Echtzeit)

Sobald ein Produkt als entnommen gilt:

1. Toast-Meldung im Browser: *„Produkt X entnommen"*
2. Eintrag in der Bestellliste (mit Zeitstempel)
3. HTTP-GET an Make/Celonis Webhook mit ArtikelNr als Parameter
4. E-Mail an konfigurierten Empfänger mit CSV-Anhang (wenn Gmail konfiguriert)

### 5.2 Manuelle Bestellung

Per Klick auf *E-Mail senden* oder *CSV exportieren* können offene Bestellungen jederzeit manuell versendet/exportiert werden.

### 5.3 Automatischer Bestellplaner

Optional kann ein zeitbasierter Planer aktiviert werden, der alle N Stunden eine Sammelbestellung auslöst — unabhängig von der Kamereerkennung.

---

## 6. Einschränkungen

- Das Modell erkennt nur die Produkte, auf die es trainiert wurde. Neue Produkte müssen nachtrainiert werden.
- Die Erkennung hängt stark von gleichbleibenden Lichtverhältnissen ab.
- Pro Kamerawinkel sollte ein eigenes Modell oder Trainingsdatensatz verwendet werden.
- Das System erkennt ob ein Produkt **sichtbar** ist — nicht wie viele Exemplare noch vorhanden sind.

---

## 7. Weiterentwicklungsmöglichkeiten

- **Mengenerkennung:** Tiefenkamera oder Gewichtssensor für genauen Füllstand
- **Mehrere Kameras:** Pro Regal eine Kamera, zentrale Verwaltung
- **Mobile App:** Push-Benachrichtigungen statt E-Mail
- **Direktanbindung ERP:** SAP Business One API statt Webhook-Umweg
- **Benutzerrollen:** Admin / Einkauf / Lager mit unterschiedlichen Rechten

---

*Baden Hackt 2026 · DATA UNIT AG*
