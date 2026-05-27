"""
desk-paper web uploader & text composer

FastAPI app with:
  - Drag-and-drop image upload with auto-conversion to 1-bit 400x300
  - Text-to-image composer with font/size/alignment controls and live preview
  - Configurable EPAPER_HOST from the UI (persisted in browser localStorage)
  - Connection check / status indicator before sending

Run:
    cd ~/Work/personal/desk-paper
    .venv/bin/python -m uvicorn src.server:app --host 0.0.0.0 --port 8000
"""

import io
import glob
from pathlib import Path
from typing import Optional

import requests as http_requests
from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.responses import HTMLResponse, Response
from pydantic import BaseModel
from PIL import Image, ImageDraw, ImageFont

DEFAULT_HOST = "192.168.0.67"
WIDTH = 400
HEIGHT = 300
PREVIEW_PATH = Path(__file__).parent.parent / "preview.png"

FONT_DIRS = [
    "/System/Library/Fonts/Supplemental/",
    "/System/Library/Fonts/",
    "/usr/share/fonts/truetype/",
    "/usr/share/fonts/",
]

app = FastAPI(title="desk-paper")


# ── helpers ──────────────────────────────────────────────────────────────

def _resolve_host(host: Optional[str]) -> str:
    return host.strip() if host and host.strip() else DEFAULT_HOST


def _discover_fonts() -> dict[str, str]:
    """Return {display_name: file_path} for available TrueType fonts."""
    fonts: dict[str, str] = {}
    for d in FONT_DIRS:
        for ext in ("*.ttf", "*.ttc", "*.otf"):
            for path in glob.glob(f"{d}{ext}"):
                name = Path(path).stem
                if name not in fonts:
                    fonts[name] = path
    return dict(sorted(fonts.items(), key=lambda x: x[0].lower()))


AVAILABLE_FONTS = _discover_fonts()


def convert_for_epaper(image_bytes: bytes) -> tuple[bytes, Image.Image]:
    img = Image.open(io.BytesIO(image_bytes))
    img = img.convert("L")
    img.thumbnail((WIDTH, HEIGHT), Image.LANCZOS)
    canvas = Image.new("L", (WIDTH, HEIGHT), 255)
    x = (WIDTH - img.width) // 2
    y = (HEIGHT - img.height) // 2
    canvas.paste(img, (x, y))
    bw = canvas.convert("1")
    return bw.tobytes(), bw


def render_text_image(
    text: str,
    font_name: str = "Helvetica",
    font_size: int = 28,
    align: str = "left",
    bold: bool = False,
    invert: bool = False,
    padding: int = 16,
) -> tuple[bytes, Image.Image]:
    """Render multi-line text to a 400x300 1-bit image."""
    bg = 0 if invert else 1
    fg = 1 if invert else 0
    img = Image.new("1", (WIDTH, HEIGHT), bg)
    draw = ImageDraw.Draw(img)

    # resolve font
    font_path = AVAILABLE_FONTS.get(font_name)
    if bold:
        bold_name = font_name + " Bold"
        if bold_name in AVAILABLE_FONTS:
            font_path = AVAILABLE_FONTS[bold_name]
    if font_path:
        try:
            font = ImageFont.truetype(font_path, font_size)
        except Exception:
            font = ImageFont.load_default()
    else:
        font = ImageFont.load_default()

    draw.multiline_text(
        (padding, padding),
        text,
        font=font,
        fill=fg,
        align=align,
        spacing=int(font_size * 0.3),
    )
    return img.tobytes(), img


def _send_raw(raw: bytes, host: str) -> str:
    url = f"http://{host}:80/display"
    try:
        resp = http_requests.post(
            url, data=raw,
            headers={"Content-Type": "application/octet-stream"},
            timeout=30,
        )
        resp.raise_for_status()
        return resp.text
    except http_requests.ConnectionError:
        raise HTTPException(502, f"Cannot reach display at {host}. Is it powered on?")
    except http_requests.Timeout:
        raise HTTPException(504, "Display timed out")
    except http_requests.HTTPError as e:
        raise HTTPException(502, f"Display error: {e}")


# ── API routes ───────────────────────────────────────────────────────────

@app.get("/", response_class=HTMLResponse)
async def index():
    return HTML_PAGE


@app.get("/api/fonts")
async def list_fonts():
    return {"fonts": list(AVAILABLE_FONTS.keys())}


@app.get("/api/status")
async def check_status(host: str = Query(DEFAULT_HOST)):
    host = _resolve_host(host)
    url = f"http://{host}:80/status"
    try:
        resp = http_requests.get(url, timeout=5)
        resp.raise_for_status()
        return {"connected": True, "host": host, "display": resp.json()}
    except Exception as e:
        return {"connected": False, "host": host, "error": str(e)}


@app.post("/api/upload")
async def upload_image(
    file: UploadFile = File(...),
    host: str = Query(DEFAULT_HOST),
):
    host = _resolve_host(host)
    contents = await file.read()
    if not contents:
        raise HTTPException(400, "Empty file")
    try:
        raw, preview = convert_for_epaper(contents)
    except Exception as e:
        raise HTTPException(400, f"Invalid image: {e}")
    preview.save(str(PREVIEW_PATH))
    result = _send_raw(raw, host)
    return {
        "status": "ok", "message": result,
        "filename": file.filename,
        "size": f"{WIDTH}x{HEIGHT}", "bytes": len(raw),
    }


class TextRequest(BaseModel):
    text: str
    font_name: str = "Helvetica"
    font_size: int = 28
    align: str = "left"
    bold: bool = False
    invert: bool = False
    host: str = DEFAULT_HOST


@app.post("/api/text")
async def send_text(req: TextRequest):
    host = _resolve_host(req.host)
    raw, preview = render_text_image(
        req.text, req.font_name, req.font_size,
        req.align, req.bold, req.invert,
    )
    preview.save(str(PREVIEW_PATH))
    result = _send_raw(raw, host)
    return {"status": "ok", "message": result, "bytes": len(raw)}


@app.post("/api/text/preview")
async def preview_text(req: TextRequest):
    _, preview = render_text_image(
        req.text, req.font_name, req.font_size,
        req.align, req.bold, req.invert,
    )
    buf = io.BytesIO()
    preview.save(buf, format="PNG")
    return Response(content=buf.getvalue(), media_type="image/png")


@app.post("/api/clear")
async def clear_display(host: str = Query(DEFAULT_HOST)):
    host = _resolve_host(host)
    url = f"http://{host}:80/clear"
    try:
        resp = http_requests.post(url, timeout=30)
        resp.raise_for_status()
        return {"status": "ok", "message": resp.text}
    except http_requests.ConnectionError:
        raise HTTPException(502, f"Cannot reach display at {host}")


@app.get("/preview")
async def get_preview():
    if not PREVIEW_PATH.exists():
        raise HTTPException(404, "No preview yet")
    return Response(content=PREVIEW_PATH.read_bytes(), media_type="image/png")


# ── HTML / JS / CSS ──────────────────────────────────────────────────────

HTML_PAGE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>desk-paper</title>
<style>
:root { --radius: 10px; --shadow: 0 2px 12px rgba(0,0,0,.07); }
* { box-sizing: border-box; margin: 0; padding: 0; }
body {
  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
  background: #f0f0f0; color: #333; min-height: 100vh;
  display: flex; flex-direction: column; align-items: center;
  padding: 1.5rem 1rem;
}
h1 { font-size: 1.6rem; }
.subtitle { color: #999; font-size: .85rem; margin-bottom: 1.2rem; }

/* ── connection bar ── */
.conn-bar {
  width: 100%; max-width: 580px; display: flex; gap: .5rem;
  align-items: center; margin-bottom: 1rem;
}
.conn-bar input {
  flex: 1; padding: .5rem .7rem; border: 1px solid #ccc; border-radius: 6px;
  font-size: .85rem; font-family: monospace;
}
.conn-bar button { padding: .5rem .9rem; }
.conn-dot {
  width: 10px; height: 10px; border-radius: 50%; background: #ccc;
  flex-shrink: 0; transition: background .3s;
}
.conn-dot.ok { background: #4caf50; }
.conn-dot.fail { background: #e74c3c; }
.conn-dot.checking { background: #ff9800; animation: pulse .8s infinite alternate; }
@keyframes pulse { to { opacity: .4; } }
.conn-info { font-size: .75rem; color: #999; max-width: 580px; width: 100%;
  margin-bottom: .8rem; min-height: 1em; }

/* ── tabs ── */
.tabs {
  display: flex; gap: 0; width: 100%; max-width: 580px;
  border-bottom: 2px solid #ddd; margin-bottom: 0;
}
.tab {
  padding: .6rem 1.4rem; cursor: pointer; font-size: .9rem;
  border-bottom: 2px solid transparent; margin-bottom: -2px;
  color: #888; transition: all .15s; user-select: none;
}
.tab:hover { color: #555; }
.tab.active { color: #333; border-bottom-color: #333; font-weight: 600; }

/* ── cards ── */
.card {
  background: #fff; border-radius: 0 0 var(--radius) var(--radius);
  box-shadow: var(--shadow); padding: 1.5rem; width: 100%; max-width: 580px;
  margin-bottom: 1.2rem; display: none;
}
.card.active { display: block; }

/* ── drop zone ── */
.drop-zone {
  border: 2px dashed #ccc; border-radius: 8px; padding: 2.5rem 1rem;
  text-align: center; cursor: pointer; transition: all .2s; position: relative;
}
.drop-zone:hover, .drop-zone.dragover { border-color: #333; background: #fafafa; }
.drop-zone p { font-size: .95rem; color: #666; }
.drop-zone .hint { font-size: .78rem; color: #aaa; margin-top: .4rem; }
.drop-zone input[type=file] { position: absolute; inset: 0; opacity: 0; cursor: pointer; }

/* ── text composer ── */
.form-row { display: flex; gap: .6rem; margin-bottom: .7rem; align-items: center; flex-wrap: wrap; }
.form-row label { font-size: .8rem; color: #666; min-width: 50px; }
.form-row select, .form-row input[type=number] {
  padding: .4rem .5rem; border: 1px solid #ccc; border-radius: 5px; font-size: .85rem;
}
.form-row select { flex: 1; max-width: 220px; }
.form-row input[type=number] { width: 70px; }
textarea {
  width: 100%; min-height: 100px; padding: .6rem; border: 1px solid #ccc;
  border-radius: 6px; font-size: .9rem; resize: vertical; font-family: inherit;
  margin-bottom: .7rem;
}
.toggle-row { display: flex; gap: 1.2rem; margin-bottom: .8rem; }
.toggle-row label { font-size: .85rem; display: flex; align-items: center; gap: .3rem; cursor: pointer; }

/* ── preview ── */
.preview-box {
  text-align: center; margin-top: .8rem; padding: .8rem;
  background: #fafafa; border-radius: 6px; border: 1px solid #eee;
}
.preview-box img { max-width: 100%; border: 1px solid #ddd; border-radius: 3px; }
.preview-box .lbl { font-size: .75rem; color: #aaa; margin-bottom: .4rem; }

/* ── buttons ── */
.btn {
  display: inline-flex; align-items: center; gap: .3rem;
  padding: .55rem 1.2rem; border: none; border-radius: 6px;
  font-size: .85rem; cursor: pointer; transition: all .15s;
}
.btn-primary { background: #333; color: #fff; }
.btn-primary:hover { background: #555; }
.btn-secondary { background: #e0e0e0; color: #333; }
.btn-secondary:hover { background: #d0d0d0; }
.btn-danger { background: #e74c3c; color: #fff; }
.btn-danger:hover { background: #c0392b; }
.btn:disabled { opacity: .45; cursor: not-allowed; }
.actions { display: flex; gap: .6rem; margin-top: .8rem; justify-content: center; flex-wrap: wrap; }

/* ── status toast ── */
.status {
  margin-top: .8rem; padding: .7rem .9rem; border-radius: 6px;
  font-size: .82rem; display: none;
}
.status.success { display: block; background: #e8f5e9; color: #2e7d32; }
.status.error   { display: block; background: #ffebee; color: #c62828; }
.status.loading { display: block; background: #e3f2fd; color: #1565c0; }

.specs { font-size: .7rem; color: #bbb; text-align: center; margin-top: .5rem; }
</style>
</head>
<body>

<h1>desk-paper</h1>
<p class="subtitle">Send images and text to your e-paper display</p>

<!-- ── connection bar ── -->
<div class="conn-bar">
  <span class="conn-dot" id="connDot"></span>
  <input type="text" id="hostInput" placeholder="ESP32 IP address">
  <button class="btn btn-secondary" id="checkBtn">Check</button>
  <button class="btn btn-danger" id="clearBtn">Clear</button>
</div>
<div class="conn-info" id="connInfo"></div>

<!-- ── tabs ── -->
<div class="tabs">
  <div class="tab active" data-tab="upload">Upload Image</div>
  <div class="tab" data-tab="text">Text Composer</div>
</div>

<!-- ── upload card ── -->
<div class="card active" id="card-upload">
  <div class="drop-zone" id="dropZone">
    <p>Drop an image here or click to browse</p>
    <p class="hint">PNG, JPG, BMP, GIF -- any size, auto-converted to 400x300 B&W with dithering</p>
    <input type="file" id="fileInput" accept="image/*">
  </div>
  <div class="preview-box" id="uploadPreview" style="display:none">
    <div class="lbl">Selected image:</div>
    <img id="uploadPreviewImg" alt="preview">
  </div>
  <div class="actions">
    <button class="btn btn-primary" id="sendImgBtn" disabled>Send to display</button>
  </div>
  <div class="status" id="uploadStatus"></div>
</div>

<!-- ── text composer card ── -->
<div class="card" id="card-text">
  <textarea id="textInput" placeholder="Type your text here...&#10;&#10;Supports multiple lines."></textarea>
  <div class="form-row">
    <label>Font</label>
    <select id="fontSelect"></select>
  </div>
  <div class="form-row">
    <label>Size</label>
    <input type="number" id="fontSize" value="28" min="8" max="120" step="2">
    <label style="margin-left:.6rem">Align</label>
    <select id="textAlign">
      <option value="left">Left</option>
      <option value="center">Center</option>
      <option value="right">Right</option>
    </select>
  </div>
  <div class="toggle-row">
    <label><input type="checkbox" id="boldCheck"> Bold</label>
    <label><input type="checkbox" id="invertCheck"> Invert (white on black)</label>
  </div>
  <div class="actions">
    <button class="btn btn-secondary" id="previewTextBtn">Preview</button>
    <button class="btn btn-primary" id="sendTextBtn">Send to display</button>
  </div>
  <div class="preview-box" id="textPreview" style="display:none">
    <div class="lbl">Converted preview (1-bit 400x300):</div>
    <img id="textPreviewImg" alt="text preview">
  </div>
  <div class="status" id="textStatus"></div>
</div>

<p class="specs">4.2" e-Paper V2 -- 400x300 -- 1-bit B&W -- ESP32-S3 MicroPython</p>

<script>
// ── state ──
const LS_KEY = "deskpaper_host";
const hostInput = document.getElementById("hostInput");
hostInput.value = localStorage.getItem(LS_KEY) || "192.168.0.67";

function getHost() {
  const h = hostInput.value.trim();
  localStorage.setItem(LS_KEY, h);
  return h;
}

// ── tabs ──
document.querySelectorAll(".tab").forEach(tab => {
  tab.addEventListener("click", () => {
    document.querySelectorAll(".tab").forEach(t => t.classList.remove("active"));
    document.querySelectorAll(".card").forEach(c => c.classList.remove("active"));
    tab.classList.add("active");
    document.getElementById("card-" + tab.dataset.tab).classList.add("active");
  });
});

// ── connection ──
const connDot = document.getElementById("connDot");
const connInfo = document.getElementById("connInfo");

async function checkConnection() {
  const host = getHost();
  connDot.className = "conn-dot checking";
  connInfo.textContent = "Checking " + host + " ...";
  try {
    const r = await fetch("/api/status?host=" + encodeURIComponent(host));
    const d = await r.json();
    if (d.connected) {
      connDot.className = "conn-dot ok";
      const disp = d.display || {};
      connInfo.textContent = "Connected to " + host + (disp.display ? " -- " + disp.display : "");
    } else {
      connDot.className = "conn-dot fail";
      connInfo.textContent = "Cannot reach " + host + ": " + (d.error || "unknown");
    }
  } catch (e) {
    connDot.className = "conn-dot fail";
    connInfo.textContent = "Error: " + e.message;
  }
}

document.getElementById("checkBtn").addEventListener("click", checkConnection);
hostInput.addEventListener("keydown", e => { if (e.key === "Enter") checkConnection(); });

// auto-check on load
checkConnection();

// ── clear ──
document.getElementById("clearBtn").addEventListener("click", async () => {
  const btn = document.getElementById("clearBtn");
  btn.disabled = true;
  try {
    const r = await fetch("/api/clear?host=" + encodeURIComponent(getHost()), { method: "POST" });
    const d = await r.json();
    if (!r.ok) alert("Error: " + (d.detail || JSON.stringify(d)));
  } catch (e) { alert("Error: " + e.message); }
  btn.disabled = false;
});

// ── upload tab ──
const dropZone = document.getElementById("dropZone");
const fileInput = document.getElementById("fileInput");
const sendImgBtn = document.getElementById("sendImgBtn");
const uploadStatus = document.getElementById("uploadStatus");
let selectedFile = null;

function setUploadStatus(msg, type) { uploadStatus.className = "status " + type; uploadStatus.textContent = msg; }

dropZone.addEventListener("dragover", e => { e.preventDefault(); dropZone.classList.add("dragover"); });
dropZone.addEventListener("dragleave", () => dropZone.classList.remove("dragover"));
dropZone.addEventListener("drop", e => {
  e.preventDefault(); dropZone.classList.remove("dragover");
  if (e.dataTransfer.files.length) pickFile(e.dataTransfer.files[0]);
});
fileInput.addEventListener("change", () => { if (fileInput.files.length) pickFile(fileInput.files[0]); });

function pickFile(file) {
  if (!file.type.startsWith("image/")) { setUploadStatus("Not an image", "error"); return; }
  selectedFile = file;
  sendImgBtn.disabled = false;
  const reader = new FileReader();
  reader.onload = e => {
    document.getElementById("uploadPreviewImg").src = e.target.result;
    document.getElementById("uploadPreview").style.display = "";
  };
  reader.readAsDataURL(file);
  setUploadStatus("Ready: " + file.name + " (" + (file.size/1024).toFixed(1) + " KB)", "loading");
}

sendImgBtn.addEventListener("click", async () => {
  if (!selectedFile) return;
  sendImgBtn.disabled = true;
  setUploadStatus("Uploading & converting...", "loading");
  const form = new FormData();
  form.append("file", selectedFile);
  try {
    const r = await fetch("/api/upload?host=" + encodeURIComponent(getHost()), { method: "POST", body: form });
    const d = await r.json();
    if (r.ok) {
      setUploadStatus("Sent! Display refreshing in ~3s...", "success");
      document.getElementById("uploadPreviewImg").src = "/preview?" + Date.now();
    } else {
      setUploadStatus("Error: " + (d.detail || JSON.stringify(d)), "error");
    }
  } catch (e) { setUploadStatus("Network error: " + e.message, "error"); }
  sendImgBtn.disabled = false;
});

// ── text composer tab ──
const textInput = document.getElementById("textInput");
const fontSelect = document.getElementById("fontSelect");
const fontSizeEl = document.getElementById("fontSize");
const textAlignEl = document.getElementById("textAlign");
const boldCheck = document.getElementById("boldCheck");
const invertCheck = document.getElementById("invertCheck");
const textStatus = document.getElementById("textStatus");

function setTextStatus(msg, type) { textStatus.className = "status " + type; textStatus.textContent = msg; }

// load font list
(async () => {
  try {
    const r = await fetch("/api/fonts");
    const d = await r.json();
    const preferred = ["Helvetica", "Arial", "Georgia", "Courier New", "Futura", "Verdana",
      "Times New Roman", "Menlo", "Monaco", "Baskerville", "Didot", "Palatino"];
    const top = preferred.filter(f => d.fonts.includes(f));
    const rest = d.fonts.filter(f => !top.includes(f));
    if (top.length) {
      const og = document.createElement("optgroup"); og.label = "Recommended";
      top.forEach(f => { const o = document.createElement("option"); o.value = f; o.textContent = f; og.appendChild(o); });
      fontSelect.appendChild(og);
    }
    const og2 = document.createElement("optgroup"); og2.label = "All fonts (" + rest.length + ")";
    rest.forEach(f => { const o = document.createElement("option"); o.value = f; o.textContent = f; og2.appendChild(o); });
    fontSelect.appendChild(og2);
    fontSelect.value = "Helvetica";
  } catch (e) { console.error("font load error", e); }
})();

function getTextPayload() {
  return {
    text: textInput.value,
    font_name: fontSelect.value,
    font_size: parseInt(fontSizeEl.value) || 28,
    align: textAlignEl.value,
    bold: boldCheck.checked,
    invert: invertCheck.checked,
    host: getHost(),
  };
}

document.getElementById("previewTextBtn").addEventListener("click", async () => {
  if (!textInput.value.trim()) { setTextStatus("Type some text first", "error"); return; }
  setTextStatus("Generating preview...", "loading");
  try {
    const r = await fetch("/api/text/preview", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(getTextPayload()),
    });
    if (r.ok) {
      const blob = await r.blob();
      document.getElementById("textPreviewImg").src = URL.createObjectURL(blob);
      document.getElementById("textPreview").style.display = "";
      setTextStatus("Preview ready", "success");
    } else {
      const d = await r.json();
      setTextStatus("Error: " + (d.detail || "unknown"), "error");
    }
  } catch (e) { setTextStatus("Error: " + e.message, "error"); }
});

document.getElementById("sendTextBtn").addEventListener("click", async () => {
  if (!textInput.value.trim()) { setTextStatus("Type some text first", "error"); return; }
  const btn = document.getElementById("sendTextBtn");
  btn.disabled = true;
  setTextStatus("Rendering & sending...", "loading");
  try {
    const r = await fetch("/api/text", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(getTextPayload()),
    });
    const d = await r.json();
    if (r.ok) {
      setTextStatus("Sent! Display refreshing in ~3s...", "success");
      document.getElementById("textPreviewImg").src = "/preview?" + Date.now();
      document.getElementById("textPreview").style.display = "";
    } else {
      setTextStatus("Error: " + (d.detail || JSON.stringify(d)), "error");
    }
  } catch (e) { setTextStatus("Error: " + e.message, "error"); }
  btn.disabled = false;
});
</script>
</body>
</html>
"""
