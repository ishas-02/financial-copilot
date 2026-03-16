# 💰 Financial Copilot
### AI-Powered Proactive Grocery Expense Coach
> Gemini Live Agent Challenge Submission — Live Agents Category

**🌐 Live Demo:** https://financial-copilot-105143269637.us-central1.run.app

---

## 🎯 What It Does

Financial Copilot is a real-time AI agent that **sees your grocery receipts, tracks your spending patterns, detects price anomalies, and coaches you on your finances** through a live conversational agent grounded in your real purchase history.

Most expense apps just log your total spend. Financial Copilot goes deeper:
- Knows you bought milk for **$3.00 two weeks ago** and flags it when you pay **$5.00** today
- Predicts **when you'll run out** of items based on your personal buying cycles
- **Asks you why** prices changed — different brand? Bigger size?
- Builds a **personalized spending profile** from your actual purchase history

---

## ✨ Key Features

| Feature | Description |
|---|---|
| 📷 **Receipt Scanning** | Upload a photo or PDF — Gemini 2.5 Flash Vision extracts every line item |
| 🎙️ **AI Voice + Chat Agent** | Conversational agent grounded in your real spending data (RAG) |
| 🔔 **Price Anomaly Detection** | Flags items >15% above your personal historical average |
| 🔄 **Buying Cycle Prediction** | Predicts when you'll need to restock based on purchase history |
| 🛒 **Predictive Grocery List** | Auto-generates your next shopping list |
| 📊 **Spending Analytics** | Category breakdown, per-item history, spending trends |
| ☁️ **Firestore Database** | Persistent cloud storage — data never resets on Cloud Run |

---

## 🏗️ Architecture Diagram

```
┌──────────────────────────────────────────────────────────────┐
│                      USER (Browser)                          │
│                                                              │
│   📷 Camera/Upload    🎤 Mic / ⌨️ Text    📁 File Upload     │
│         │                   │                   │            │
│         └───────────────────┴───────────────────┘            │
│                             │                                │
│            React Frontend (static/index.html)                │
│      ┌──────────────────────────────────────┐                │
│      │   REST API (upload, analytics)       │                │
│      │   WebSocket (live chat agent)        │                │
│      └──────────┬───────────────┬───────────┘                │
└─────────────────┼───────────────┼──────────────────────────┘
                  │               │
                  │               │ WebSocket (real-time)
                  ▼               ▼
┌──────────────────────────────────────────────────────────────┐
│           FastAPI Backend — Google Cloud Run                 │
│                                                              │
│  POST /api/upload                                            │
│  ┌──────────────────────────────────────────────────────┐   │
│  │  Image bytes                                         │   │
│  │    → Pillow (resize + normalize)                     │   │
│  │    → Gemini 2.5 Flash Vision                         │   │
│  │    → Structured JSON (items, prices, store, date)    │   │
│  │    → AnomalyDetector (compare vs history)            │   │
│  │    → Firestore (save receipt + line items)           │   │
│  └──────────────────────────────────────────────────────┘   │
│                                                              │
│  WS /ws/agent/{receipt_id}                                   │
│  ┌──────────────────────────────────────────────────────┐   │
│  │  RAG Context Builder                                 │   │
│  │  ├── Receipt items + prices (from Firestore)         │   │
│  │  ├── Price anomalies vs historical average           │   │
│  │  ├── Buying cycle predictions                        │   │
│  │  └── 30-day spending summary                        │   │
│  │            ↓ system prompt injection                 │   │
│  │  Gemini 2.5 Flash (chat)                             │   │
│  │  ├── Full purchase history as context                │   │
│  │  ├── Asks about price spikes intelligently           │   │
│  │  ├── Proactively mentions upcoming grocery items     │   │
│  │  └── Voice (Web Speech API) + text input            │   │
│  └──────────────────────────────────────────────────────┘   │
│                                                              │
│  Intelligence Engine (pure Python)                           │
│  ├── AnomalyDetector   → price spike/deal detection         │
│  ├── CyclePredictor    → buying frequency analysis          │
│  └── RAGBuilder        → context injection into agent       │
│                                                              │
│  Analytics APIs                                              │
│  ├── /api/analytics/summary    → 30-day spending overview   │
│  ├── /api/analytics/items      → per-item breakdown         │
│  ├── /api/analytics/grocery-list → predictive list          │
│  └── /api/receipts             → receipt history            │
└──────────────────────────────────────────────────────────────┘
          │                              │
          ▼                              ▼
┌──────────────────────┐    ┌────────────────────────────┐
│   Google Firestore   │    │       Gemini API            │
│                      │    │                             │
│  collections:        │    │  gemini-2.5-flash           │
│  ├── receipts/       │    │  ├── Receipt Vision parsing │
│  └── purchase_logs/  │    │  └── Conversational agent  │
│                      │    │       (RAG-grounded)        │
│  Persistent, real    │    │                             │
│  cloud database      │    │  google-genai SDK           │
└──────────────────────┘    └────────────────────────────┘
```

---

## 🛠️ Tech Stack

| Layer | Technology |
|---|---|
| **AI — Vision** | Gemini 2.5 Flash (receipt image parsing) |
| **AI — Agent** | Gemini 2.5 Flash (RAG-grounded conversational agent) |
| **AI SDK** | Google GenAI SDK (`google-genai`) |
| **Backend** | Python 3.11 / FastAPI |
| **Frontend** | React 18 (single HTML file, no build tools needed) |
| **Database** | Google Firestore (cloud) / JSON file (local dev) |
| **Hosting** | Google Cloud Run |
| **IaC** | Terraform |
| **Voice Input** | Web Speech API (browser built-in, Chrome/Edge) |

---

## 🚀 Quick Start

### Prerequisites
- Python 3.10+
- Gemini API key → https://aistudio.google.com/app/apikey
- Chrome or Edge browser (for voice input)

### Local Development (no GCP needed)

```bash
# 1. Clone
git clone https://github.com/YOUR_USERNAME/financial-copilot.git
cd financial-copilot

# 2. Install dependencies
python3 -m pip install fastapi uvicorn google-genai google-cloud-firestore \
  python-multipart "pillow>=11.0.0" aiofiles

# 3. Set your Gemini API key
export GEMINI_API_KEY=your_key_here

# 4. Run
python3 backend.py

# 5. Open in Chrome
open http://localhost:8000
```

### Deploy to Google Cloud Run (one command)

```bash
export GEMINI_API_KEY=your_key_here
export GOOGLE_CLOUD_PROJECT=your_project_id

bash scripts/deploy.sh
```

The script automatically:
- Enables all required GCP APIs
- Creates Firestore database
- Builds and deploys to Cloud Run
- Prints your live URL

### Deploy with Terraform

```bash
export GEMINI_API_KEY=your_key_here
export GOOGLE_CLOUD_PROJECT=your_project_id

bash scripts/deploy_terraform.sh
```

---

## ☁️ Google Cloud Deployment Proof

**Live service:**
```
financial-copilot  us-central1
https://financial-copilot-105143269637.us-central1.run.app
```

**GCP services used:**
- ✅ **Google Cloud Run** — serverless backend hosting
- ✅ **Google Firestore** — persistent NoSQL database
- ✅ **Cloud Build** — automated Docker container builds
- ✅ **Artifact Registry** — Docker image storage

---

## 📁 Project Structure

```
financial-copilot/
├── backend.py              ← Complete FastAPI backend (single file)
│   ├── Gemini Vision       ← Receipt image parsing
│   ├── Gemini Chat Agent   ← RAG-grounded conversational AI
│   ├── AnomalyDetector     ← Price spike/deal detection
│   ├── CyclePredictor      ← Buying frequency prediction
│   ├── RAGBuilder          ← Context injection for agent
│   └── Firestore DB layer  ← Persistent storage
├── requirements.txt
├── Dockerfile
├── static/
│   └── index.html          ← React frontend (no build tools)
├── scripts/
│   ├── deploy.sh           ← One-command Cloud Run deploy
│   └── deploy_terraform.sh ← Terraform automated deploy
└── terraform/
    ├── main.tf             ← Cloud Run + Firestore + IAM
    ├── variables.tf
    └── outputs.tf
```

---

## ✅ Hackathon Requirements

| Requirement | Status | Implementation |
|---|---|---|
| Gemini model | ✅ | `gemini-2.5-flash` (Vision + Chat) |
| Google GenAI SDK | ✅ | `google-genai` — `client.models.generate_content()` |
| Google Cloud service | ✅ | Cloud Run + Firestore |
| Multimodal inputs | ✅ | Vision (receipt image) + Voice/Text (agent) |
| Real-time interaction | ✅ | WebSocket chat + Web Speech API voice |
| Hosted on Google Cloud | ✅ | Cloud Run — us-central1 |
| IaC bonus | ✅ | Terraform scripts in `/terraform` |

---

## 💡 How the Intelligence Works

**Price Anomaly Detection**
Every receipt upload compares each item's price against your personal historical average. If milk costs 20% more than usual, the agent immediately asks: *"Your milk is $5.00 today vs your usual $3.50 — did you switch to organic or buy a larger size?"*

**Buying Cycle Prediction**
After 3+ purchases of the same item, the app calculates your average purchase frequency. Buy milk every 14 days? On day 13 it automatically appears on your predictive grocery list.

**RAG-Grounded Agent**
The agent never hallucinates. Every response is grounded in your real purchase data — actual prices, actual dates, actual stores. The system prompt is rebuilt fresh every session with your current receipt context, price anomalies, buying predictions, and 30-day spending summary injected as context.

---

## 👩‍💻 Built by Isha Nitin Shetye for the Gemini Live Agent Challenge
