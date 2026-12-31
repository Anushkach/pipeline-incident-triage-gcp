# Pipeline incident triage on Google Cloud

When a data pipeline fails, this prototype sends the incident to the right team and writes a safe handover note. The users are the on-call engineers of a data platform team at a clothing manufacturer. It was built for the Applied AI Deployment assessment (MSc in Data Science and AI, University of Moratuwa).

- **ML model:** a text classifier on a Vertex AI endpoint predicts one of five incident categories and its team.
- **Foundation model:** Gemini 3.5 Flash (`gemini-3.5-flash`) on Vertex AI writes the handover note from redacted text.
- **Data:** fully synthetic. All names, emails, phone numbers and employee IDs are invented.

![Architecture](docs/architecture.png)

**New here? Start with the [project guide](docs/project-guide.md).**

One-page [technical decision note](docs/technical-decision-note.md) · [Evidence](docs/evidence/README.md) · [Proposal](docs/proposal.md)

## Where each requirement is met

| Requirement | Where |
|---|---|
| Automated cloud ML pipeline | [`pipeline/build_pipeline.py`](pipeline/build_pipeline.py), [`train.yml`](.github/workflows/train.yml) |
| Evaluation gate | [`config/release_criteria.json`](config/release_criteria.json), [`ml/gate.py`](src/incident_triage/ml/gate.py) |
| Local test of a failing model | [`scripts/gate_failure_demo.py`](scripts/gate_failure_demo.py) |
| Registry, versions, approval | [`ml/register.py`](src/incident_triage/ml/register.py), [`scripts/registry.py`](scripts/registry.py) |
| Separate deployment workflow | [`deploy.yml`](.github/workflows/deploy.yml), [`scripts/deploy_model.py`](scripts/deploy_model.py) |
| Authenticated inference and verification | [`infra/identity.tf`](infra/identity.tf), `verify()` in [`scripts/deploy_model.py`](scripts/deploy_model.py) |
| Rollback | [Rollback](#rollback) |
| PII protection | [`fm/redact.py`](src/incident_triage/fm/redact.py), [`infra/safety.tf`](infra/safety.tf) |
| Output validation | [`fm/validate.py`](src/incident_triage/fm/validate.py) |
| Guardrails | [`fm/armor.py`](src/incident_triage/fm/armor.py), [`fm/validate.py`](src/incident_triage/fm/validate.py) |
| Dependency failures | [`service.py`](src/incident_triage/service.py), [`fm/gemini.py`](src/incident_triage/fm/gemini.py) |

## Run it locally

This needs Python 3.12 and no cloud account.

```bash
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
python -m pytest -q
PYTHONPATH=src python scripts/gate_failure_demo.py
```

The last command trains a model on corrupted labels. It shows the gate rejecting it with no calls to the registry.

## Deploy it

You need a Google Cloud project with billing, `gcloud`, Terraform 1.6 or later, and the GitHub CLI.

1. **Log in and enable the two APIs Terraform needs.**
   ```bash
   gcloud auth application-default login
   gcloud services enable serviceusage.googleapis.com cloudresourcemanager.googleapis.com
   ```
2. **Create the infrastructure.** Edit `terraform.tfvars` with your project and repository first.
   ```bash
   cp infra/example.tfvars infra/terraform.tfvars
   terraform -chdir=infra init
   terraform -chdir=infra apply
   bash scripts/write_env.sh --github
   ```
3. **Create two GitHub environments:** `training`, and `production` with yourself as a required reviewer.
4. **Train.** Run **Train and register model** in GitHub Actions. A passing model becomes a new `candidate` version.
5. **Approve.** Read the metrics, then approve the version.
   ```bash
   export PYTHONPATH=src
   python scripts/registry.py list
   python scripts/registry.py approve 1 --by YOUR_GITHUB_USER --reason "Metrics reviewed"
   ```
6. **Deploy.** Run **Deploy approved model** with that version number and approve the `production` environment.

## Triage an incident

```bash
export PYTHONPATH=src
python -m incident_triage.cli events/permission.json
python -m incident_triage.cli events/prompt_injection.json
python -m incident_triage.cli events/permission.json --fault gemini-timeout
```

The `--fault` options `gemini-timeout`, `gemini-missing`, `endpoint-down` and `redaction-down` make a real call that fails. The options `unsafe-reply` and `invalid-reply` replace Gemini's reply with a bad one, because a well-behaved model rarely produces one on request.

## Rollback

Run **Deploy approved model** with the number of an older approved version. The approval alias `approved-vN` stays on each version, so older ones remain eligible. The workflow then:

1. refuses the version if it has no approval;
2. deploys it while the current version stays loaded;
3. checks that the endpoint reports the requested version, routes all five known incidents correctly, and refuses a request without credentials;
4. removes the replaced version only after those checks pass, or returns traffic to it if they fail.

A live rollback was not run. Automated tests cover the steps, including a failed check. Allow about 20 minutes, because Vertex AI has to start a machine for the older version.

## Clean up

```bash
bash scripts/teardown.sh
```

This undeploys and deletes the models, then runs `terraform destroy`. The endpoint is the main cost because its machine runs until it is undeployed. APIs stay enabled in case other work in the project uses them.

## Limits

- The same author wrote the training and test wording, so the scores are higher than real logs would give. A real release needs labelled incidents from production.
- The first model failed the gate with macro-F1 0.62. More training wording was added, and the design was chosen by cross-validation on training data. The thresholds and test rows did not change.
- The classifier always picks one of its five categories. A vague message such as `events/unclear.json` scored 0.54, just above the 0.50 cut-off, and was routed without a person. The cut-off was [chosen from cross-validation](docs/evidence/score-cutoff.txt), so it was not raised to fit one example. A real system needs an "other" category.
- Personal data patterns cover Sri Lankan phone and identity numbers. Other formats rely on Sensitive Data Protection.
- Approval is an alias. The deployment workflow has no permission to set it, but a project owner does. So does the pipeline's service account, whose Vertex AI User role is broader than it needs.

## Reused work and own work

The starting ideas came from the workshop repositories by Ravindu Nirmal Fernando (MIT licence): [SageMaker workshop](https://github.com/rav94/sagemaker-ai-signal-to-action-workshop) and [Bedrock workshop](https://github.com/rav94/ai-signal-insight-action-workshop). These patterns were followed:

- a TF-IDF and logistic regression classifier with an evaluation gate, pending approval, and a separate deployment workflow using keyless login;
- a structured reply from the foundation model, checked against a fixed format and retried once.

The AWS code was not copied. The use case, data, Vertex AI pipeline, Terraform, release checks, redaction, Model Armor screening, evidence checks, fallbacks and tests were written for this project. Claude Code, an AI coding assistant, was used to write them.

The demo video replays the recorded output of real commands. Its narration is a synthetic voice made with Qwen3-TTS 1.7B CustomVoice, which is not part of the system.
