output "bucket_name" {
  description = "Data lake bucket, use as GCS_BUCKET in .env."
  value       = google_storage_bucket.datalake.name
}

output "dataset_id" {
  description = "BigQuery dataset, use as BQ_DATASET in .env."
  value       = google_bigquery_dataset.curated.dataset_id
}

output "pipeline_service_account_email" {
  description = "Service account the pipeline runs as. Create its key with gcloud (see README)."
  value       = google_service_account.pipeline.email
}
