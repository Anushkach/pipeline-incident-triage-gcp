# Technical decision note

**Purpose.** Route failed data pipelines to the right team and give that team a safe handover note. A person always makes the fix.

**Architecture.** Vertex AI Pipelines runs data validation, training, evaluation, the gate, and registration. GitHub Actions has two workflows. Training can only start pipelines, and deployment can only deploy. Each logs in without a stored key, using its own service account, and only from the main branch. Terraform creates the infrastructure in an existing shared project and adds permissions without replacing existing ones. I chose TF-IDF with logistic regression because it is quick, cheap and good enough to test the release process.

**Release criteria.** The thresholds were set before the first result.

| Metric | Minimum | Reason |
|:--------------|:----|:-----------------------------|
| Macro-F1 | 0.75 | Every category goes to a different team, so all count equally |
| Access permission recall | 0.80 | Missing these is the failure scenario in the proposal |
| Lowest recall of any class | 0.60 | A good average must not hide a class the model cannot recognise |
| Test rows | 100 | Avoids judging a release on too little evidence |

The test uses message templates never seen in training. My first model scored 0.62 macro-F1 and was rejected. I added training wording and left the thresholds and test rows alone. The released version scored 0.97, with 1.00 permission recall and 0.83 lowest class recall. A model trained on 70% wrong labels scored 0.18 and was rejected, both locally and in the cloud. Registration checks the gate a second time, so it cannot be skipped.

**Approval.** A passing model is registered as a `candidate`. A person reviews its metrics and adds the alias `approved-vN`. The deployment workflow refuses any version without it, has no permission to add it, and also waits for a reviewer in GitHub.

**Foundation model.** Gemini 3.5 Flash (`gemini-3.5-flash`) on Vertex AI writes the note. A Flash model suits a short, structured note. It runs in the `global` location, which is acceptable for synthetic data, but real data with residency rules would need a regional model. There are checks on both sides of the call.

- *Before the call:* local rules and Sensitive Data Protection remove personal data and secrets, and the result is scanned again. Model Armor screens the text for prompt injection.
- *After the call:* our code checks the format, that evidence is quoted word for word, that numbers appear in the log, and that there are no dangerous commands, links or personal data. Model Armor then screens the reply.

**Failure handling.** If redaction or screening fails, Gemini is not called. Temporary Gemini errors are retried up to three attempts, and an invalid reply is retried once. An unsafe reply is never retried. In every other case the engineer gets a fixed template marked for human review. If the ML endpoint fails or its score is below 0.50, the incident goes to manual triage. In cross-validation, 0.50 was the lowest cut-off with at least 98% of automatic routing correct.

**Rollback.** Run the deployment workflow with an older approved version. The current version stays loaded until the endpoint reports the requested version, routes five known incidents correctly and refuses a request without credentials. If a check fails, traffic returns to the version that was serving and that version is checked again.

**Main limit.** The data is synthetic and I wrote both the training and test wording, so real accuracy will be lower. The model also has no "other" category, so a vague message can be routed to the wrong team. Production use needs labelled real incidents and monitoring for new kinds of failure.
