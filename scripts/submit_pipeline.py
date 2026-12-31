"""Start the training pipeline on Vertex AI and wait for the result."""
import argparse
import json
import os
from pathlib import Path
import time

from incident_triage.gcp import Vertex

DONE = {"PIPELINE_STATE_SUCCEEDED", "PIPELINE_STATE_FAILED", "PIPELINE_STATE_CANCELLED"}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--spec", type=Path, default=Path("build/pipeline.json"))
    parser.add_argument("--release", required=True)
    parser.add_argument("--label-noise", default="0")
    parser.add_argument("--expect", choices=("registered", "rejected"), default="registered")
    args = parser.parse_args()
    env = os.environ
    vertex = Vertex(env["GCP_PROJECT"], env["GCP_REGION"])
    job = vertex.post(f"{vertex.parent}/pipelineJobs", {
        "displayName": f"incident-classifier-{args.release}",
        "pipelineSpec": json.loads(args.spec.read_text(encoding="utf-8")),
        "serviceAccount": env["PIPELINE_SA"],
        "labels": {"app": "pipeline-incident-triage", "release": args.release.lower()},
        "runtimeConfig": {
            "gcsOutputDirectory": f"gs://{env['PIPELINE_BUCKET']}/pipeline-runs",
            "parameterValues": {
                "project": env["GCP_PROJECT"], "region": env["GCP_REGION"],
                "release": args.release, "fault_injection_label_noise": args.label_noise,
            },
        },
    })
    print(f"Started {job['name']}", flush=True)
    seen, deadline = {}, time.monotonic() + 2700
    while job["state"] not in DONE:
        if time.monotonic() > deadline:
            raise SystemExit("The pipeline is still running after 45 minutes.")
        time.sleep(15)
        job = vertex.get(job["name"])
        for task in job.get("jobDetail", {}).get("taskDetails", []):
            if seen.get(task["taskId"]) != task["state"]:
                seen[task["taskId"]] = task["state"]
                print(f"  {task['taskName']:<32} {task['state']}", flush=True)
    states = {t["taskName"]: t["state"] for t in job.get("jobDetail", {}).get("taskDetails", [])}
    print(f"Pipeline state: {job['state']}")
    if "error" in job:
        print(f"Pipeline message: {job['error'].get('message')}")
    registered = states.get("register-candidate") == "SUCCEEDED"
    rejected = states.get("reject-candidate") == "FAILED" and not registered
    print("Outcome: " + ("candidate registered, pending approval" if registered
                         else "candidate rejected by the gate, nothing registered" if rejected
                         else "the pipeline did not reach the gate"))
    raise SystemExit(0 if (registered if args.expect == "registered" else rejected) else 1)


if __name__ == "__main__":
    main()
