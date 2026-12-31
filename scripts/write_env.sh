#!/usr/bin/env bash
# Copy Terraform outputs to .env, and to GitHub Actions variables with --github.
set -euo pipefail
cd "$(dirname "$0")/.."
terraform -chdir=infra output -json env | python3 -c \
  'import json,sys; print("\n".join(f"{k}={v}" for k, v in json.load(sys.stdin).items()))' > .env
echo "Wrote .env"
if [[ "${1:-}" == "--github" ]]; then
  gh variable set --env-file .env
fi
