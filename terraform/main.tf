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

# --- Warehouse (three zones, like raw / staging / curated in the local PostgreSQL) ---------------
# One dataset per zone: access can be granted per zone, and the curated tables stay readable
# without exposing the raw zone. All three must be in the same location as the bucket.
locals {
  datasets = {
    raw     = { id = var.raw_dataset_id, description = "Raw zone: files of the data lake loaded unchanged, one partition per operating day." }
    staging = { id = var.staging_dataset_id, description = "Staging zone: views with typed columns, flags, delays and the weather join." }
    curated = { id = var.dataset_id, description = "Curated zone: rail stop events joined with MeteoSwiss weather, dimensions and the aggregate." }
  }
}

# The first version had a single dataset resource. These blocks keep it (no destroy, no data loss).
moved {
  from = google_bigquery_dataset.curated
  to   = google_bigquery_dataset.zones["curated"]
}

moved {
  from = google_bigquery_dataset_iam_member.pipeline_dataset
  to   = google_bigquery_dataset_iam_member.pipeline_dataset["curated"]
}

resource "google_bigquery_dataset" "zones" {
  for_each = local.datasets

  dataset_id                 = each.value.id
  location                   = var.region
  description                = each.value.description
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
  for_each = google_bigquery_dataset.zones

  dataset_id = each.value.dataset_id
  role       = "roles/bigquery.dataEditor"
  member     = "serviceAccount:${google_service_account.pipeline.email}"
}

# Needed to run query and load jobs; this role is only available at project level.
resource "google_project_iam_member" "pipeline_jobs" {
  project = var.project_id
  role    = "roles/bigquery.jobUser"
  member  = "serviceAccount:${google_service_account.pipeline.email}"
}

# --- Service account for the dashboard (read only) -----------------------------
# The Streamlit dashboard only reads the curated tables. It gets its own account instead of the
# pipeline key, so a leaked dashboard key cannot change or delete data (least privilege, Week 4).
# No rights on the bucket, the raw zone or the staging zone.
resource "google_service_account" "dashboard" {
  project      = var.project_id
  account_id   = var.dashboard_service_account_id
  display_name = "Rail weather dashboard (read only)"

  depends_on = [google_project_service.apis]
}

resource "google_bigquery_dataset_iam_member" "dashboard_curated" {
  dataset_id = google_bigquery_dataset.zones["curated"].dataset_id
  role       = "roles/bigquery.dataViewer"
  member     = "serviceAccount:${google_service_account.dashboard.email}"
}

# Reading a table with SQL is a query job, and jobUser is only available at project level.
resource "google_project_iam_member" "dashboard_jobs" {
  project = var.project_id
  role    = "roles/bigquery.jobUser"
  member  = "serviceAccount:${google_service_account.dashboard.email}"
}
