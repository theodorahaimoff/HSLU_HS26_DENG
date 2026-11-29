variable "project_id" {
  description = "Google Cloud project ID (not the project name or number)."
  type        = string
}

variable "region" {
  description = "Location for the bucket and the BigQuery dataset. Cannot be changed later without recreating them."
  type        = string
  default     = "europe-west6" # Zurich
}

variable "bucket_name" {
  description = "Globally unique name of the data lake bucket. Defaults to <project_id>-datalake."
  type        = string
  default     = null
}

variable "dataset_id" {
  description = "BigQuery dataset for the curated tables (fact, dimensions, aggregate)."
  type        = string
  default     = "rail_weather"
}

variable "raw_dataset_id" {
  description = "BigQuery dataset for the raw zone: the files of the data lake, loaded one-to-one."
  type        = string
  default     = "rail_weather_raw"
}

variable "staging_dataset_id" {
  description = "BigQuery dataset for the staging views (typed, flagged, joined with weather)."
  type        = string
  default     = "rail_weather_staging"
}

variable "pipeline_service_account_id" {
  description = "Account ID of the service account the pipeline runs as."
  type        = string
  default     = "rail-weather-pipeline"
}

variable "allow_destroy_with_data" {
  description = "If true, terraform destroy also deletes bucket objects and dataset tables. Convenient for a student project; keep false for real data."
  type        = bool
  default     = true
}

variable "dashboard_service_account_id" {
  description = "Account ID of the read-only service account the Streamlit dashboard runs as."
  type        = string
  default     = "rail-weather-dashboard"
}
