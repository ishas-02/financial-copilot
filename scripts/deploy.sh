#!/bin/bash
# scripts/deploy.sh
# ─────────────────────────────────────────────────────────────
# One-command deploy to Google Cloud Run
# Usage: bash scripts/deploy.sh
# ─────────────────────────────────────────────────────────────
set -e

# ── Check required env vars ───────────────────────────────────
if [ -z "$GEMINI_API_KEY" ]; then
  echo "❌ GEMINI_API_KEY is not set"
  echo "   Run: export GEMINI_API_KEY=your_key_here"
  exit 1
fi

if [ -z "$GOOGLE_CLOUD_PROJECT" ]; then
  echo "❌ GOOGLE_CLOUD_PROJECT is not set"
  echo "   Run: export GOOGLE_CLOUD_PROJECT=your_project_id"
  exit 1
fi

REGION=${REGION:-us-central1}
SERVICE_NAME="financial-copilot"

echo ""
echo "🚀 Deploying Financial Copilot v2"
echo "   Project : $GOOGLE_CLOUD_PROJECT"
echo "   Region  : $REGION"
echo "   Service : $SERVICE_NAME"
echo ""

# ── Step 1: Enable required APIs ─────────────────────────────
echo "📡 Step 1/5 — Enabling GCP APIs..."
gcloud services enable \
  run.googleapis.com \
  firestore.googleapis.com \
  cloudbuild.googleapis.com \
  artifactregistry.googleapis.com \
  secretmanager.googleapis.com \
  --project="$GOOGLE_CLOUD_PROJECT" --quiet

# ── Step 2: Create Firestore database ────────────────────────
echo "🗄️  Step 2/5 — Setting up Firestore..."
gcloud firestore databases create \
  --location="$REGION" \
  --project="$GOOGLE_CLOUD_PROJECT" --quiet 2>/dev/null || echo "   (Firestore already exists — skipping)"

# ── Step 3: Store Gemini key in Secret Manager ───────────────
echo "🔑 Step 3/5 — Storing API key in Secret Manager..."
# Create or update the secret
echo -n "$GEMINI_API_KEY" | gcloud secrets create gemini-api-key \
  --data-file=- --project="$GOOGLE_CLOUD_PROJECT" --quiet 2>/dev/null || \
echo -n "$GEMINI_API_KEY" | gcloud secrets versions add gemini-api-key \
  --data-file=- --project="$GOOGLE_CLOUD_PROJECT" --quiet

# ── Step 4: Deploy to Cloud Run ──────────────────────────────
echo "☁️  Step 4/5 — Deploying to Cloud Run (this takes ~3 min)..."
gcloud run deploy "$SERVICE_NAME" \
  --source . \
  --region "$REGION" \
  --allow-unauthenticated \
  --memory 512Mi \
  --cpu 1 \
  --min-instances 0 \
  --max-instances 3 \
  --set-env-vars "GOOGLE_CLOUD_PROJECT=$GOOGLE_CLOUD_PROJECT,USE_FIRESTORE=true,GEMINI_MODEL=gemini-2.5-flash" \
  --set-secrets "GEMINI_API_KEY=gemini-api-key:latest" \
  --project="$GOOGLE_CLOUD_PROJECT" \
  --quiet

# ── Step 5: Get the URL ───────────────────────────────────────
echo "🔗 Step 5/5 — Getting your app URL..."
URL=$(gcloud run services describe "$SERVICE_NAME" \
  --region "$REGION" \
  --project "$GOOGLE_CLOUD_PROJECT" \
  --format="value(status.url)")

echo ""
echo "════════════════════════════════════════"
echo "✅ Deployment complete!"
echo "🌐 Your app: $URL"
echo "❤️  Health:  $URL/health"
echo "════════════════════════════════════════"
echo ""
echo "📋 For hackathon proof, run:"
echo "   gcloud run services list --region $REGION"
