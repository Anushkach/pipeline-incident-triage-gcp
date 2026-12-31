# Evidence

All results are from 31 December 2026. Text files are unedited command output. The cloud resources are deleted after the demonstration, so the endpoint no longer answers.

| Criterion | Evidence |
|---|---|
| Automated cloud pipeline | [Passing training run](https://github.com/Anushkach/pipeline-incident-triage-gcp/actions/runs/52933384747), with every Vertex AI step listed |
| Evaluation gate | [Scores of the registered model](gate-passed.json) |
| Failure test | [Local test](local-gate-failure.txt), [cloud run with corrupted labels](https://github.com/Anushkach/pipeline-incident-triage-gcp/actions/runs/52933397672) and [its scores](gate-rejected.json) |
| Registry, versions, approval | [Registry list](registry.txt): version 1 approved, version 2 waiting. [Deployment of unapproved version 2 refused](unapproved-version-refused.txt) |
| Separate deployment workflow | [Deployment run](https://github.com/Anushkach/pipeline-incident-triage-gcp/actions/runs/52939817977), approved by a person in GitHub: [review](approval-1-review.png), [approved](approval-2-approved.png) |
| Authenticated inference and verification | [Live endpoint check](live-endpoint-check.txt): correct version, 5 of 5 known incidents, HTTP 401 without credentials |
| Rollback | [Procedure](../../README.md#rollback) and the restore tests in [`test_release.py`](../../tests/test_release.py) |
| Gemini integration and output validation | [Permission incident](triage/1-permission.txt), [schema incident](triage/2-schema.txt), [malformed reply](triage/fault-invalid-reply.txt) |
| PII protection | [Permission incident](triage/1-permission.txt), [redaction unavailable, so Gemini is not called](triage/fault-redaction-down.txt) |
| Output safety and guardrails | [Unsafe reply blocked](triage/fault-unsafe-reply.txt), [prompt injection blocked](triage/4-prompt-injection.txt) |
| Dependency failures | [Gemini timeout](triage/fault-gemini-timeout.txt), [Gemini model missing](triage/fault-gemini-missing.txt), [ML endpoint down](triage/fault-endpoint-down.txt) |
| Automated tests | [79 tests](tests.txt), also run by [CI](https://github.com/Anushkach/pipeline-incident-triage-gcp/actions/workflows/ci.yml) |

Known weak result: [a vague message](triage/3-unclear.txt) was routed automatically with a score of 0.54. See [Limits](../../README.md#limits).

The first two training runs (numbers 1 and 2) failed before any step ran, because Vertex AI did not yet have access to the image. That was fixed in Terraform.
