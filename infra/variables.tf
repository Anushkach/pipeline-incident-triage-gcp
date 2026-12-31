variable "project_id" {
  type        = string
  description = "Existing Google Cloud project to deploy into."
}

variable "region" {
  type    = string
  default = "us-central1"
}

variable "github_repository" {
  type        = string
  description = "GitHub repository allowed to authenticate, as owner/name."
}

variable "labels" {
  type    = map(string)
  default = { app = "pipeline-incident-triage" }
}
