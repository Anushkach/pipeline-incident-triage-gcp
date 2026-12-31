# Demo script (target 4 min 30 s, limit 5 min)

Before recording: `source .venv/bin/activate; export PYTHONPATH=src`. Enlarge the terminal font. Open browser tabs for the repo, both training runs, Model Registry and the deployment run. Close tabs that show other projects or your email address.

| Time | Show | Say |
|---|---|---|
| 0:00 | README diagram | "When a data pipeline fails, this sends the incident to the right team and writes a safe handover note. A custom model does the routing and Gemini writes the note." |
| 0:30 | The passing pipeline run, then the rejected run | "Each training run is scored on wording it has never seen. This model passed and was registered. This one was trained on corrupted labels, so the gate rejected it and nothing was registered." |
| 1:10 | `python scripts/registry.py list` and the deployment run | "I approved this version. A separate GitHub workflow checks that approval, deploys it without a stored key, and verifies the live endpoint." |
| 1:45 | `python scripts/deploy_model.py --version N` with the live version | "The live endpoint reports the approved version, routes five known incidents correctly, and refuses a request without credentials." |
| 2:20 | `cat events/permission.json`, then `python -m incident_triage.cli events/permission.json` | "This alert contains invented personal details. They are removed before Gemini sees the text. The model routes it to platform security, and Gemini's note is checked before anyone sees it." |
| 3:10 | `python -m incident_triage.cli events/prompt_injection.json` | "This log tries to give the AI new instructions. Model Armor blocks it, so Gemini is never called." |
| 3:35 | `python -m incident_triage.cli events/permission.json --fault gemini-timeout` | "Here Gemini times out. After three attempts the engineer gets a fixed safe note, still routed to the right team and marked for review." |
| 4:05 | `python -m incident_triage.cli events/permission.json --fault unsafe-reply` | "Here I inject a dangerous reply. Our own checks block it." |
| 4:25 | README, Rollback section | "To roll back, I run the same deployment workflow with an older approved version, and the same checks confirm it." |
