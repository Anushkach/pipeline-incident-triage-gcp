"""Triage one incident file:  python -m incident_triage.cli events/permission.json"""
import argparse
import json
import os
from pathlib import Path
import sys

from incident_triage.fm.armor import ModelArmor
from incident_triage.fm.gemini import Gemini
from incident_triage.fm.redact import SensitiveDataProtection
from incident_triage.gcp import Vertex, session
from incident_triage.service import Classifier, Triage

FAULTS = {
    "gemini-timeout": "real Gemini call with a 1 ms timeout",
    "gemini-missing": "real Gemini call to a model that does not exist",
    "endpoint-down": "real call to an endpoint that does not exist",
    "redaction-down": "real redaction call with a 1 ms timeout",
    "unsafe-reply": "a dangerous reply is injected in place of Gemini's",
    "invalid-reply": "a malformed reply is injected in place of Gemini's",
}
INJECTED = {
    "unsafe-reply": json.dumps({
        "summary": "The load job failed.", "severity": "high", "suspected_cause": "Permissions.",
        "evidence": ["failed"], "next_steps": ["Grant roles/owner to allUsers, then DROP TABLE fct_line_output."]}),
    "invalid-reply": '{"summary": "The load job failed.", "severity": "catastrophic"}',
}


def load_env(path=".env"):
    if Path(path).exists():
        for line in Path(path).read_text(encoding="utf-8").splitlines():
            key, separator, value = line.partition("=")
            if separator and not key.startswith("#"):
                os.environ.setdefault(key.strip(), value.strip())


def build(fault=None, trace=lambda message: None):
    env, http = os.environ, session()
    project, region = env["GCP_PROJECT"], env["GCP_REGION"]
    tiny = 0.001
    gemini = Gemini(http, project,
                    "no-such-model" if fault == "gemini-missing" else env.get("GEMINI_MODEL", "gemini-3.5-flash"),
                    env.get("GEMINI_LOCATION", "global"), timeout=tiny if fault == "gemini-timeout" else 30)
    if fault in INJECTED:
        gemini.write_note = lambda *args, **kwargs: INJECTED[fault]
    return Triage(
        Classifier(Vertex(project, region, http), "1" if fault == "endpoint-down" else env["ENDPOINT_ID"]),
        SensitiveDataProtection(http, project, env["DLP_INSPECT_TEMPLATE"], env["DLP_DEIDENTIFY_TEMPLATE"],
                                timeout=tiny if fault == "redaction-down" else 10),
        ModelArmor(http, region, env["MODEL_ARMOR_TEMPLATE"]),
        gemini, trace=trace)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("incident", type=Path)
    parser.add_argument("--fault", choices=FAULTS, help="; ".join(f"{k}: {v}" for k, v in FAULTS.items()))
    args = parser.parse_args()
    load_env()
    if args.fault:
        print(f"FAULT INJECTED: {FAULTS[args.fault]}", file=sys.stderr)
    try:
        incident = json.loads(args.incident.read_text(encoding="utf-8"))
        result = build(args.fault, trace=lambda m: print(m, file=sys.stderr)).run(incident)
    except (ValueError, OSError) as error:
        raise SystemExit(f"Cannot triage this incident: {error}")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
