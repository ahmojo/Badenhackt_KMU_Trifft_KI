"""
Prepare dataset + train YOLO Classification model
Baden Hackt 2026 - DATA UNIT AG
Kombiniert alte (Full/) und neue (*_Screens/) Bilder
"""

import shutil
import random
from pathlib import Path

ROOT    = Path(__file__).parent
TRAIN   = ROOT / "Training"
DATASET = TRAIN / "dataset_cls"
YOLO_DIR = ROOT / "YOLO"

# ── Quell-Ordner je Klasse ─────────────────────────────────────
# Format: { "Klassenname": [Ordner1, Ordner2, ...] }
SOURCES = {
    "Badetuch":       [
        TRAIN / "Badetuch_Screens",
    ],
    "BMW_Ersatzteil": [
        TRAIN / "BMW_Ersatzteil_Screens",
    ],
    "Jasskarten":     [
        TRAIN / "Jasskarten_Deutsch_Screens",
    ],
    "Schokolade":     [
        TRAIN / "Schokolade_Screens",
    ],
    "Leer":           [
        TRAIN / "Wand_Screens",
    ],
}

# Zusätzlich: alte Full/-Bilder nach Dateiname sortieren
FULL_DIR = TRAIN / "Full"

def get_class_from_filename(name: str):
    n = name.lower()
    if n.startswith("222") or n.startswith("screenshot"):
        return "Badetuch"
    if n.startswith("3333"):
        return "BMW_Ersatzteil"
    if n.startswith("3432"):
        return "Jasskarten"
    if n.startswith("344345"):
        return "Schokolade"
    return None

# ── Step 1: Bilder sammeln ─────────────────────────────────────
print("[1/3] Sammle Bilder aus allen Quellen...")

buckets: dict[str, list[Path]] = {k: [] for k in SOURCES}
EXTS = {".png", ".jpg", ".jpeg", ".webp"}

# Neue Ordner (exakt nach Klasse sortiert)
for cls, folders in SOURCES.items():
    for folder in folders:
        if not folder.exists():
            print(f"  [WARN] Ordner nicht gefunden: {folder}")
            continue
        imgs = [f for f in folder.iterdir() if f.suffix.lower() in EXTS]
        buckets[cls].extend(imgs)

# Alte Full/-Bilder ergänzen (falls vorhanden)
if FULL_DIR.exists():
    for img in FULL_DIR.iterdir():
        if img.suffix.lower() not in EXTS:
            continue
        cls = get_class_from_filename(img.name)
        if cls and cls in buckets:
            buckets[cls].append(img)

for cls, imgs in buckets.items():
    # Duplikate nach Dateiname entfernen
    seen = set()
    unique = []
    for img in imgs:
        if img.name not in seen:
            seen.add(img.name)
            unique.append(img)
    buckets[cls] = unique
    print(f"  {cls}: {len(unique)} Bilder")

total = sum(len(v) for v in buckets.values())
print(f"  Gesamt: {total} Bilder")

# ── Step 2: Train/Val Split ────────────────────────────────────
print("\n[2/3] Erstelle Train/Val Split (80/20)...")

if DATASET.exists():
    import subprocess
    subprocess.run(
        ["powershell", "-Command", f"Remove-Item -Recurse -Force '{DATASET}'"],
        capture_output=True
    )
    if DATASET.exists():
        shutil.rmtree(DATASET)

for cls, imgs in buckets.items():
    random.shuffle(imgs)
    split      = int(len(imgs) * 0.8)
    train_imgs = imgs[:split]
    val_imgs   = imgs[split:]

    (DATASET / "train" / cls).mkdir(parents=True, exist_ok=True)
    (DATASET / "val"   / cls).mkdir(parents=True, exist_ok=True)

    for i, img in enumerate(train_imgs):
        dst = DATASET / "train" / cls / f"{cls}_{i:04d}{img.suffix}"
        shutil.copy(img, dst)
    for i, img in enumerate(val_imgs):
        dst = DATASET / "val" / cls / f"{cls}_val_{i:04d}{img.suffix}"
        shutil.copy(img, dst)

    print(f"  {cls}: {len(train_imgs)} train, {len(val_imgs)} val")

# ── Step 3: Training ───────────────────────────────────────────
print("\n[3/3] Starte YOLO11 Training (CPU)...")

try:
    from ultralytics import YOLO

    model = YOLO("yolo11n-cls.pt")

    results = model.train(
        data=str(DATASET),
        epochs=60,
        imgsz=224,
        batch=16,
        device="cpu",
        workers=2,
        patience=15,
        augment=True,
        project=str(YOLO_DIR / "runs"),
        name="cls_v2",
        exist_ok=True,
        verbose=True,
    )

    best_src = YOLO_DIR / "runs" / "cls_v2" / "weights" / "best.pt"
    best_dst = YOLO_DIR / "custom-items-cls.pt"

    if best_src.exists():
        shutil.copy(best_src, best_dst)
        print(f"\n[OK] Neues Modell gespeichert: {best_dst}")
    else:
        print(f"\n[WARN] best.pt nicht gefunden unter {best_src}")

    print("\n=== Training abgeschlossen! ===")
    print(f"Starte das Backend neu um das neue Modell zu laden.")

except ImportError:
    print("[FEHLER] ultralytics nicht installiert -> pip install ultralytics")
except Exception as e:
    print(f"[FEHLER] {e}")
    raise
