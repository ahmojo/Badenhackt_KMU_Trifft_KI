/* ============================================================
   Lager Monitor – Frontend
   Baden Hackt 2026 · DATA UNIT AG
   ============================================================ */

const API = 'http://localhost:8000';
let ws = null;
let stream = null;
let autoAnalyseTimer = null;
let shelfData = [];
let orders = [];
let articles = [];

// ── DOM refs ─────────────────────────────────────────────────
const video         = document.getElementById('video-feed');
const canvas        = document.getElementById('overlay-canvas');
const ctx           = canvas.getContext('2d');
const placeholder   = document.getElementById('video-placeholder');
const camSelect     = document.getElementById('camera-select');
const btnStart      = document.getElementById('btn-start-cam');
const btnStop       = document.getElementById('btn-stop-cam');
const btnSnap       = document.getElementById('btn-snapshot');
const autoChk       = document.getElementById('auto-analyse');
const analyseStatus = document.getElementById('analyse-status');
const shelfGrid     = document.getElementById('shelf-grid');
const shelfHint     = document.getElementById('shelf-hint');
const ordersList    = document.getElementById('orders-list');
const orderCount    = document.getElementById('order-count');
const statusDot     = document.getElementById('status-dot');
const statusText    = document.getElementById('status-text');

// ── INIT ─────────────────────────────────────────────────────
window.addEventListener('load', () => {
  loadLocalData();
  listCameras();
  connectWebSocket();
  renderShelfGrid();
  renderOrders();
  setupSliders();
  setupModal();
});

// ── WEBSOCKET ─────────────────────────────────────────────────
function connectWebSocket() {
  try {
    ws = new WebSocket('ws://localhost:8000/ws');
    ws.onopen = () => {
      setStatus('online', 'Verbunden');
    };
    ws.onclose = () => {
      setStatus('offline', 'Getrennt');
      setTimeout(connectWebSocket, 5000);
    };
    ws.onerror = () => {
      setStatus('offline', 'Nicht erreichbar');
    };
    ws.onmessage = (e) => {
      const msg = JSON.parse(e.data);
      handleServerMessage(msg);
    };
  } catch {
    setStatus('offline', 'Nicht erreichbar');
  }
}

function handleServerMessage(msg) {
  switch (msg.type) {
    case 'detection':
      renderDetections(msg.detections);
      break;
    case 'order_sent':
      addOrder(msg.order);
      toast(`Bestellung gesendet: ${msg.order.product_name}`, 'success');
      break;
    case 'order_error':
      toast(`Bestellfehler: ${msg.message}`, 'error');
      break;
    case 'articles_loaded':
      articles = msg.articles;
      toast(`${articles.length} Artikel geladen`, 'info');
      break;
  }
}

// ── CAMERA ────────────────────────────────────────────────────
async function listCameras() {
  try {
    await navigator.mediaDevices.getUserMedia({ video: true });
    const devices = await navigator.mediaDevices.enumerateDevices();
    const cams = devices.filter(d => d.kind === 'videoinput');
    camSelect.innerHTML = '<option value="">Kamera wählen...</option>';
    cams.forEach(c => {
      const opt = document.createElement('option');
      opt.value = c.deviceId;
      opt.textContent = c.label || `Kamera ${camSelect.options.length}`;
      camSelect.appendChild(opt);
    });
    if (cams.length === 1) camSelect.selectedIndex = 1;
  } catch (err) {
    toast('Kamera-Zugriff verweigert', 'error');
  }
}

btnStart.addEventListener('click', async () => {
  const deviceId = camSelect.value;
  const constraints = {
    video: deviceId ? { deviceId: { exact: deviceId } } : { facingMode: 'environment' },
    audio: false
  };
  try {
    stream = await navigator.mediaDevices.getUserMedia(constraints);
    video.srcObject = stream;
    placeholder.style.display = 'none';
    btnStart.disabled = true;
    btnStop.disabled = false;
    btnSnap.disabled = false;
    resizeCanvas();
  } catch (err) {
    toast('Kamera konnte nicht gestartet werden', 'error');
  }
});

btnStop.addEventListener('click', () => {
  if (stream) { stream.getTracks().forEach(t => t.stop()); stream = null; }
  video.srcObject = null;
  placeholder.style.display = 'flex';
  clearCanvas();
  btnStart.disabled = false;
  btnStop.disabled = true;
  btnSnap.disabled = true;
  stopAutoAnalyse();
});

btnSnap.addEventListener('click', () => captureAndAnalyse());


autoChk.addEventListener('change', () => {
  if (autoChk.checked) startAutoAnalyse();
  else stopAutoAnalyse();
});

function startAutoAnalyse() {
  // alle 5 Sekunden ein Bild schiessen und ans Backend schicken
  autoAnalyseTimer = setInterval(captureAndAnalyse, 5000);
}
function stopAutoAnalyse() {
  clearInterval(autoAnalyseTimer);
  autoAnalyseTimer = null;
}

async function captureAndAnalyse() {
  if (!stream) return;
  resizeCanvas();
  const snap = document.createElement('canvas');
  snap.width  = video.videoWidth;
  snap.height = video.videoHeight;
  snap.getContext('2d').drawImage(video, 0, 0);

  analyseStatus.textContent = 'Scannt...';
  analyseStatus.className = 'analyse-running';

  const blob = await new Promise(r => snap.toBlob(r, 'image/jpeg', 0.85));
  const conf = document.getElementById('yolo-conf').value / 100;
  const activeShelf = shelfData.find(s => s._active);
  const shelfId = activeShelf ? String(activeShelf.id) : '';
  const url = `${API}/analyse?confidence=${conf}${shelfId ? `&shelf_id=${shelfId}` : ''}`;
  const fd = new FormData();
  fd.append('image', blob, 'frame.jpg');

  try {
    const resp = await fetch(url, { method: 'POST', body: fd });
    if (!resp.ok) throw new Error(resp.statusText);
    const result = await resp.json();
    renderDetections(result.detections);
    showDetectionResult(result.detections);
    checkStockLevels(result.detections);
    const found = result.detections.filter(d => !d.empty);
    if (found.length > 0) {
      const labels = found.map(d => `${d.label} (${Math.round(d.confidence * 100)}%)`).join(', ');
      analyseStatus.textContent = `${labels}`;
      analyseStatus.className = 'analyse-done';
    } else {
      analyseStatus.textContent = 'Kein Produkt erkannt';
      analyseStatus.className = 'analyse-error';
    }
  } catch (err) {
    analyseStatus.textContent = 'Backend nicht erreichbar';
    analyseStatus.className = 'analyse-error';
    demoDetect();
  }
}

function showDetectionResult(detections) {
  const badges = document.getElementById('detection-badges');
  badges.innerHTML = '';
  if (!detections || detections.length === 0) return;

  const emptyDets = detections.filter(d => d.empty);
  const foundDets = detections.filter(d => !d.empty);

  if (emptyDets.length > 0 && foundDets.length === 0) {
    const badge = document.createElement('div');
    badge.className = 'det-badge det-empty';
    badge.textContent = 'Kein Produkt erkannt';
    badges.appendChild(badge);
    return;
  }

  foundDets.forEach(d => {
    const badge = document.createElement('div');
    badge.className = 'det-badge det-found';
    badge.textContent = `${d.label}  ${Math.round(d.confidence * 100)}%`;
    badges.appendChild(badge);
  });
}

function demoDetect() {
  const fake = shelfData.map(s => ({
    label: s.product_name || 'Unbekannt',
    confidence: Math.random() * 0.4 + 0.55,
    fill_level: Math.random(),
    shelf_id: s.id,
    bbox: null
  }));
  renderDetections(fake);
  checkStockLevels(fake);
}

// ── CANVAS OVERLAY ────────────────────────────────────────────
function resizeCanvas() {
  canvas.width  = video.videoWidth  || video.clientWidth;
  canvas.height = video.videoHeight || video.clientHeight;
}

function clearCanvas() {
  ctx.clearRect(0, 0, canvas.width, canvas.height);
}

function renderDetections(detections) {
  clearCanvas();
  const badges = document.getElementById('detection-badges');
  badges.innerHTML = '';
  if (!detections || detections.length === 0) return;

  detections.forEach(d => {
    if (d.bbox && canvas.width > 0) {
      const [x, y, w, h] = d.bbox;
      const scaleX = canvas.width  / (video.videoWidth  || 1);
      const scaleY = canvas.height / (video.videoHeight || 1);
      const color = fillColor(d.fill_level);

      ctx.strokeStyle = color;
      ctx.lineWidth = 2;
      ctx.strokeRect(x * scaleX, y * scaleY, w * scaleX, h * scaleY);

      ctx.fillStyle = color + 'cc';
      ctx.fillRect(x * scaleX, y * scaleY - 20, 120, 20);
      ctx.fillStyle = '#fff';
      ctx.font = '11px Inter, Segoe UI';
      ctx.fillText(`${d.label} ${Math.round((d.fill_level||0)*100)}%`, x * scaleX + 4, y * scaleY - 5);
    }

    const badge = document.createElement('div');
    badge.className = 'det-badge';
    badge.textContent = `${d.label} · ${Math.round((d.confidence||0)*100)}%`;
    badges.appendChild(badge);
  });
}

function fillColor(level) {
  if (level === undefined || level === null) return '#7d8590';
  if (level < 0.2) return '#f43f5e';
  if (level < 0.4) return '#f59e0b';
  return '#22c55e';
}

// ── SHELF GRID ────────────────────────────────────────────────
function renderShelfGrid() {
  shelfGrid.innerHTML = '';
  if (shelfData.length === 0) {
    shelfHint.style.display = 'block';
    return;
  }
  shelfHint.style.display = 'none';
  shelfData.forEach(s => {
    const cell = createShelfCell(s);
    shelfGrid.appendChild(cell);
  });
}

function createShelfCell(s) {
  const div = document.createElement('div');
  div.className = `shelf-cell ${s.status || 'unknown'}`;
  div.dataset.id = s.id;
  const pct = Math.round((s.fill_level ?? 0) * 100);
  const clr = s.status === 'empty' ? 'var(--danger)'
            : s.status === 'low'   ? 'var(--warning)'
            : s.status === 'full'  ? 'var(--success)'
            :                        'var(--text-muted)';
  div.innerHTML = `
    <span class="shelf-icon">${statusIcon(s.status)}</span>
    <div class="shelf-name">${s.name}</div>
    <div class="shelf-product" title="${s.product_name || '–'}">${s.product_name || '–'}</div>
    <div class="shelf-fill-pct" style="color:${clr}">${s.fill_level != null ? pct + '%' : '–'}</div>
    <div class="shelf-level-bar">
      <div class="shelf-level" style="background:${clr};width:${pct}%"></div>
    </div>
  `;
  div.title = `${s.name} · ${s.product_code || '–'} · Füllstand: ${pct}%`;
  return div;
}

function statusIcon(s) {
  return s === 'full' ? '🟢' : s === 'low' ? '🟡' : s === 'empty' ? '🔴' : '⬜';
}

// ── Presence Tracking ─────────────────────────────────────────
// Produkt muss CONFIRM_NEED mal gesehen werden → "bestätigt vorhanden"
// Danach: MISS_NEED mal NICHT gesehen → Bestellung auslösen
const CONFIRM_NEED = 1;   // 1× gesehen → bestätigt vorhanden
const MISS_NEED    = 3;   // 3× nicht gesehen (15s) → Bestellung auslösen
const lastKnownBoxes = {};

function labelMatches(detectedLabel, productName) {
  const dl = detectedLabel.toLowerCase().replace(/[\s_]+/g, '');
  const pn = productName.toLowerCase().replace(/[\s_]+/g, '');
  return dl.includes(pn) || pn.includes(dl);
}

function updateDetectionHistory(detections) {
  if (!stream) return;

  const foundDets = detections.filter(d => !d.empty);
  foundDets.filter(d => d.bbox).forEach(d => {
    lastKnownBoxes[d.label] = { bbox: d.bbox };
  });

  shelfData.forEach(shelf => {
    if (!shelf.product_name) return;

    const detected = foundDets.some(d => labelMatches(d.label, shelf.product_name));

    if (detected) {
      shelf._presentCount = (shelf._presentCount || 0) + 1;
      shelf._missCount    = 0;
      if (shelf._presentCount >= CONFIRM_NEED) {
        shelf._confirmed = true;
        shelf._ordering  = false;  // nach Bestätigung kann nächste Entnahme wieder triggern
      }
      shelf.fill_level = 1.0;
      shelf.status     = 'full';
    } else {
      shelf._presentCount = 0;
      shelf._missCount    = (shelf._missCount || 0) + 1;

      // Füllstand langsam absinken lassen statt sofort auf 0 springen
      const cur = shelf.fill_level ?? 0.5;
      shelf.fill_level = Math.max(0, cur - 0.12);
      shelf.status     = shelf.fill_level <= 0.2 ? 'empty'
                       : shelf.fill_level <  0.5 ? 'low' : 'full';

      // erst bestellen wenn: vorher da war + jetzt x-mal weg + noch keine laufende Bestellung
      if (shelf._confirmed && shelf._missCount >= MISS_NEED && !shelf._ordering) {
        shelf._ordering  = true;
        shelf._confirmed = false;
        triggerOrder(shelf);
      }
    }

    updateShelfCell(shelf);
  });

  redrawBoxes(detections);
}

function updateShelfCell(shelf) {
  const pct = Math.round((shelf.fill_level ?? 0) * 100);
  const clr = shelf.status === 'empty' ? 'var(--danger)'
            : shelf.status === 'low'   ? 'var(--warning)'
            :                            'var(--success)';
  const cell = shelfGrid.querySelector(`[data-id="${shelf.id}"]`);
  if (!cell) return;
  cell.className = `shelf-cell ${shelf.status}`;
  cell.querySelector('.shelf-icon').textContent     = statusIcon(shelf.status);
  cell.querySelector('.shelf-fill-pct').textContent = `${pct}%`;
  cell.querySelector('.shelf-fill-pct').style.color = clr;
  cell.querySelector('.shelf-level').style.width      = `${pct}%`;
  cell.querySelector('.shelf-level').style.background = clr;
}

async function triggerOrder(shelf) {
  toast(`⚠️ ${shelf.product_name} entnommen – Bestellung ausgelöst!`, 'error');
  addPendingOrder(shelf);

  // Webhook sofort auslösen
  const webhookUrl = (document.getElementById('webhook-url').value || '')
    .replace('{ItemNr}', encodeURIComponent(shelf.product_code || ''));
  if (webhookUrl && shelf.product_code) {
    try { await fetch(webhookUrl); } catch (_) {}
  }

  // E-Mail sofort senden wenn konfiguriert
  const smtpUser = document.getElementById('smtp-user').value.trim();
  if (smtpUser) {
    await sendOrderEmail([shelf]);
  }
}

function checkStockLevels(detections) {
  updateDetectionHistory(detections);
  saveLocalData();
}

function redrawBoxes(detections) {
  clearCanvas();
  if (canvas.width === 0) return;

  detections.filter(d => !d.empty && d.bbox).forEach(d => {
    const shelf = shelfData.find(s => {
      const sn = (s.product_name || '').toLowerCase().replace(/\s+/g,'');
      const dl = d.label.toLowerCase().replace(/\s+/g,'');
      return sn.includes(dl) || dl.includes(sn);
    });
    const fill = shelf?.fill_level ?? 1.0;
    drawProductBox(d.bbox, d.label, fill);
  });

  shelfData.forEach(shelf => {
    if (!shelf.product_name || shelf.fill_level == null || shelf.fill_level >= 0.95) return;
    const lkb = lastKnownBoxes[shelf.product_name];
    if (!lkb) return;
    const alreadyDrawn = detections.some(d => {
      const sn = (shelf.product_name || '').toLowerCase().replace(/\s+/g,'');
      const dl = d.label.toLowerCase().replace(/\s+/g,'');
      return sn.includes(dl) || dl.includes(sn);
    });
    if (!alreadyDrawn) drawProductBox(lkb.bbox, shelf.product_name, shelf.fill_level, true);
  });
}

function drawProductBox(bbox, label, fillLevel, faded = false) {
  const [x, y, w, h] = bbox;
  const scaleX = canvas.width  / (video.videoWidth  || canvas.width);
  const scaleY = canvas.height / (video.videoHeight || canvas.height);
  const bx = x * scaleX, by = y * scaleY, bw = w * scaleX, bh = h * scaleY;
  const color = fillLevel <= 0.2 ? '#f43f5e'
              : fillLevel <  0.4 ? '#f59e0b'
              :                    '#22c55e';

  ctx.setLineDash(faded ? [6, 4] : []);
  ctx.fillStyle = color + (faded ? '12' : '1a');
  ctx.fillRect(bx, by, bw, bh);
  ctx.strokeStyle = color;
  ctx.lineWidth = faded ? 1.5 : 2;
  ctx.strokeRect(bx, by, bw, bh);
  ctx.setLineDash([]);

  const pct  = Math.round(fillLevel * 100);
  const txt  = `${label}   ${pct}%`;
  ctx.font   = '11px Inter, Segoe UI';
  const txtW = ctx.measureText(txt).width + 12;
  const lblH = 22;
  ctx.fillStyle = color;
  ctx.fillRect(bx, by, txtW, lblH);
  ctx.fillStyle = '#ffffff';
  ctx.fillText(txt, bx + 6, by + 15);
}

// ── Bestellplaner ─────────────────────────────────────────────
let orderScheduler = null;

function startOrderScheduler() {
  const h  = parseFloat(document.getElementById('order-interval').value) || 24;
  const ms = h * 3600 * 1000;
  if (orderScheduler) clearInterval(orderScheduler);
  orderScheduler = setInterval(runPeriodicOrder, ms);
  updateSchedulerStatus(h);
  document.getElementById('btn-scheduler-toggle').textContent = 'Stoppen';
  document.getElementById('btn-scheduler-toggle').className = 'btn btn-danger btn-sm';
  toast(`Bestellplaner aktiv (alle ${h}h)`, 'success');
}

function stopOrderScheduler() {
  if (orderScheduler) { clearInterval(orderScheduler); orderScheduler = null; }
  document.getElementById('scheduler-status').textContent = 'Inaktiv';
  document.getElementById('btn-scheduler-toggle').textContent = 'Starten';
  document.getElementById('btn-scheduler-toggle').className = 'btn btn-primary btn-sm';
}

function updateSchedulerStatus(h) {
  const next = new Date(Date.now() + h * 3600 * 1000);
  document.getElementById('scheduler-status').textContent =
    `Nächster Lauf: ${next.toLocaleTimeString('de-CH')}`;
}

async function runPeriodicOrder() {
  const items = shelfData.filter(s => s._needsReorder && s.product_code);
  const h = parseFloat(document.getElementById('order-interval').value) || 24;
  updateSchedulerStatus(h);
  if (items.length === 0) return;

  toast(`Periodische Bestellung: ${items.length} Artikel`, 'info');

  const smtpUser = document.getElementById('smtp-user').value.trim();
  if (smtpUser) {
    await sendOrderEmail();
  } else {
    downloadCSV();
  }

  for (const shelf of items) {
    const url = document.getElementById('webhook-url').value
      .replace('{ItemNr}', encodeURIComponent(shelf.product_code));
    try { await fetch(url); } catch(e) {}
  }

  items.forEach(s => { s._needsReorder = false; });
  saveLocalData();
  renderOrders();
}

document.getElementById('btn-scheduler-toggle').addEventListener('click', () => {
  if (orderScheduler) stopOrderScheduler();
  else startOrderScheduler();
});

// ── ORDERS ────────────────────────────────────────────────────
function addPendingOrder(shelf) {
  const order = {
    id:            Date.now(),
    shelf_name:    shelf.name,
    product_code:  shelf.product_code || '–',
    product_name:  shelf.product_name || shelf.product_code || '–',
    current_stock: Math.round((shelf.fill_level ?? 0) * 100) + '%',
    min_stock:     document.getElementById('threshold-low').value + '%',
    reorder_qty:   shelf.reorder_qty ?? 5,
    timestamp:     new Date().toLocaleTimeString('de-CH'),
    status:        'pending',
  };
  orders.unshift(order);
  renderOrders();
  saveLocalData();
}

function addOrder(order) {
  orders.unshift(order);
  renderOrders();
}

function renderOrders() {
  const lowCount = shelfData.filter(s => s.status === 'low' || s.status === 'empty').length;
  orderCount.textContent = lowCount > 0 ? lowCount : orders.length;
  if (orders.length === 0) {
    ordersList.innerHTML = '<p class="empty-msg">Keine offenen Bestellungen</p>';
    return;
  }
  ordersList.innerHTML = '';
  orders.slice(0, 20).forEach(o => {
    const card = document.createElement('div');
    card.className = 'order-card';
    card.innerHTML = `
      <div class="order-info">
        <strong>${o.product_name}</strong>
        <span>${o.shelf_name} · ${o.timestamp}</span>
      </div>
      <span class="order-status ${o.status}">${statusLabel(o.status)}</span>
    `;
    ordersList.appendChild(card);
  });
}

function statusLabel(s) {
  return s === 'pending' ? 'Ausstehend' : s === 'sent' ? 'Gesendet' : 'Fehler';
}

// ── CSV ────────────────────────────────────────────────────────
function downloadCSV() {
  const items = shelfData.filter(s => s.status === 'low' || s.status === 'empty');
  if (items.length === 0) { toast('Keine Artikel mit niedrigem Bestand', 'info'); return; }
  const rows = [
    ['ArtikelNr','Artikelname','Nachbestellmenge','Füllstand','Schwellwert','Regalposition','Datum'],
    ...items.map(s => [
      s.product_code || '',
      s.product_name || '',
      s.reorder_qty ?? 5,
      Math.round((s.fill_level ?? 0) * 100) + '%',
      document.getElementById('threshold-low').value + '%',
      s.name,
      new Date().toLocaleDateString('de-CH'),
    ])
  ];
  const csv  = rows.map(r => r.map(v => `"${v}"`).join(',')).join('\r\n');
  const blob = new Blob(['\uFEFF' + csv], { type: 'text/csv;charset=utf-8;' });
  const a    = document.createElement('a');
  a.href     = URL.createObjectURL(blob);
  a.download = `bestellung_${new Date().toISOString().slice(0,10)}.csv`;
  a.click();
  toast(`CSV exportiert (${items.length} Artikel)`, 'success');
}

// ── E-Mail via Gmail SMTP (Backend) ───────────────────────────
// shelves: optionale Liste von Regal-Objekten (für Sofort-Trigger).
// Ohne Argument: alle low/empty Regale.
async function sendOrderEmail(shelves) {
  const items = shelves ?? shelfData.filter(s => s.status === 'low' || s.status === 'empty');
  if (items.length === 0) { toast('Keine Artikel mit niedrigem Bestand', 'info'); return; }

  const smtpUser = document.getElementById('smtp-user').value.trim();
  const smtpPass = document.getElementById('smtp-pass').value.trim();
  const smtpTo   = document.getElementById('smtp-to').value.trim();

  if (!smtpUser || !smtpPass || !smtpTo) {
    toast('Bitte Gmail-Einstellungen ausfüllen', 'error'); return;
  }

  toast('E-Mail wird gesendet...', 'info');

  try {
    const resp = await fetch(`${API}/send-order-email`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        orders: items.map(s => ({
          product_code:  s.product_code || '–',
          product_name:  s.product_name || '–',
          current_stock: Math.round((s.fill_level ?? 0) * 100),
          min_stock:     parseInt(document.getElementById('threshold-low').value),
          reorder_qty:   s.reorder_qty ?? 5,
          shelf_name:    s.name,
        })),
        email_config: {
          smtp_host:    'smtp.gmail.com',
          smtp_port:    587,
          smtp_user:    smtpUser,
          smtp_pass:    smtpPass,
          smtp_to:      smtpTo,
          company_name: document.getElementById('company-name').value.trim() || 'Unbekannte Firma',
          system_name:  document.getElementById('system-name').value.trim()  || 'Lagerverwaltung',
        }
      })
    });
    const data = await resp.json();
    if (data.status === 'ok') {
      toast(`E-Mail gesendet an ${smtpTo}`, 'success');
    } else {
      toast(`Fehler: ${data.message}`, 'error');
    }
  } catch (err) {
    toast(`E-Mail Fehler: ${err.message}`, 'error');
  }
}

document.getElementById('btn-download-csv').addEventListener('click', downloadCSV);
document.getElementById('btn-send-email').addEventListener('click', sendOrderEmail);

// ── MODAL ─────────────────────────────────────────────────────
function setupModal() {
  document.getElementById('btn-add-shelf').addEventListener('click', () => {
    document.getElementById('modal-shelf').style.display = 'flex';
  });
  ['modal-close','modal-cancel'].forEach(id => {
    document.getElementById(id).addEventListener('click', () => {
      document.getElementById('modal-shelf').style.display = 'none';
    });
  });
  document.getElementById('modal-save').addEventListener('click', () => {
    const name  = document.getElementById('shelf-name').value.trim();
    const code  = document.getElementById('shelf-product').value.trim();
    const pname = document.getElementById('shelf-product-name').value.trim();
    if (!name) { toast('Bitte Name eingeben', 'error'); return; }
    const shelf = {
      id: Date.now(), name,
      product_code:  code,
      product_name:  pname,
      status:        'unknown',
      fill_level:    null,
      _needsReorder: false,
    };
    shelfData.push(shelf);
    renderShelfGrid();
    saveLocalData();
    document.getElementById('modal-shelf').style.display = 'none';
    ['shelf-name','shelf-product','shelf-product-name'].forEach(id => {
      document.getElementById(id).value = '';
    });
    toast(`"${name}" hinzugefügt`, 'success');
  });
}

// ── SETTINGS ─────────────────────────────────────────────────
function setupSliders() {
  [
    ['threshold-empty', 'threshold-empty-val', v => `${v}%`],
    ['threshold-low',   'threshold-low-val',   v => `${v}%`],
    ['yolo-conf',       'yolo-conf-val',        v => `${v}%`],
  ].forEach(([id, valId, fmt]) => {
    const el = document.getElementById(id);
    const vl = document.getElementById(valId);
    el.addEventListener('input', () => { vl.textContent = fmt(el.value); });
  });
}

document.getElementById('btn-save-settings').addEventListener('click', () => {
  saveLocalData();
  toast('Einstellungen gespeichert', 'success');
});

['smtp-user','smtp-pass','smtp-to','company-name','system-name',
 'webhook-url','webhook-items','order-interval'].forEach(id => {
  const el = document.getElementById(id);
  if (el) el.addEventListener('change', saveLocalData);
});

document.getElementById('btn-load-articles').addEventListener('click', async () => {
  const url = document.getElementById('webhook-items').value;
  toast('Lade Artikel aus ERP...', 'info');
  try {
    const resp = await fetch(`${API}/load-articles?url=${encodeURIComponent(url)}`);
    if (resp.ok) {
      const data = await resp.json();
      articles = data.articles;
      toast(`${articles.length} Artikel geladen`, 'success');
    } else throw new Error(resp.statusText);
  } catch {
    toast('Artikel-Laden fehlgeschlagen', 'error');
  }
});

// ── PERSISTENCE ───────────────────────────────────────────────
function saveLocalData() {
  localStorage.setItem('lm_shelves',  JSON.stringify(shelfData));
  localStorage.setItem('lm_orders',   JSON.stringify(orders));
  localStorage.setItem('lm_settings', JSON.stringify({
    threshEmpty:  document.getElementById('threshold-empty').value,
    threshLow:    document.getElementById('threshold-low').value,
    yoloConf:     document.getElementById('yolo-conf').value,
    webhookUrl:   document.getElementById('webhook-url').value,
    webhookItems: document.getElementById('webhook-items').value,
    smtpUser:     document.getElementById('smtp-user').value,
    smtpPass:     document.getElementById('smtp-pass').value,
    smtpTo:       document.getElementById('smtp-to').value,
    companyName:  document.getElementById('company-name').value,
    systemName:   document.getElementById('system-name').value,
  }));
}

const DEFAULT_SHELVES = [
  { id: 1, name: 'Regal A1', product_code: '100089', product_name: 'Badetuch',           fill_level: null, status: 'unknown', reorder_qty: 5 },
  { id: 2, name: 'Regal A2', product_code: '100094', product_name: 'Schokolade',          fill_level: null, status: 'unknown', reorder_qty: 5 },
  { id: 3, name: 'Regal A3', product_code: '100095', product_name: 'Jasskarten Deutsch',  fill_level: null, status: 'unknown', reorder_qty: 5 },
  { id: 4, name: 'Regal A4', product_code: '100093', product_name: 'BMW Ersatzteil',      fill_level: null, status: 'unknown', reorder_qty: 5 },
];

function loadLocalData() {
  const saved = JSON.parse(localStorage.getItem('lm_shelves') || 'null');
  shelfData = saved && saved.length > 0 ? saved : DEFAULT_SHELVES.map(s => ({ ...s }));
  orders    = JSON.parse(localStorage.getItem('lm_orders')   || '[]');
  const s   = JSON.parse(localStorage.getItem('lm_settings') || '{}');
  if (s.threshEmpty) {
    document.getElementById('threshold-empty').value = s.threshEmpty;
    document.getElementById('threshold-empty-val').textContent = `${s.threshEmpty}%`;
  }
  if (s.threshLow) {
    document.getElementById('threshold-low').value = s.threshLow;
    document.getElementById('threshold-low-val').textContent = `${s.threshLow}%`;
  }
  if (s.yoloConf) {
    document.getElementById('yolo-conf').value = s.yoloConf;
    document.getElementById('yolo-conf-val').textContent = `${s.yoloConf}%`;
  }
  if (s.webhookUrl)   document.getElementById('webhook-url').value   = s.webhookUrl;
  if (s.webhookItems) document.getElementById('webhook-items').value = s.webhookItems;
  if (s.smtpUser)    document.getElementById('smtp-user').value    = s.smtpUser;
  if (s.smtpPass)    document.getElementById('smtp-pass').value    = s.smtpPass;
  if (s.smtpTo)      document.getElementById('smtp-to').value      = s.smtpTo;
  if (s.companyName) document.getElementById('company-name').value = s.companyName;
  if (s.systemName)  document.getElementById('system-name').value  = s.systemName;
}

// ── STATUS + TOAST ────────────────────────────────────────────
function setStatus(state, text) {
  statusDot.className = `dot ${state}`;
  statusText.textContent = text;
}

function toast(msg, type = 'info') {
  const el = document.createElement('div');
  el.className = `toast ${type}`;
  el.textContent = msg;
  document.getElementById('toast-container').appendChild(el);
  setTimeout(() => el.remove(), 3500);
}
