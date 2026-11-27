locals {
  bucket_name = coalesce(var.bucket_name, "${var.project_id}-datalake")
}

# --- APIs -----------------------------------------------------------------
resource "google_project_service" "apis" {
  for_each = toset([
    "storage.googleapis.com",
    "bigquery.googleapis.com",
    "iam.googleapis.com",
  ])

  project            = var.project_id
  service            = each.value
  disable_on_destroy = false
}

# --- Data lake (raw files) ------------------------------------------------
resource "google_storage_bucket" "datalake" {
  name                        = local.bucket_name
  location                    = var.region
  storage_class               = "STANDARD"
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"
  force_destroy               = var.allow_destroy_with_data

  depends_on = [google_project_service.apis]
}

# --- Warehouse (curated tables) ---------------------------------------------
resource "google_bigquery_dataset" "curated" {
  dataset_id                 = var.dataset_id
  location                   = var.region
  description                = "Curated tables: rail stop events joined with MeteoSwiss weather."
  delete_contents_on_destroy = var.allow_destroy_with_data

  depends_on = [google_project_service.apis]
}

# --- Service account for the pipeline -----------------------------------------
# The key for this account is created by hand with gcloud and never committed (see README).
resource "google_service_account" "pipeline" {
  project      = var.project_id
  account_id   = var.pipeline_service_account_id
  display_name = "Rail weather pipeline"

  depends_on = [google_project_service.apis]
}

resource "google_storage_bucket_iam_member" "pipeline_bucket" {
  bucket = google_storage_bucket.datalake.name
  role   = "roles/storage.objectAdmin"
  member = "serviceAccount:${google_service_account.pipeline.email}"
}

resource "google_bigquery_dataset_iam_member" "pipeline_dataset" {
  dataset_id = google_bigquery_dataset.curated.dataset_id
  role       = "roles/bigquery.dataEditor"
  member     = "serviceAccount:${google_service_account.pipeline.email}"
}

# Needed to run query and load jobs; this role is only available at project level.
resource "google_project_iam_member" "pipeline_jobs" {
  project = var.project_id
  role    = "roles/bigquery.jobUser"
  member  = "serviceAccount:${google_service_account.pipeline.email}"
}
