# Shelf Monitor - Baden Hackt 2026

Shelf Monitor is a Baden Hackt 2026 prototype for small businesses: a webcam watches shelf positions, a YOLOv11n-cls model detects visible products, and the FastAPI backend can trigger a reorder email with a CSV attachment when a product is missing across repeated scans.

## Demo

The demo video and model weights are kept out of the git tree because they are large binary assets. Use the portfolio demo video or attach the model/demo files through a GitHub Release when sharing a runnable snapshot.

## Architecture

```text
Webcam -> YOLOv11n-cls -> FastAPI -> reorder email with CSV
```

- **Frontend:** HTML, CSS and vanilla JavaScript for camera selection, scan controls and shelf setup.
- **Backend:** FastAPI endpoints for image analysis, product lookup, WebSocket updates and reorder emails.
- **Model:** Ultralytics YOLO classification model loaded from `YOLO/custom-items-cls.pt`.
- **Integrations:** Gmail SMTP for order emails and an optional Make/Celonis webhook for ERP-style article data.

## Requirements

- Python 3.11+
- Webcam or USB camera
- Gmail account with an app password if you want to send reorder emails
- Model weights at `YOLO/custom-items-cls.pt`

## Setup

```bash
git clone https://github.com/ahmojo/Badenhackt_KMU_Trifft_KI.git
cd Badenhackt_KMU_Trifft_KI
python -m venv .venv
.venv\Scripts\activate
pip install -r backend/requirements.txt
```

Copy the trained model file into:

```text
YOLO/custom-items-cls.pt
```

Then start the backend:

```bash
cd backend
python -m uvicorn main:app --host 0.0.0.0 --port 8000
```

Open:

```text
http://localhost:8000
```

On Windows, `start.bat` starts the app directly.

## First steps in the app

| Step | Action |
|---|---|
| Camera | Choose a camera from the list and start it. |
| Auto scan | Enable the auto-scan checkbox. |
| Shelves | Add shelf positions with product names. |
| Email | Enter Gmail SMTP settings if reorder emails should be sent. |

## Gmail setup

1. Enable two-factor authentication on the Google account.
2. Create an app password at <https://myaccount.google.com/apppasswords>.
3. Enter the Gmail address, app password, recipient, company name and system name in the app settings.

## Train custom products

Prepare training images like this:

```text
Training/
  ProductName_Screens/   # about 50 product photos in the real shelf environment
  Wand_Screens/          # empty shelf/background photos
```

Then run:

```bash
python prepare_and_train.py
```

The script writes the trained classifier to `YOLO/custom-items-cls.pt`. Restart the backend after training so the detector reloads the model.

## Project layout

```text
BadenHackt/
├── backend/
│   ├── main.py                 # API endpoints, email and webhook integration
│   ├── detector.py             # YOLO classification with tiled image regions
│   ├── config.py               # model, SMTP and webhook settings
│   └── requirements.txt
├── frontend/
│   ├── index.html              # browser UI
│   ├── app.js                  # camera, scan and order logic
│   └── style.css               # dark UI styling
├── YOLO/
│   ├── classification_item_mapping.json
│   └── custom-items-cls.pt     # local/release asset, ignored by git
├── prepare_and_train.py
└── start.bat
```

## API overview

Interactive docs are available locally at:

```text
http://localhost:8000/docs
```

| Method | Endpoint | Description |
|---|---|---|
| `POST` | `/analyse` | Analyse a camera frame with YOLO. |
| `GET` | `/health` | Return basic backend status. |
| `POST` | `/send-order-email` | Send a reorder email with a CSV attachment. |
| `GET` | `/load-articles` | Load article data from a webhook URL. |
| `WS` | `/ws` | Broadcast real-time detection/order updates. |

## License

MIT. See [LICENSE](LICENSE).
