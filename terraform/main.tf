terraform {
  required_version = ">= 1.5"
  required_providers {
    google = { source = "hashicorp/google", version = "~> 5.0" }
  }
}

provider "google" {
  project = var.project_id
  region  = var.region
}

# ── Enable APIs ───────────────────────────────────────────────
resource "google_project_service" "apis" {
  for_each = toset([
    "run.googleapis.com",
    "firestore.googleapis.com",
    "cloudbuild.googleapis.com",
    "secretmanager.googleapis.com",
    "artifactregistry.googleapis.com",
  ])
  service            = each.value
  disable_on_destroy = false
}

# ── Firestore database ────────────────────────────────────────
resource "google_firestore_database" "main" {
  name        = "(default)"
  location_id = var.region
  type        = "FIRESTORE_NATIVE"
  depends_on  = [google_project_service.apis]
}

# ── Secret Manager for Gemini API key ─────────────────────────
resource "google_secret_manager_secret" "gemini_key" {
  secret_id  = "gemini-api-key"
  replication { auto {} }
  depends_on = [google_project_service.apis]
}

resource "google_secret_manager_secret_version" "gemini_key" {
  secret      = google_secret_manager_secret.gemini_key.id
  secret_data = var.gemini_api_key
}

# ── Artifact Registry ─────────────────────────────────────────
resource "google_artifact_registry_repository" "repo" {
  location      = var.region
  repository_id = "financial-copilot"
  format        = "DOCKER"
  depends_on    = [google_project_service.apis]
}

# ── Cloud Run service ─────────────────────────────────────────
resource "google_cloud_run_v2_service" "app" {
  name     = "financial-copilot"
  location = var.region

  template {
    containers {
      image = "${var.region}-docker.pkg.dev/${var.project_id}/financial-copilot/backend:latest"

      resources { limits = { cpu = "1", memory = "512Mi" } }

      env { name = "GOOGLE_CLOUD_PROJECT", value = var.project_id }
      env { name = "USE_FIRESTORE",        value = "true" }
      env { name = "GEMINI_MODEL",         value = "gemini-2.5-flash" }
      env {
        name = "GEMINI_API_KEY"
        value_source {
          secret_key_ref {
            secret  = google_secret_manager_secret.gemini_key.secret_id
            version = "latest"
          }
        }
      }
    }
    scaling { min_instance_count = 0, max_instance_count = 3 }
  }
  depends_on = [google_project_service.apis]
}

# ── Allow public access ───────────────────────────────────────
resource "google_cloud_run_service_iam_member" "public" {
  location = var.region
  service  = google_cloud_run_v2_service.app.name
  role     = "roles/run.invoker"
  member   = "allUsers"
}

# ── Firestore IAM for Cloud Run ───────────────────────────────
resource "google_project_iam_member" "firestore_access" {
  project = var.project_id
  role    = "roles/datastore.user"
  member  = "serviceAccount:${data.google_compute_default_service_account.default.email}"
}

data "google_compute_default_service_account" "default" {}
