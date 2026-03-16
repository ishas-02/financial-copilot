output "app_url" {
  description = "Your live app URL — open this in your browser"
  value       = google_cloud_run_v2_service.app.uri
}

output "firestore_database" {
  description = "Firestore database name"
  value       = google_firestore_database.main.name
}
