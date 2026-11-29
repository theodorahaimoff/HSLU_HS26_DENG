output "bucket_name" {
  description = "Data lake bucket, use as GCS_BUCKET in .env."
  value       = google_storage_bucket.datalake.name
}

output "dataset_id" {
  description = "Curated BigQuery dataset, use as BQ_DATASET in .env."
  value       = google_bigquery_dataset.zones["curated"].dataset_id
}

output "raw_dataset_id" {
  description = "Raw BigQuery dataset, use as BQ_DATASET_RAW in .env."
  value       = google_bigquery_dataset.zones["raw"].dataset_id
}

output "staging_dataset_id" {
  description = "Staging BigQuery dataset, use as BQ_DATASET_STAGING in .env."
  value       = google_bigquery_dataset.zones["staging"].dataset_id
}

output "pipeline_service_account_email" {
  description = "Service account the pipeline runs as. Create its key with gcloud (see README)."
  value       = google_service_account.pipeline.email
}

output "dashboard_service_account_email" {
  description = "Read-only service account of the dashboard. Create its key with gcloud (see README, dashboard)."
  value       = google_service_account.dashboard.email
}
