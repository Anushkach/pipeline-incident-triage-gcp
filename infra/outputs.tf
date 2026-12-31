# Names and ids only. There are no keys or passwords in this project.
output "env" {
  description = "Settings for .env and for GitHub Actions variables."
  value = {
    GCP_PROJECT             = var.project_id
    GCP_REGION              = var.region
    PIPELINE_BUCKET         = google_storage_bucket.pipeline.name
    IMAGE_REPOSITORY        = "${var.region}-docker.pkg.dev/${var.project_id}/${google_artifact_registry_repository.images.repository_id}/classifier"
    ENDPOINT_ID             = google_vertex_ai_endpoint.classifier.name
    PIPELINE_SA             = google_service_account.pipeline.email
    TRAINER_SA              = google_service_account.trainer.email
    DEPLOYER_SA             = google_service_account.deployer.email
    WIF_PROVIDER            = google_iam_workload_identity_pool_provider.github.name
    DLP_INSPECT_TEMPLATE    = google_data_loss_prevention_inspect_template.pii.id
    DLP_DEIDENTIFY_TEMPLATE = google_data_loss_prevention_deidentify_template.pii.id
    MODEL_ARMOR_TEMPLATE    = google_model_armor_template.guard.name
  }
}
