locals {
  labels = {
    app        = "medical-cost-map"
    managed-by = "terraform"
  }
}

resource "google_project_service" "apis" {
  for_each = toset([
    "storage.googleapis.com",
    "iam.googleapis.com",
    "cloudresourcemanager.googleapis.com",
  ])
  service            = each.value
  disable_on_destroy = false
}

# --- Data buckets -----------------------------------------------------------------
#
# raw     price files as downloaded (only when the pipeline runs with --keep-raw); disposable
# staged  the pipeline's working Parquet: hospitals, price-file index, charges, rates
# site    static output served to the website: JSON shards + the open dataset
# models  large artifacts that don't belong in git (reference data, models, archives)

resource "google_storage_bucket" "raw" {
  name                        = "${var.project_id}-raw"
  location                    = var.region
  storage_class               = "STANDARD"
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"
  labels                      = local.labels

  # Re-fetchable from hospitals, so no soft-delete copies and a short lifetime.
  soft_delete_policy {
    retention_duration_seconds = 0
  }
  lifecycle_rule {
    condition {
      age = var.raw_retention_days
    }
    action {
      type = "Delete"
    }
  }

  depends_on = [google_project_service.apis]
}

resource "google_storage_bucket" "staged" {
  name                        = "${var.project_id}-staged"
  location                    = var.region
  storage_class               = "STANDARD"
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"
  labels                      = local.labels

  # Keep recent overwritten versions so a bad pipeline run can be rolled back.
  versioning {
    enabled = true
  }
  lifecycle_rule {
    condition {
      days_since_noncurrent_time = 14
    }
    action {
      type = "Delete"
    }
  }
  lifecycle_rule {
    condition {
      num_newer_versions = 3
    }
    action {
      type = "Delete"
    }
  }

  depends_on = [google_project_service.apis]
}

resource "google_storage_bucket" "site" {
  name                        = "${var.project_id}-site"
  location                    = var.region
  storage_class               = "STANDARD"
  uniform_bucket_level_access = true
  public_access_prevention    = var.site_public ? "inherited" : "enforced"
  labels                      = local.labels

  cors {
    origin          = ["*"]
    method          = ["GET", "HEAD"]
    response_header = ["Content-Type", "Content-Encoding", "Cache-Control"]
    max_age_seconds = 3600
  }

  depends_on = [google_project_service.apis]
}

resource "google_storage_bucket_iam_member" "site_public_read" {
  count  = var.site_public ? 1 : 0
  bucket = google_storage_bucket.site.name
  role   = "roles/storage.objectViewer"
  member = "allUsers"
}

resource "google_storage_bucket" "models" {
  name                        = "${var.project_id}-models"
  location                    = var.region
  storage_class               = "STANDARD"
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"
  labels                      = local.labels

  versioning {
    enabled = true
  }

  depends_on = [google_project_service.apis]
}

# --- Pipeline identity ------------------------------------------------------------
#
# For scheduled runs later (Cloud Run jobs etc.). Local runs use your own credentials.
# No keys are created; attach this account to compute or impersonate it.

resource "google_service_account" "pipeline" {
  account_id   = "pipeline"
  display_name = "Medical Cost Map data pipeline"
  depends_on   = [google_project_service.apis]
}

resource "google_storage_bucket_iam_member" "pipeline_rw" {
  for_each = {
    raw    = google_storage_bucket.raw.name
    staged = google_storage_bucket.staged.name
    site   = google_storage_bucket.site.name
    models = google_storage_bucket.models.name
  }
  bucket = each.value
  role   = "roles/storage.objectAdmin"
  member = "serviceAccount:${google_service_account.pipeline.email}"
}
