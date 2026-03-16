# 💰 Financial Copilot v2

Upgraded from the easy version with:
- ✅ **Firestore** — real persistent database (no more data resets on Cloud Run)
- ✅ **React UI** — clean component-based frontend (same look, better code)
- ✅ **Terraform** — full infrastructure as code (hackathon bonus points)
- ✅ **One-command deploy** — `bash scripts/deploy.sh`
- ✅ Same working `google-genai` SDK + `gemini-2.5-flash`

---

## File structure

```
financial-copilot-v2/
├── backend.py          ← Python backend (Firestore + JSON fallback)
├── requirements.txt    ← 8 dependencies
├── Dockerfile          ← For Cloud Run
├── static/
│   └── index.html      ← React UI (no build tools needed)
├── scripts/
│   ├── deploy.sh           ← One-command Cloud Run deploy
│   └── deploy_terraform.sh ← Terraform deploy (bonus points)
└── terraform/
    ├── main.tf         ← Cloud Run + Firestore + Secret Manager
    ├── variables.tf
    └── outputs.tf
```

---

## Local development (JSON database, no GCP needed)

```bash
# Install dependencies
pip install -r requirements.txt

# Set your Gemini key
export GEMINI_API_KEY=your_key_here

# Run
python3 backend.py

# Open: http://localhost:8000
```

---

## Deploy to Cloud Run (Option A — one command)

```bash
export GEMINI_API_KEY=your_key_here
export GOOGLE_CLOUD_PROJECT=your_project_id

bash scripts/deploy.sh
```

That's it. The script handles everything:
- Enables all required GCP APIs
- Creates Firestore database
- Stores your API key in Secret Manager
- Builds and deploys to Cloud Run
- Prints your live URL

---

## Deploy with Terraform (Option B — bonus points)

```bash
# Install Terraform: brew install terraform
export GEMINI_API_KEY=your_key_here
export GOOGLE_CLOUD_PROJECT=your_project_id

bash scripts/deploy_terraform.sh
```

This provisions all infrastructure as code and gives you the
`terraform/` folder to include in your hackathon repo.

---

## Local dev with Firestore (optional)

```bash
export GEMINI_API_KEY=your_key_here
export GOOGLE_CLOUD_PROJECT=your_project_id
export USE_FIRESTORE=true
python3 backend.py
```

---

## What changed from easy version

| Feature       | Easy version          | v2                        |
|---------------|-----------------------|---------------------------|
| Database      | JSON file (ephemeral) | Firestore (persistent)    |
| Frontend      | Vanilla HTML/JS       | React components          |
| Deploy        | Manual gcloud command | `bash scripts/deploy.sh`  |
| IaC           | ❌                    | ✅ Terraform              |
| API key       | Env var               | Secret Manager            |
| Logic changes | —                     | None — same working code  |
