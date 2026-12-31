# Project guide: how this was built and how to rebuild it

This guide is for a student or lecturer who has not seen the project before. It explains what the system does, how each part works, how to rebuild it in your own Google Cloud project, and what went wrong along the way.

You need basic Python and command-line skills. You do not need to know Vertex AI. To see it working without a cloud account, go straight to [Part A](#part-a-run-it-on-your-computer).

## 1. What the project does

When a data pipeline fails, someone has to read the error, decide which team can fix it, and write a handover note. This prototype does the first draft of that work:

1. It removes personal data from the alert.
2. A custom machine learning (ML) model picks one of five categories, and so the team.
3. Gemini, Google's foundation model, writes a short handover note.
4. Safety checks decide whether that note may be shown. If not, the engineer gets a fixed safe note.

A person always makes the fix. The assignment was about running AI safely, so most of the work is in the release process and the safety checks. The model itself is deliberately simple.

![Architecture: train and register, approve and deploy, triage an incident](architecture.png)

## 2. Results

| What was tested | Result |
|---|---|
| Normal model, on wording it had never seen | Macro-F1 0.97, passed and registered |
| Model trained with 70% wrong labels | Macro-F1 0.18, rejected locally and in the cloud |
| Deploying a version nobody approved | Refused |
| Live endpoint | Correct version, 5 of 5 known incidents, HTTP 401 without credentials |
| Alert containing personal data | All of it removed before Gemini was called |
| Prompt injection in an alert | Blocked before Gemini was called |
| Six simulated failures | All handled safely |
| Automated tests | 79 pass |

Macro-F1 is the average F1 score across the five categories, so each category counts equally. The real outputs are in the [evidence folder](evidence/README.md).

The cloud resources were deleted after the demonstration, so the endpoint no longer answers.

## 3. How each part works

### Data

[`data/generate_incidents.py`](../data/generate_incidents.py) creates 880 synthetic alerts, 176 for each category. Each alert comes from a hand-written template with random table names, numbers and context.

The test set is 120 rows from 30 templates, and none of those templates is used in training. Splitting by row instead would put near-copies of the training sentences in the test set and give a falsely high score.

| Category | Team |
|---|---|
| `schema_change` | `data-engineering` |
| `data_quality` | `data-governance` |
| `access_permission` | `platform-security` |
| `resource_limit` | `cloud-platform` |
| `upstream_delay` | `source-systems` |

### Model

The classifier turns words and short letter sequences into numbers (TF-IDF) and feeds them to logistic regression. It hides table names and numbers first, because they say nothing about the category. Training takes under a second. See [`ml/train.py`](../src/incident_triage/ml/train.py).

### Training pipeline and release gate

A push to `main` that changes the model code or data starts [`train.yml`](../.github/workflows/train.yml). It builds a container image and starts a Vertex AI pipeline with these steps:

**validate data → train → evaluate → gate → register, or reject**

The gate compares four scores with [fixed minimums](../config/release_criteria.json). A model that fails is not registered, and the pipeline run is marked as failed. The registration step checks the gate again, so it cannot be used to skip it.

### Approval

A model that passes is stored in Vertex AI Model Registry as a `candidate`. A person reads its scores and runs [`scripts/registry.py`](../scripts/registry.py), which adds the alias `approved-vN`. Vertex AI has no built-in approval status, so this alias is the approval record.

### Deployment

[`deploy.yml`](../.github/workflows/deploy.yml) is a separate workflow. It waits for a reviewer in GitHub, then [`scripts/deploy_model.py`](../scripts/deploy_model.py):

1. refuses the version if it has no approval alias;
2. deploys it while any current version stays loaded;
3. checks the version number, five known incidents, and that a request without credentials is refused;
4. removes the old version, or returns traffic to it if a check failed.

A rollback is the same workflow with an older approved version number.

### Triage application

[`service.py`](../src/incident_triage/service.py) runs these steps for each alert:

| Step | Tool | If it fails |
|---|---|---|
| Remove personal data | Our own patterns, then Sensitive Data Protection, then a second scan | Gemini is not called |
| Pick the team | ML model on the Vertex AI endpoint | Goes to manual triage |
| Screen the prompt | Model Armor | Gemini is not called |
| Write the note | Gemini 3.5 Flash | Up to three attempts for temporary errors, then the safe note |
| Check the note | Our own code: format, word-for-word evidence, numbers, dangerous commands, personal data | One retry if the note is invalid, none if it is unsafe |
| Screen the note | Model Armor | The safe note |

A score below 0.50 also goes to manual triage. [Cross-validation](evidence/score-cutoff.txt) showed that this was the lowest cut-off where at least 98% of automatic decisions were correct.

### Infrastructure and access

[Terraform](../infra) creates the cloud resources, so they can all be deleted together. GitHub logs in to Google Cloud with Workload Identity Federation, which means there is no key to store or leak. Each workflow has its own identity:

| Identity | Can do | Cannot do |
|---|---|---|
| Training workflow | Push an image, start a pipeline | Approve or deploy directly |
| Deployment workflow | Read and deploy a model | Approve a model |

The pipeline itself runs as a third identity with Google's general **Vertex AI User** role. That role allows more than registering a model, so a real system should replace it with a narrower one.

## 4. Rebuild it yourself

### Part A: run it on your computer

This needs Python 3.12 and Git, and no cloud account. Allow about 10 minutes.

```bash
git clone https://github.com/Anushkach/pipeline-incident-triage-gcp.git
cd pipeline-incident-triage-gcp
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
export PYTHONPATH=src

python data/generate_incidents.py
python -m pytest -q
python scripts/gate_failure_demo.py
python scripts/choose_score_cutoff.py
```

You should see:

- `Wrote 880 rows`
- `79 passed`
- `GATE: FAILED`, then `Calls made to Model Registry: 0`. This is the correct result, because the script trains a bad model on purpose.
- a table with 0.50 marked as chosen

### Part B: run it on Google Cloud

You need a Google Cloud project with billing where you are an owner, a GitHub account, and the `gcloud`, `terraform` (1.6 or later) and `gh` command-line tools. Allow one to two hours, most of it waiting. The endpoint is charged for as long as a model is deployed, so do the clean-up step on the same day.

**Step 1. Make your own copy of the repository.** Fork it on GitHub and clone your fork. Open the **Actions** tab and enable workflows, because GitHub turns them off in forks. Keep the fork public, because required reviewers on private repositories need a paid plan. Then repeat the setup from Part A.

**Step 2. Log in.**

```bash
gcloud auth login
gcloud auth application-default login
gcloud config set project YOUR_PROJECT_ID
gcloud auth application-default set-quota-project YOUR_PROJECT_ID
gh auth login --web --scopes workflow
gh repo set-default YOUR_GITHUB_USER/pipeline-incident-triage-gcp
```

**Step 3. Enable the APIs that Terraform needs first.** Wait two minutes afterwards.

```bash
gcloud services enable serviceusage.googleapis.com \
  cloudresourcemanager.googleapis.com dlp.googleapis.com sts.googleapis.com
```

**Step 4. Create the infrastructure.** Put your project ID and `YOUR_GITHUB_USER/pipeline-incident-triage-gcp` in `terraform.tfvars`.

```bash
cp infra/example.tfvars infra/terraform.tfvars
nano infra/terraform.tfvars
terraform -chdir=infra init
terraform -chdir=infra apply
bash scripts/write_env.sh --github
```

Read the plan before you type `yes`. In a new copy it should only add resources. The last command saves the resource names to `.env` and to your GitHub repository variables.

**Step 5. Create the two GitHub environments.** Only `production` needs a reviewer.

```bash
REPO=YOUR_GITHUB_USER/pipeline-incident-triage-gcp
ID=$(gh api user --jq .id)
POLICY='"deployment_branch_policy":{"protected_branches":false,"custom_branch_policies":true}'
echo "{$POLICY}" | gh api -X PUT repos/$REPO/environments/training --input -
echo "{\"reviewers\":[{\"type\":\"User\",\"id\":$ID}],$POLICY}" |
  gh api -X PUT repos/$REPO/environments/production --input -
for e in training production; do
  gh api -X POST repos/$REPO/environments/$e/deployment-branch-policies -f name=main
done
```

**Step 6. Train a good model and a bad one.**

```bash
gh workflow run train.yml -f label_noise=0
gh workflow run train.yml -f label_noise=0.7
gh run list
```

Our successful runs took between 8 and 38 minutes. The first should end with `candidate registered, pending approval`. The second should end with `candidate rejected by the gate, nothing registered`. **GitHub shows a green tick for both**, because rejection is the expected result of the second run. In Vertex AI, that pipeline is marked as failed.

**Step 7. Approve the model.** Read the scores before you approve.

```bash
python scripts/registry.py list
python scripts/registry.py approve 1 --by YOUR_GITHUB_USER --reason "Metrics reviewed"
```

**Step 8. Deploy it.**

```bash
gh workflow run deploy.yml -f model_version=1
```

Open the run on GitHub, choose **Review deployments**, tick **production**, then choose **Approve and deploy**. Our deployment took 23 minutes. The log should end with `VERIFIED: version 1 is serving all traffic.`

**Step 9. Triage some incidents.**

```bash
python -m incident_triage.cli events/permission.json
python -m incident_triage.cli events/prompt_injection.json
python -m incident_triage.cli events/permission.json --fault gemini-timeout
python -m incident_triage.cli events/permission.json --fault unsafe-reply
```

Compare your output with the [saved results](evidence/triage). Gemini's wording changes from run to run, but the team and the safety decisions should match.

**Step 10. Clean up.**

```bash
bash scripts/teardown.sh
```

Type `yes` when Terraform asks. Then check in the Google Cloud console that the endpoint, model and bucket are gone. We ran these same clean-up steps one at a time and did not run the script itself.

## 5. What went wrong and how it was fixed

| Problem | Cause | Fix |
|---|---|---|
| The first model failed the gate, with macro-F1 0.62 | Too little variety in the training wording | Added training templates and chose the design by cross-validation on training data. The thresholds and test rows did not change |
| A saved model could not be loaded | A function was defined in the script that trained it | Moved it to its own file, [`ml/features.py`](../src/incident_triage/ml/features.py) |
| Terraform stopped with error 403 | The Service Usage API was off | Enabled it first (step 3) |
| Gemini 2.5 Flash returned 404 | It was not available to the project | Used Gemini 3.5 Flash in the `global` location |
| The first two training runs failed within seconds | Vertex AI could not read the image repository | Gave its service agents read access in Terraform |
| One pipeline step waited 24 minutes | An internal error at Google, followed by an automatic retry | Waited. Later steps took about 3 minutes |
| One test file took 27 seconds | The maths library used too many threads | Limited it to one thread. It now takes about 1 second |
| Full-screen screenshots were pushed to the public repository | New files were committed without looking at them | Replaced with cropped versions. Always check `git status` before committing |

**If you use a brand-new Google Cloud project**, Terraform may report that a `gcp-sa-aiplatform` service account does not exist. Google creates these accounts when Vertex AI is first used. We used an existing project and could not test this, but these steps should help:

1. Run `gcloud beta services identity create --service=aiplatform.googleapis.com`, then `terraform -chdir=infra apply` again.
2. If the account ending in `-cc` is still missing, start one training run. It will fail, but it makes Google create the account. Then apply again and repeat the training run.

## 6. How the work was done

The project was built in one afternoon, on 31 December 2026 (Sri Lanka time).

| Time | What happened |
|---|---|
| 13:18 | Read the brief and the workshop code, then chose the use case and Google Cloud |
| 13:50 to 14:08 | Wrote the data, model, gate, Terraform, triage application and tests, then pushed to GitHub |
| 14:08 to 14:50 | Fixed the image access problem, then ran the good and bad training runs |
| 14:58 | The project owner approved version 1 in the registry |
| 15:02 to 15:25 | The project owner approved the deployment, and version 1 went live |
| 15:26 | Ran every scenario on the live endpoint and saved the evidence |
| 16:00 to 16:25 | Made the demo video |
| 16:38 | Deleted the cloud resources |

**Who did what.** The project owner chose the platform, agreed the use case, decided to manage the infrastructure with Terraform, and approved the model and its deployment. Claude Code, an AI coding assistant, wrote the code, tests and documents, and ran the commands.

**The demo video** replays the recorded output of real commands. A synthetic voice, Qwen3-TTS 1.7B, reads the narration. To record your own, follow the [demo script](demo-script.md).

## 7. Limits and next steps

- **The data is synthetic.** The training and test wording came from the same author, so real accuracy will be lower. The next step is to label real incidents.
- **There is no "other" category.** A vague alert scored 0.54 and was routed without a person. Adding that category is the most useful improvement to the model.
- **No live rollback was run.** The steps are covered by automated tests with a simulated endpoint.
- **Nothing watches the model after release.** A real system needs alerts for errors, slow replies and new kinds of incident.
- **The approval is only as strong as the project's permissions.** The deployment workflow cannot add it, but a project owner can, and so could changed pipeline code, because of the broad role described in section 3.

## 8. Where to find things

| Path | Contents |
|---|---|
| [`src/incident_triage/ml`](../src/incident_triage/ml) | Data checks, training, evaluation, gate, registration, prediction server |
| [`src/incident_triage/fm`](../src/incident_triage/fm) | Redaction, Model Armor, Gemini, output checks |
| [`src/incident_triage/service.py`](../src/incident_triage/service.py) | The triage workflow and its fallbacks |
| [`pipeline`](../pipeline) | Vertex AI pipeline definition |
| [`scripts`](../scripts) | Approve, deploy, test the gate, clean up |
| [`infra`](../infra) | Terraform |
| [`.github/workflows`](../.github/workflows) | Tests, training, deployment |
| [`tests`](../tests) | 79 automated tests |
| [`docs/technical-decision-note.md`](technical-decision-note.md) | One page on why it was designed this way |

The [README](../README.md) shows where each marking requirement is met and lists the workshop ideas that were reused.

If you are a student on this module, use this guide to learn the method, and build your submission around your own use case and data.
