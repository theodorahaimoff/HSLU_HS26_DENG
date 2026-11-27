terraform {
  required_version = ">= 1.5"

  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 6.0"
    }
  }
}

# Authentication comes from the environment (gcloud auth application-default login).
# No credentials or key files are referenced here.
provider "google" {
  project = var.project_id
  region  = var.region
}
