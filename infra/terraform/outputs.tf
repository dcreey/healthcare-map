output "buckets" {
  description = "Bucket names by purpose; mirrored in config/gcp.yaml for the pipeline."
  value = {
    raw    = google_storage_bucket.raw.name
    staged = google_storage_bucket.staged.name
    site   = google_storage_bucket.site.name
    models = google_storage_bucket.models.name
  }
}

output "pipeline_service_account" {
  value = google_service_account.pipeline.email
}
