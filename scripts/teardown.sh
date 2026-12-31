#!/usr/bin/env bash
# Remove everything this project created. Models are removed first because Terraform does not manage them.
set -euo pipefail
cd "$(dirname "$0")/.."
set -a; source .env; set +a
region=(--project "$GCP_PROJECT" --region "$GCP_REGION")

for id in $(gcloud ai endpoints describe "$ENDPOINT_ID" "${region[@]}" --format='value[delimiter=" "](deployedModels[].id)'); do
  gcloud ai endpoints undeploy-model "$ENDPOINT_ID" "${region[@]}" --deployed-model-id "$id"
done
if gcloud ai models describe incident-classifier "${region[@]}" >/dev/null 2>&1; then
  gcloud ai models delete incident-classifier "${region[@]}" --quiet
fi
terraform -chdir=infra destroy
