"""
backend.py — Financial Copilot v2
===================================
Upgraded from your working easy version with:
  ✅ Same working google-genai SDK + gemini-2.5-flash
  ✅ Firestore database (persistent, real DB on Cloud Run)
  ✅ JSON file fallback for local dev (no setup needed)
  ✅ Cloud Run ready

── Local dev (JSON, no setup needed) ─────────────────────
    pip install -r requirements.txt
    export GEMINI_API_KEY=your_key_here
    python3 backend.py

── Local dev with Firestore ──────────────────────────────
    export GEMINI_API_KEY=your_key_here
    export GOOGLE_CLOUD_PROJECT=your_project_id
    export USE_FIRESTORE=true
    python3 backend.py

── One-command Cloud Run deploy ──────────────────────────
    bash scripts/deploy.sh

── Full infra with Terraform ─────────────────────────────
    cd terraform
    terraform init
    terraform apply
"""

import os, json, re, uuid, base64
from datetime import datetime, timedelta
from collections import defaultdict
from pathlib import Path
from contextlib import asynccontextmanager

import uvicorn
from fastapi import FastAPI, UploadFile, File, Form, WebSocket, WebSocketDisconnect, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from PIL import Image
import io

from google import genai
from google.genai import types

# ─────────────────────────────────────────────────────────────
# CONFIG — all controlled by environment variables
# ─────────────────────────────────────────────────────────────
GEMINI_API_KEY        = os.environ.get("GEMINI_API_KEY", "")
GCP_PROJECT           = os.environ.get("GOOGLE_CLOUD_PROJECT", "")
IS_CLOUD_RUN          = os.environ.get("K_SERVICE") is not None
USE_FIRESTORE         = IS_CLOUD_RUN or (os.environ.get("USE_FIRESTORE", "false").lower() == "true")
PRICE_SPIKE_THRESHOLD = float(os.environ.get("PRICE_SPIKE_THRESHOLD", "0.15"))
MODEL                 = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")

if not GEMINI_API_KEY:
    print("⚠️  WARNING: GEMINI_API_KEY not set!")
    print("   Run: export GEMINI_API_KEY=your_key_here")

print(f"🚀 Financial Copilot v2 starting...")
print(f"🤖 Model:    {MODEL}")
print(f"📦 Database: {'Firestore (cloud)' if USE_FIRESTORE else 'Local JSON file'}")
print(f"☁️  Env:      {'Google Cloud Run' if IS_CLOUD_RUN else 'Local'}")

# ─────────────────────────────────────────────────────────────
# GEMINI CLIENT — same as your working version
# ─────────────────────────────────────────────────────────────
client = genai.Client(api_key=GEMINI_API_KEY)

# ─────────────────────────────────────────────────────────────
# DATABASE LAYER
# ─────────────────────────────────────────────────────────────
# All DB access goes through 6 functions below.
# Swap between JSON and Firestore by setting USE_FIRESTORE=true.
# Nothing else in the code needs to change.
# ─────────────────────────────────────────────────────────────

_fs_client = None

def _firestore():
    """Lazy Firestore client — only connects when first needed."""
    global _fs_client
    if _fs_client is None:
        from google.cloud import firestore
        _fs_client = firestore.Client(project=GCP_PROJECT or None)
    return _fs_client

# Local JSON fallback
LOCAL_DB_FILE = "financial_copilot_data.json"

def _local_load() -> dict:
    if Path(LOCAL_DB_FILE).exists():
        with open(LOCAL_DB_FILE) as f:
            return json.load(f)
    return {"receipts": [], "purchase_logs": []}

def _local_save(data: dict):
    with open(LOCAL_DB_FILE, "w") as f:
        json.dump(data, f, indent=2, default=str)


# ── 6 public DB functions ─────────────────────────────────────

def db_save_receipt(receipt: dict):
    if USE_FIRESTORE:
        _firestore().collection("receipts").document(receipt["id"]).set(receipt)
    else:
        d = _local_load()
        d["receipts"] = [r for r in d["receipts"] if r["id"] != receipt["id"]]
        d["receipts"].append(receipt)
        _local_save(d)

def db_save_log(log: dict):
    if USE_FIRESTORE:
        _firestore().collection("purchase_logs").document(log["id"]).set(log)
    else:
        d = _local_load()
        d["purchase_logs"].append(log)
        _local_save(d)

def db_get_receipts(user_id: str) -> list:
    if USE_FIRESTORE:
        docs = _firestore().collection("receipts").where("user_id", "==", user_id).stream()
        receipts = [doc.to_dict() for doc in docs]
    else:
        receipts = [r for r in _local_load()["receipts"] if r.get("user_id") == user_id]
    return sorted(receipts, key=lambda x: x.get("purchase_date", ""), reverse=True)

def db_get_receipt(receipt_id: str) -> dict:
    if USE_FIRESTORE:
        doc = _firestore().collection("receipts").document(receipt_id).get()
        return doc.to_dict() if doc.exists else None
    else:
        return next((r for r in _local_load()["receipts"] if r["id"] == receipt_id), None)

def db_get_logs(user_id: str, receipt_id: str = None) -> list:
    if USE_FIRESTORE:
        q = _firestore().collection("purchase_logs").where("user_id", "==", user_id)
        if receipt_id:
            q = q.where("receipt_id", "==", receipt_id)
        return [doc.to_dict() for doc in q.stream()]
    else:
        d = _local_load()
        logs = [l for l in d["purchase_logs"] if l.get("user_id") == user_id]
        if receipt_id:
            logs = [l for l in logs if l.get("receipt_id") == receipt_id]
        return logs

def db_stats() -> dict:
    if USE_FIRESTORE:
        r = len(list(_firestore().collection("receipts").limit(500).stream()))
        l = len(list(_firestore().collection("purchase_logs").limit(500).stream()))
        return {"receipts": r, "purchase_logs": l, "db": "firestore"}
    else:
        d = _local_load()
        return {"receipts": len(d["receipts"]), "purchase_logs": len(d["purchase_logs"]), "db": "local_json"}


# ─────────────────────────────────────────────────────────────
# INTELLIGENCE FUNCTIONS — same logic as your working version
# but updated to use the new db_get_logs() instead of DB global
# ─────────────────────────────────────────────────────────────

# def parse_receipt_with_gemini(image_bytes: bytes) -> dict:
#     """Send receipt image to Gemini Vision → structured JSON."""
#     # Try to open as image; if it fails, send raw bytes directly (handles PDFs)
#     try:
#         image = Image.open(io.BytesIO(image_bytes))
#         buf = io.BytesIO()
#         image.convert("RGB").save(buf, format="JPEG")
#         img_bytes = buf.getvalue()
#         mime_type = "image/jpeg"
#     except Exception:
#         # Not a standard image (e.g. PDF) — send raw bytes directly
#         img_bytes = image_bytes
#         # Detect mime type from magic bytes
#         if image_bytes[:4] == b'%PDF':
#             mime_type = "application/pdf"
#         elif image_bytes[:8] == b'\x89PNG\r\n\x1a\n':
#             mime_type = "image/png"
#         else:
#             mime_type = "image/jpeg"

#     prompt = """
# Analyze this receipt image and return ONLY a JSON object (no markdown, no explanation).

# {
#   "store_name": "store name or null",
#   "purchase_date": "YYYY-MM-DD or null",
#   "total_amount": number or null,
#   "items": [
#     {
#       "name": "clean item name like Whole Milk or Chicken Breast",
#       "category": "Dairy/Produce/Meat/Bakery/Beverages/Snacks/Frozen/Pantry/Household/Other",
#       "quantity": 1.0,
#       "price": 3.99
#     }
#   ]
# }

# Rules:
# - Skip tax, subtotal, discount lines
# - name should be simple and clean (not the raw receipt abbreviation)
# - Return ONLY the JSON, nothing else
# """
#     response = client.models.generate_content(
#         model=MODEL,
#         contents=[
#             types.Part.from_bytes(data=img_bytes, mime_type="image/jpeg"),
#             prompt,
#         ],
#         config=types.GenerateContentConfig(temperature=0.1),
#     )
#     raw = response.text.strip()
#     raw = re.sub(r"```json\s*", "", raw)
#     raw = re.sub(r"```\s*", "", raw)
#     return json.loads(raw)

def parse_receipt_with_gemini(image_bytes: bytes) -> dict:
    """Send receipt image to Gemini Vision → structured JSON."""
    try:
        # Open and normalize the image
        image = Image.open(io.BytesIO(image_bytes))
        image = image.convert("RGB")

        # Resize if too large — Gemini works best under 1024px
        max_size = 1024
        w, h = image.size
        if max(w, h) > max_size:
            ratio = max_size / max(w, h)
            image = image.resize((int(w * ratio), int(h * ratio)), Image.LANCZOS)

        # Save as clean JPEG
        buf = io.BytesIO()
        image.save(buf, format="JPEG", quality=85, optimize=True)
        img_bytes = buf.getvalue()
        mime_type = "image/jpeg"

    except Exception as e:
        if image_bytes[:4] == b'%PDF':
            img_bytes = image_bytes
            mime_type = "application/pdf"
        else:
            raise ValueError(f"Cannot read image file: {e}")

    prompt = """Analyze this receipt image and return ONLY a JSON object (no markdown, no explanation).

{
  "store_name": "store name or null",
  "purchase_date": "YYYY-MM-DD or null",
  "total_amount": number or null,
  "items": [
    {
      "name": "clean item name like Whole Milk or Chicken Breast",
      "category": "Dairy/Produce/Meat/Bakery/Beverages/Snacks/Frozen/Pantry/Household/Other",
      "quantity": 1.0,
      "price": 3.99
    }
  ]
}

Rules:
- Skip tax, subtotal, discount lines
- name should be simple and clean (not the raw receipt abbreviation)
- Return ONLY the JSON, nothing else
"""
    response = client.models.generate_content(
        model=MODEL,
        contents=[
            types.Part.from_bytes(data=img_bytes, mime_type=mime_type),
            prompt,
        ],
        config=types.GenerateContentConfig(temperature=0.1),
    )
    raw = response.text.strip()
    raw = re.sub(r"```json\s*", "", raw)
    raw = re.sub(r"```\s*", "", raw)
    return json.loads(raw)


def detect_anomalies(user_id: str, new_items: list, store_name: str) -> list:
    """Compare new item prices against historical averages."""
    all_logs  = db_get_logs(user_id)
    anomalies = []

    for item in new_items:
        item_name     = item["name"].lower()
        current_price = float(item["price"])

        past_prices = [
            float(log["price"]) for log in all_logs
            if log.get("item_name", "").lower() == item_name
        ]

        if len(past_prices) < 2:
            continue

        avg_price  = sum(past_prices) / len(past_prices)
        pct_change = (current_price - avg_price) / avg_price

        if abs(pct_change) > PRICE_SPIKE_THRESHOLD:
            anomalies.append({
                "item_name":      item["name"],
                "current_price":  current_price,
                "historical_avg": round(avg_price, 2),
                "historical_min": round(min(past_prices), 2),
                "percent_change": round(pct_change * 100, 1),
                "is_spike":       pct_change > 0,
                "is_deal":        pct_change < 0,
                "description": (
                    f"{item['name']} is {'MORE' if pct_change > 0 else 'LESS'} expensive than usual "
                    f"(${current_price:.2f} vs avg ${avg_price:.2f}, "
                    f"{'+' if pct_change > 0 else ''}{pct_change*100:.0f}%)"
                )
            })

    return anomalies


def get_buying_cycles(user_id: str) -> list:
    """Calculate buying cycles for each repeatedly purchased item."""
    all_logs  = db_get_logs(user_id)
    item_map  = defaultdict(list)

    for log in all_logs:
        item_map[log["item_name"].lower()].append(log)

    cycles = []
    for item_key, logs in item_map.items():
        if len(logs) < 3:
            continue

        logs_sorted = sorted(logs, key=lambda x: x["purchase_date"])
        dates  = [datetime.fromisoformat(l["purchase_date"]) for l in logs_sorted]
        prices = [float(l["price"]) for l in logs_sorted]
        gaps   = [(dates[i] - dates[i-1]).days for i in range(1, len(dates))]

        avg_gap   = sum(gaps) / len(gaps)
        avg_price = sum(prices) / len(prices)
        next_date = dates[-1] + timedelta(days=avg_gap)
        days_until = (next_date.date() - datetime.utcnow().date()).days

        cycles.append({
            "item_name":       logs_sorted[-1]["item_name"],
            "avg_days":        round(avg_gap, 1),
            "avg_price":       round(avg_price, 2),
            "last_purchase":   dates[-1].strftime("%Y-%m-%d"),
            "next_predicted":  next_date.strftime("%Y-%m-%d"),
            "days_until_next": days_until,
            "purchase_count":  len(logs),
            "is_due_soon":     days_until <= 2,
            "is_overdue":      days_until < 0,
        })

    return sorted(cycles, key=lambda x: x["days_until_next"])


def get_spending_summary(user_id: str, days: int = 30) -> dict:
    """Spending breakdown by category for the last N days."""
    since    = datetime.utcnow() - timedelta(days=days)
    all_logs = db_get_logs(user_id)

    category_totals: dict = defaultdict(float)
    total    = 0.0
    trip_ids = set()

    for log in all_logs:
        try:
            log_date = datetime.fromisoformat(log["purchase_date"])
        except Exception:
            continue
        if log_date < since:
            continue
        category_totals[log.get("category", "Other")] += float(log["price"])
        total += float(log["price"])
        trip_ids.add(log.get("receipt_id", ""))

    categories = [
        {"category": cat, "total": round(amt, 2),
         "percentage": round(amt / total * 100, 1) if total > 0 else 0}
        for cat, amt in sorted(category_totals.items(), key=lambda x: -x[1])
    ]

    return {
        "total_spend":  round(total, 2),
        "trip_count":   len(trip_ids),
        "avg_per_trip": round(total / len(trip_ids), 2) if trip_ids else 0,
        "categories":   categories,
        "period_days":  days,
    }


def build_agent_system_prompt(user_id: str, receipt: dict, anomalies: list) -> str:
    """Build RAG-grounded system prompt — same logic as your working version."""
    cycles   = get_buying_cycles(user_id)
    due_soon = [c for c in cycles if -1 <= c["days_until_next"] <= 3]
    summary  = get_spending_summary(user_id, 30)

    anomaly_text = "No price anomalies detected." if not anomalies else (
        "PRICE ALERTS:\n" + "\n".join(f"  • {a['description']}" for a in anomalies)
    )

    grocery_text = "No items due soon." if not due_soon else (
        "Items predicted to be needed soon:\n" +
        "\n".join(
            f"  • {c['item_name']}: "
            f"{'OVERDUE' if c['is_overdue'] else 'due in ' + str(c['days_until_next']) + ' day(s)'} "
            f"(avg ${c['avg_price']:.2f} every {c['avg_days']:.0f} days)"
            for c in due_soon
        )
    )

    return f"""
You are a friendly, proactive Financial Copilot — like a knowledgeable friend who helps with grocery spending.

You just analyzed a receipt. Here's what you know:

RECEIPT:
- Store: {receipt.get('store_name', 'Unknown')}
- Date: {receipt.get('purchase_date', 'Today')}
- Total: ${float(receipt.get('total_amount') or 0):.2f}
- Items: {', '.join(i['name'] for i in receipt.get('items', [])[:6])}

{anomaly_text}

PREDICTIVE GROCERY LIST:
{grocery_text}

SPENDING (Last 30 days):
Total: ${summary['total_spend']:.2f} across {summary['trip_count']} trips
Top categories: {', '.join(f"{c['category']} ${c['total']:.2f}" for c in summary['categories'][:3])}

YOUR BEHAVIOR:
- Be conversational and warm, like a friend
- Start by greeting the user, confirm receipt was processed, then highlight the biggest insight
- Ask ONE question about any price anomaly (did they switch brands? bigger size?)
- Mention upcoming grocery items if relevant
- NEVER make up prices — only use the data above
- Keep responses SHORT (2-3 sentences max per turn)
- You CAN be interrupted — if user says something, respond to that immediately
""".strip()


# ─────────────────────────────────────────────────────────────
# FASTAPI APP
# ─────────────────────────────────────────────────────────────

@asynccontextmanager
async def lifespan(app: FastAPI):
    env = "☁️  Google Cloud Run" if IS_CLOUD_RUN else "💻 Local"
    print(f"✅ Financial Copilot v2 started [{env}]")
    if not IS_CLOUD_RUN:
        print("🌐 Open: http://localhost:8000")
    yield

app = FastAPI(title="Financial Copilot v2", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

Path("static").mkdir(exist_ok=True)
app.mount("/static", StaticFiles(directory="static"), name="static")


# ─────────────────────────────────────────────────────────────
# ROUTES — identical API surface to your working version
# ─────────────────────────────────────────────────────────────

@app.get("/", response_class=HTMLResponse)
async def serve_frontend():
    p = Path("static/index.html")
    if p.exists():
        return p.read_text()
    return HTMLResponse("<h1>Financial Copilot v2</h1><p>Place index.html in static/</p>")


@app.post("/api/upload")
async def upload_receipt(
    file: UploadFile = File(...),
    user_id: str = Form(default="demo_user"),
):
    image_bytes = await file.read()

    if len(image_bytes) > 15 * 1024 * 1024:
        raise HTTPException(413, "File too large — max 15MB")

    try:
        receipt_data = parse_receipt_with_gemini(image_bytes)
    except Exception as e:
        raise HTTPException(422, f"Could not read receipt: {e}")

    receipt_id    = str(uuid.uuid4())
    purchase_date = receipt_data.get("purchase_date") or datetime.utcnow().strftime("%Y-%m-%d")
    items         = receipt_data.get("items", [])
    store_name    = receipt_data.get("store_name")

    # Detect anomalies BEFORE saving — uses only past history
    anomalies = detect_anomalies(user_id, items, store_name or "")

    # Save receipt record
    db_save_receipt({
        "id":            receipt_id,
        "user_id":       user_id,
        "store_name":    store_name,
        "purchase_date": purchase_date,
        "total_amount":  receipt_data.get("total_amount", 0),
        "item_count":    len(items),
        "created_at":    datetime.utcnow().isoformat(),
    })

    # Save every line item
    for item in items:
        db_save_log({
            "id":            str(uuid.uuid4()),
            "receipt_id":    receipt_id,
            "user_id":       user_id,
            "item_name":     item["name"],
            "category":      item.get("category", "Other"),
            "quantity":      item.get("quantity", 1),
            "price":         float(item["price"]),
            "store_name":    store_name,
            "purchase_date": purchase_date,
        })

    return {
        "receipt_id":    receipt_id,
        "store_name":    store_name,
        "purchase_date": purchase_date,
        "total_amount":  receipt_data.get("total_amount", 0),
        "items":         items,
        "anomalies":     anomalies,
        "message":       f"Processed {len(items)} items. {len(anomalies)} price alert(s).",
    }


@app.get("/api/receipts")
async def list_receipts(user_id: str = "demo_user"):
    return db_get_receipts(user_id)


@app.get("/api/analytics/summary")
async def analytics_summary(user_id: str = "demo_user", days: int = 30):
    return get_spending_summary(user_id, days)


@app.get("/api/analytics/items")
async def analytics_items(user_id: str = "demo_user"):
    logs = db_get_logs(user_id)
    item_map: dict = defaultdict(lambda: {
        "prices": [], "dates": [], "category": "Other", "count": 0, "total": 0.0
    })
    for log in logs:
        n = log["item_name"]
        item_map[n]["prices"].append(float(log["price"]))
        item_map[n]["dates"].append(log["purchase_date"])
        item_map[n]["category"] = log.get("category", "Other")
        item_map[n]["count"]   += 1
        item_map[n]["total"]   += float(log["price"])

    result = []
    for name, d in item_map.items():
        p = d["prices"]
        result.append({
            "name":           name,
            "category":       d["category"],
            "purchase_count": d["count"],
            "avg_price":      round(sum(p) / len(p), 2),
            "min_price":      round(min(p), 2),
            "max_price":      round(max(p), 2),
            "total_spent":    round(d["total"], 2),
            "last_purchase":  max(d["dates"]) if d["dates"] else None,
        })
    return {"items": sorted(result, key=lambda x: -x["purchase_count"])}


@app.get("/api/analytics/grocery-list")
async def grocery_list(user_id: str = "demo_user"):
    cycles = get_buying_cycles(user_id)
    return {"items_due": [c for c in cycles if c["days_until_next"] <= 3], "all_cycles": cycles}


@app.get("/api/agent/context/{receipt_id}")
async def get_agent_context(receipt_id: str, user_id: str = "demo_user"):
    receipt = db_get_receipt(receipt_id)
    if not receipt:
        raise HTTPException(404, "Receipt not found")

    items = [
        {"name": l["item_name"], "price": l["price"], "category": l.get("category")}
        for l in db_get_logs(user_id, receipt_id)
    ]
    receipt_with_items = {**receipt, "items": items}
    anomalies          = detect_anomalies(user_id, items, receipt.get("store_name", ""))
    system_prompt      = build_agent_system_prompt(user_id, receipt_with_items, anomalies)

    return {"receipt": receipt_with_items, "anomalies": anomalies, "system_prompt": system_prompt}


@app.websocket("/ws/agent/{receipt_id}")
async def agent_websocket(websocket: WebSocket, receipt_id: str, user_id: str = "demo_user"):
    await websocket.accept()

    receipt = db_get_receipt(receipt_id)
    if not receipt:
        await websocket.send_json({"type": "error", "content": "Receipt not found"})
        await websocket.close()
        return

    items = [
        {"name": l["item_name"], "price": l["price"]}
        for l in db_get_logs(user_id, receipt_id)
    ]
    receipt_with_items = {**receipt, "items": items}
    anomalies          = detect_anomalies(user_id, items, receipt.get("store_name", ""))
    system_prompt      = build_agent_system_prompt(user_id, receipt_with_items, anomalies)

    chat_history = []
    await websocket.send_json({"type": "ready", "content": "Agent is ready!"})

    # Opening greeting
    opening = client.models.generate_content(
        model=MODEL,
        contents="Start the conversation with your opening greeting.",
        config=types.GenerateContentConfig(system_instruction=system_prompt),
    )
    opening_text = opening.text
    chat_history.append(types.Content(role="user", parts=[types.Part(text="Start the conversation with your opening greeting.")]))
    chat_history.append(types.Content(role="model", parts=[types.Part(text=opening_text)]))
    await websocket.send_json({"type": "response", "content": opening_text})

    try:
        while True:
            data = await websocket.receive_json()

            if data.get("type") == "text":
                user_msg = data.get("content", "").strip()
                if not user_msg:
                    continue
                chat_history.append(types.Content(role="user", parts=[types.Part(text=user_msg)]))
                response = client.models.generate_content(
                    model=MODEL,
                    contents=chat_history,
                    config=types.GenerateContentConfig(system_instruction=system_prompt),
                )
                reply = response.text
                chat_history.append(types.Content(role="model", parts=[types.Part(text=reply)]))
                await websocket.send_json({"type": "response", "content": reply})

            elif data.get("type") == "audio":
                audio_bytes = base64.b64decode(data.get("data", ""))
                transcribe_response = client.models.generate_content(
                    model=MODEL,
                    contents=[
                        types.Part.from_bytes(data=audio_bytes, mime_type="audio/webm"),
                        "Transcribe this audio message in one short sentence. Return only the transcription.",
                    ],
                )
                user_text = transcribe_response.text.strip()
                chat_history.append(types.Content(role="user", parts=[types.Part(text=user_text)]))
                response = client.models.generate_content(
                    model=MODEL,
                    contents=chat_history,
                    config=types.GenerateContentConfig(system_instruction=system_prompt),
                )
                reply = response.text
                chat_history.append(types.Content(role="model", parts=[types.Part(text=reply)]))
                await websocket.send_json({"type": "response", "content": reply, "transcript": user_text})

            elif data.get("type") == "end":
                break

    except WebSocketDisconnect:
        pass
    except Exception as e:
        try:
            await websocket.send_json({"type": "error", "content": str(e)})
        except Exception:
            pass


@app.get("/health")
async def health():
    stats = db_stats()
    return {"status": "ok", "model": MODEL, "database": stats}


if __name__ == "__main__":
    uvicorn.run("backend:app", host="0.0.0.0", port=8000, reload=True)
