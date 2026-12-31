# Only additive google_*_iam_member resources are used, so existing project access is never replaced.

resource "google_service_account" "pipeline" {
  account_id   = "pit-pipeline"
  display_name = "Incident triage: runs the ML pipeline"
}

resource "google_service_account" "trainer" {
  account_id   = "pit-gh-trainer"
  display_name = "Incident triage: GitHub training workflow"
}

resource "google_service_account" "deployer" {
  account_id   = "pit-gh-deployer"
  display_name = "Incident triage: GitHub deployment workflow"
}

# Pipeline runtime
resource "google_project_iam_member" "pipeline_vertex" {
  project = var.project_id
  role    = "roles/aiplatform.user"
  member  = google_service_account.pipeline.member
}

resource "google_storage_bucket_iam_member" "pipeline_bucket" {
  for_each = toset(["roles/storage.objectAdmin", "roles/storage.legacyBucketReader"])
  bucket   = google_storage_bucket.pipeline.name
  role     = each.value
  member   = google_service_account.pipeline.member
}

resource "google_artifact_registry_repository_iam_member" "pipeline_pull" {
  repository = google_artifact_registry_repository.images.name
  location   = var.region
  role       = "roles/artifactregistry.reader"
  member     = google_service_account.pipeline.member
}

# Training workflow: push an image and start a pipeline. It cannot deploy.
resource "google_project_iam_custom_role" "trainer" {
  role_id     = "pitTrainer_${local.suffix}"
  title       = "Incident triage trainer"
  permissions = ["aiplatform.pipelineJobs.create", "aiplatform.pipelineJobs.get"]
}

resource "google_project_iam_member" "trainer" {
  project = var.project_id
  role    = google_project_iam_custom_role.trainer.name
  member  = google_service_account.trainer.member
}

resource "google_artifact_registry_repository_iam_member" "trainer_push" {
  repository = google_artifact_registry_repository.images.name
  location   = var.region
  role       = "roles/artifactregistry.writer"
  member     = google_service_account.trainer.member
}

resource "google_service_account_iam_member" "trainer_runs_pipeline_as" {
  service_account_id = google_service_account.pipeline.name
  role               = "roles/iam.serviceAccountUser"
  member             = google_service_account.trainer.member
}

# Deployment workflow: read models and deploy them. It has no models.update, so it cannot approve one.
resource "google_project_iam_custom_role" "deployer" {
  role_id = "pitDeployer_${local.suffix}"
  title   = "Incident triage deployer"
  permissions = [
    "aiplatform.endpoints.deploy",
    "aiplatform.endpoints.get",
    "aiplatform.endpoints.predict",
    "aiplatform.endpoints.undeploy",
    "aiplatform.endpoints.update",
    "aiplatform.models.get",
    "aiplatform.operations.list",
  ]
}

resource "google_project_iam_member" "deployer" {
  project = var.project_id
  role    = google_project_iam_custom_role.deployer.name
  member  = google_service_account.deployer.member
}

# Keyless GitHub login. The key joins repository, ref and environment, so each workflow
# can only become its own service account.
resource "google_iam_workload_identity_pool" "github" {
  workload_identity_pool_id = "pit-github-${local.suffix}"
  display_name              = "Incident triage GitHub"
  depends_on                = [google_project_service.api]
}

resource "google_iam_workload_identity_pool_provider" "github" {
  workload_identity_pool_id          = google_iam_workload_identity_pool.github.workload_identity_pool_id
  workload_identity_pool_provider_id = "github-actions"
  attribute_condition                = "assertion.repository == '${var.github_repository}' && assertion.ref == 'refs/heads/main'"
  attribute_mapping = {
    "google.subject"        = "assertion.sub"
    "attribute.environment" = "has(assertion.environment) ? assertion.environment : 'none'"
  }
  oidc {
    issuer_uri = "https://token.actions.githubusercontent.com"
  }
}

resource "google_service_account_iam_member" "github" {
  for_each = {
    training   = google_service_account.trainer.name
    production = google_service_account.deployer.name
  }
  service_account_id = each.value
  role               = "roles/iam.workloadIdentityUser"
  member             = "principalSet://iam.googleapis.com/${google_iam_workload_identity_pool.github.name}/attribute.environment/${each.key}"
}

# Vertex AI's own agents pull the image for pipeline steps and for the endpoint.
resource "google_artifact_registry_repository_iam_member" "vertex_agents_pull" {
  for_each   = toset(["gcp-sa-aiplatform", "gcp-sa-aiplatform-cc"])
  repository = google_artifact_registry_repository.images.name
  location   = var.region
  role       = "roles/artifactregistry.reader"
  member     = "serviceAccount:service-${data.google_project.this.number}@${each.value}.iam.gserviceaccount.com"
}
