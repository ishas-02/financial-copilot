#!/bin/bash
# scripts/deploy_terraform.sh
# ─────────────────────────────────────────────────────────────
# Deploy everything using Terraform (IaC — gets bonus points!)
# Usage: bash scripts/deploy_terraform.sh
# ─────────────────────────────────────────────────────────────
set -e

if [ -z "$GEMINI_API_KEY" ];        then echo "❌ Set GEMINI_API_KEY first";        exit 1; fi
if [ -z "$GOOGLE_CLOUD_PROJECT" ];  then echo "❌ Set GOOGLE_CLOUD_PROJECT first";  exit 1; fi

REGION=${REGION:-us-central1}

echo "🏗️  Deploying with Terraform..."
echo "   Project: $GOOGLE_CLOUD_PROJECT"
echo ""

# Build and push Docker image first (Terraform doesn't build images)
echo "🐳 Building and pushing Docker image..."
gcloud builds submit . \
  --tag "${REGION}-docker.pkg.dev/${GOOGLE_CLOUD_PROJECT}/financial-copilot/backend:latest" \
  --project="$GOOGLE_CLOUD_PROJECT" \
  --quiet 2>/dev/null || {
    # Artifact Registry repo might not exist yet — create it first
    gcloud artifacts repositories create financial-copilot \
      --repository-format=docker \
      --location="$REGION" \
      --project="$GOOGLE_CLOUD_PROJECT" --quiet
    gcloud builds submit . \
      --tag "${REGION}-docker.pkg.dev/${GOOGLE_CLOUD_PROJECT}/financial-copilot/backend:latest" \
      --project="$GOOGLE_CLOUD_PROJECT" --quiet
  }

# Run Terraform
cd terraform

# Create tfvars file
cat > terraform.tfvars << EOF
project_id     = "$GOOGLE_CLOUD_PROJECT"
region         = "$REGION"
gemini_api_key = "$GEMINI_API_KEY"
EOF

terraform init -upgrade
terraform plan  -var-file=terraform.tfvars
echo ""
read -p "Apply this plan? (yes/no): " confirm
if [ "$confirm" = "yes" ]; then
  terraform apply -var-file=terraform.tfvars -auto-approve
  echo ""
  echo "✅ Done! Your app URL:"
  terraform output app_url
else
  echo "Cancelled."
fi

# Clean up tfvars (contains sensitive data)
rm -f terraform.tfvars
cd ..
