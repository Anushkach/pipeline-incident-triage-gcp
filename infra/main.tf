terraform {
  required_version = ">= 1.6"
  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 7.0"
    }
    random = {
      source  = "hashicorp/random"
      version = "~> 3.6"
    }
  }
}

provider "google" {
  project               = var.project_id
  region                = var.region
  user_project_override = true
  billing_project       = var.project_id
}

data "google_project" "this" {}

# Roles and identity pools are soft-deleted by Google, so a suffix allows a clean rebuild.
resource "random_id" "suffix" {
  byte_length = 3
}

locals {
  suffix = random_id.suffix.hex
}

# APIs stay enabled after destroy because other workloads share this project.
resource "google_project_service" "api" {
  for_each = toset([
    "aiplatform.googleapis.com",
    "artifactregistry.googleapis.com",
    "dlp.googleapis.com",
    "iamcredentials.googleapis.com",
    "modelarmor.googleapis.com",
    "sts.googleapis.com",
  ])
  service            = each.value
  disable_on_destroy = false
}

resource "google_storage_bucket" "pipeline" {
  name                        = "${var.project_id}-pit-${local.suffix}"
  location                    = var.region
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"
  force_destroy               = true
  labels                      = var.labels
}

resource "google_artifact_registry_repository" "images" {
  repository_id = "pit-images"
  location      = var.region
  format        = "DOCKER"
  labels        = var.labels
  depends_on    = [google_project_service.api]
}

resource "google_vertex_ai_endpoint" "classifier" {
  name         = tostring(5804000000 + parseint(substr(local.suffix, 0, 4), 16))
  display_name = "pit-incident-classifier"
  description  = "Incident routing model. Versions are deployed only by the GitHub deployment workflow."
  location     = var.region
  labels       = var.labels
  depends_on   = [google_project_service.api]

  lifecycle {
    ignore_changes = [traffic_split]
  }
}
