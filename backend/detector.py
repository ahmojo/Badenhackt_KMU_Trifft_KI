"""
Multi-Object Detektor – Baden Hackt 2026
Primär:   YOLO-World  → erkennt mehrere Produkte gleichzeitig (Zero-Shot)
Fallback: YOLO-Cls    → klassifiziert ganzes Bild (einzelnes Produkt)
"""

import json
import cv2
import numpy as np
from pathlib import Path
from typing import Dict, List, Optional, Tuple

try:
    from ultralytics import YOLO
    ULTRALYTICS_OK = True
except ImportError:
    ULTRALYTICS_OK = False

from config import MODEL_PATH, MAPPING_PATH, CLS_CONFIDENCE, DEVICE

# Abwärtskompatibilität: CLS_MODEL zeigt auf MODEL_PATH
CLS_MODEL = MODEL_PATH

# ItemCode Mapping (Fallback, falls JSON-Datei nicht vorhanden)
ITEM_CODES: Dict[str, Dict[str, str]] = {
    "Badetuch":       {"item_code": "100089", "item_name": "Badetuch"},
    "Schokolade":     {"item_code": "100094", "item_name": "Schokolade"},
    "Jasskarten":     {"item_code": "100095", "item_name": "Jasskarten Deutsch"},
    "BMW_Ersatzteil": {"item_code": "100093", "item_name": "BMW Ersatzteil"},
}


def _load_mapping() -> Dict[str, dict]:
    """Lädt das Label-zu-ERP-Artikel-Mapping aus der JSON-Datei."""
    if MAPPING_PATH.exists():
        return json.loads(MAPPING_PATH.read_text(encoding="utf-8"))
    return {}


def _crop_center(frame: np.ndarray, scale: float = 0.84) -> np.ndarray:
    """Schneidet den mittleren Bereich eines Frames aus (reduziert Randstörungen)."""
    h, w = frame.shape[:2]
    cw, ch = max(1, int(w * scale)), max(1, int(h * scale))
    x1, y1 = (w - cw) // 2, (h - ch) // 2
    return frame[y1:y1+ch, x1:x1+cw]


def _enhance(frame: np.ndarray) -> np.ndarray:
    """Kontrast verbessern – hilft besonders bei schlechter Beleuchtung."""
    # LAB-Farbraum trennt Helligkeit von Farbe, damit CLAHE nur auf L wirkt
    lab = cv2.cvtColor(frame, cv2.COLOR_BGR2LAB)
    l, a, b = cv2.split(lab)
    l = cv2.createCLAHE(2.0, (8, 8)).apply(l)
    enh = cv2.cvtColor(cv2.merge((l, a, b)), cv2.COLOR_LAB2BGR)
    # leichtes Schärfen: Original minus geblurrte Version
    return cv2.addWeighted(enh, 1.12, cv2.GaussianBlur(enh, (0,0), 1.0), -0.12, 0)


def _make_detection(
    label: str,
    confidence: float,
    bbox: Optional[List[int]] = None,
    item_code: Optional[str] = None,
    item_name: Optional[str] = None,
) -> dict:
    info = ITEM_CODES.get(label, {})
    return {
        "label":      item_name or info.get("item_name", label),
        "yolo_label": label,
        "confidence": round(confidence, 3),
        "fill_level": 1.0,
        "item_code":  item_code or info.get("item_code"),
        "mapped":     bool(item_code or info.get("item_code")),
        "empty":      False,
        "bbox":       bbox,
    }


# ══════════════════════════════════════════════════════════════
class YOLODetector:
    """
    Tiled-Cls-Detektor:
    Bild wird in Regionen aufgeteilt (links, rechts, mitte, gesamt).
    Jede Region wird mit dem trainierten cls-Modell klassifiziert.
    So können mehrere Produkte gleichzeitig erkannt werden.
    """

    def __init__(self):
        self.cls_model = None
        self.mapping   = _load_mapping()
        self._load_models()

    def _load_models(self) -> None:
        """Lädt das YOLO-Klassifikationsmodell. Nutzt DEVICE aus der Konfiguration."""
        if not ULTRALYTICS_OK:
            print("[Detector] ultralytics fehlt – kein Modell geladen")
            return
        if CLS_MODEL.exists():
            try:
                self.cls_model = YOLO(str(CLS_MODEL))
                print(f"[Detector] Klassifikationsmodell geladen: {CLS_MODEL.name} (device={DEVICE})")
            except Exception as e:
                print(f"[Detector] Cls-Modell Fehler: {e}")
        else:
            print(f"[Detector] Kein Modell gefunden unter: {CLS_MODEL}")

    def reload_mapping(self) -> None:
        """Lädt das classification_item_mapping.json neu (ohne Neustart)."""
        self.mapping = _load_mapping()

    def detect(self, frame: np.ndarray,
               confidence: float = CLS_CONFIDENCE) -> List[dict]:
        """
        Gibt Liste von Erkennungen zurück.
        Mehrere Produkte gleichzeitig durch Tiling möglich.
        """
        if self.cls_model is not None:
            results = self._detect_tiled(frame, confidence)
            if results:
                return results

        return [{
            "label":      "Leer",
            "yolo_label": None,
            "confidence": 0.0,
            "fill_level": 0.0,
            "item_code":  None,
            "mapped":     False,
            "empty":      True,
            "bbox":       None,
        }]

    # ── Tiled Classification ───────────────────────────────────
    def _detect_tiled(self, frame: np.ndarray,
                      confidence: float) -> List[dict]:
        """
        Unterteilt das Bild in Regionen und klassifiziert jede einzeln.
        Gibt alle erkannten Produkte (mit Bounding Box) zurück.
        """
        h, w = frame.shape[:2]

        # Regionen: (x1, y1, x2, y2, name)
        # Ganzbild + Hälften + Drittel + Viertel (je mit Überlapp)
        regions = [
            # Ganzes Bild
            (0,           0, w,           h, "full"),
            # Hälften
            (0,           0, w//2,        h, "left-half"),
            (w//2,        0, w,           h, "right-half"),
            # Drittel (exakt)
            (0,           0, w//3,        h, "left-third"),
            (w//3,        0, 2*w//3,      h, "mid-third"),
            (2*w//3,      0, w,           h, "right-third"),
            # Drittel mit ~15% Überlapp
            (0,           0, int(w*0.42), h, "left-third+"),
            (int(w*0.29), 0, int(w*0.71), h, "mid-third+"),
            (int(w*0.58), 0, w,           h, "right-third+"),
            # Viertel (exakt) – für 4 Produkte nebeneinander
            (0,           0, w//4,        h, "q1"),
            (w//4,        0, w//2,        h, "q2"),
            (w//2,        0, 3*w//4,      h, "q3"),
            (3*w//4,      0, w,           h, "q4"),
            # Viertel mit ~20% Überlapp
            (0,           0, int(w*0.32), h, "q1+"),
            (int(w*0.18), 0, int(w*0.52), h, "q2+"),
            (int(w*0.48), 0, int(w*0.82), h, "q3+"),
            (int(w*0.68), 0, w,           h, "q4+"),
        ]

        best_per_label: dict = {}  # pro Label die beste Kachel merken

        for x1, y1, x2, y2, region_name in regions:
            tile = frame[y1:y2, x1:x2]
            if tile.size == 0:
                continue

            label, conf, names = self._classify_tile(tile)
            if label is None or conf < confidence:
                continue

            # Leer = Hintergrund erkannt, kein echtes Produkt → überspringen
            if label == "Leer":
                continue

            # von mehreren Kacheln mit gleichem Label nur die sicherste nehmen
            if label not in best_per_label or conf > best_per_label[label][0]:
                mapping_entry = self.mapping.get(label, {})
                item_code = mapping_entry.get("item_code") if mapping_entry.get("status") == "mapped" else None
                item_name = mapping_entry.get("item_name") or None  # None → _make_detection nutzt ITEM_CODES
                det = _make_detection(
                    label=label,
                    confidence=conf,
                    bbox=[x1, y1, x2 - x1, y2 - y1],
                    item_code=item_code,
                    item_name=item_name,
                )
                best_per_label[label] = (conf, det)

        detections = [v[1] for v in best_per_label.values()]
        labels = [d["label"] for d in detections]
        print(f"[Detector] {len(detections)} Produkt(e): {labels}")
        return detections

    def _classify_tile(
        self, tile: np.ndarray
    ) -> Tuple[Optional[str], float, Optional[dict]]:
        """Klassifiziert eine Bildregion, gibt (label, confidence, names) zurück."""
        # jede Kachel wird normal + kontrastverstärkt analysiert, Ergebnis wird gemittelt
        views = [tile, _enhance(tile)]
        agg, names, used = None, None, 0

        for view in views:
            try:
                r = self.cls_model.predict(
                    source=view, imgsz=224,
                    device=DEVICE, verbose=False,
                )[0]
            except Exception:
                continue
            if r.probs is None:
                continue
            scores = [float(s) for s in r.probs.data.tolist()]
            if agg is None:
                agg = [0.0] * len(scores)
            for i, s in enumerate(scores):
                agg[i] += s
            names = r.names
            used += 1

        if not agg or used == 0:
            return None, 0.0, None

        # Durchschnitt aus beiden Durchläufen → stabilere Ergebnisse
        avg = [s / used for s in agg]
        best_idx = max(range(len(avg)), key=lambda i: avg[i])
        return str(names[best_idx]), avg[best_idx], names

    # ── Fallback ohne Modelle ────────────────────────────────
    def _fallback_detect(self, frame: np.ndarray) -> List[dict]:
        """Einfache Helligkeits-basierte Füllstandsschätzung (kein Modell nötig)."""
        h, w = frame.shape[:2]
        out = []
        for r in range(2):
            for c in range(3):
                crop = frame[r*h//2:(r+1)*h//2, c*w//3:(c+1)*w//3]
                gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
                fill = min(1.0, gray.var() / (255**2) * 3 + (1 - gray.mean()/255) * 0.5)
                out.append({
                    "label": f"Zelle {r*3+c+1}", "yolo_label": None,
                    "confidence": 0.6, "fill_level": round(fill, 3),
                    "item_code": None, "mapped": False, "empty": fill < 0.1,
                    "bbox": [c*w//3, r*h//2, w//3, h//2],
                })
        return out
