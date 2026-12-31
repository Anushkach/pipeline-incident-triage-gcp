"""Deploy one approved model version, verify it, and restore the old version if verification fails.

A rollback is the same command with an older approved version number.
"""
import argparse
import json
import os
from pathlib import Path
import time

import requests

from incident_triage.cli import load_env
from incident_triage.gcp import Vertex
from incident_triage.ml.dataset import TEAMS
from incident_triage.ml.register import MODEL_ID

GOLDEN = Path("events/golden.json")


class NotApproved(SystemExit):
    pass


def approved_model(vertex, version):
    model = vertex.get(f"{vertex.parent}/models/{MODEL_ID}@{version}")
    if f"approved-v{version}" not in model.get("versionAliases", []) or model["labels"].get("gate") != "passed":
        raise NotApproved(f"REFUSED: version {version} is not approved. Nothing was deployed.")
    return model


def anonymous_status(vertex, endpoint):
    """Call the endpoint with no credentials."""
    return requests.post(f"{vertex.base}/{endpoint}:predict", json={"instances": [{"text": "test"}]},
                         timeout=20).status_code


def verify(vertex, endpoint, version, anonymous=anonymous_status):
    """Return a list of problems. An empty list means the right version is serving correctly."""
    golden = json.loads(GOLDEN.read_text(encoding="utf-8"))
    reply = vertex.post(f"{endpoint}:predict", {"instances": [{"text": g["text"]} for g in golden]})
    problems = []
    if str(reply.get("modelVersionId")) != str(version):
        problems.append(f"endpoint answered with version {reply.get('modelVersionId')}, expected {version}")
    predictions = reply.get("predictions", [])
    if len(predictions) != len(golden) or any(p.get("team") != TEAMS.get(p.get("category")) for p in predictions):
        problems.append("the response format is wrong")
    correct = sum(p.get("category") == g["category"] for p, g in zip(predictions, golden))
    if correct < len(golden):
        problems.append(f"only {correct} of {len(golden)} known incidents were routed correctly")
    status = anonymous(vertex, endpoint)
    if status not in (401, 403):
        problems.append(f"a request without credentials returned HTTP {status}")
    print(f"  serving version={reply.get('modelVersionId')}, known incidents correct={correct}/{len(golden)}, "
          f"request without credentials=HTTP {status}")
    return problems


def verify_with_retry(vertex, endpoint, version, check, attempts=6, sleep=time.sleep):
    problems = ["not checked"]
    for attempt in range(attempts):
        if attempt:
            sleep(10)
        try:
            problems = check(vertex, endpoint, version)
        except Exception as error:
            problems = [f"{type(error).__name__}: {error}"]
        if not problems:
            break
    return problems


def set_traffic(vertex, endpoint, deployed_id):
    vertex.patch(endpoint, {"trafficSplit": {deployed_id: 100}}, "trafficSplit")


def deploy(vertex, endpoint_id, version, machine="n1-standard-2", check=verify, sleep=time.sleep):
    model = approved_model(vertex, version)
    print(f"Approval found: {model.get('versionDescription')}")
    endpoint = f"{vertex.parent}/endpoints/{endpoint_id}"
    before = vertex.get(endpoint)
    split = before.get("trafficSplit", {})
    previous = next((i for i, share in split.items() if share == 100), None)
    current = {d["id"]: str(d.get("modelVersionId")) for d in before.get("deployedModels", [])}
    if previous and current.get(previous) == str(version):
        print(f"Version {version} already has all the traffic. Verifying it.")
        problems = verify_with_retry(vertex, endpoint, version, check, sleep=sleep)
        if problems:
            raise SystemExit("VERIFICATION FAILED: " + "; ".join(problems))
        return print(f"VERIFIED: version {version} is serving.")

    print(f"Deploying version {version}. Version {current.get(previous, 'none')} stays loaded until the check passes.",
          flush=True)
    operation = vertex.post(f"{endpoint}:deployModel", {
        "deployedModel": {
            "model": f"{vertex.parent}/models/{MODEL_ID}@{version}",
            "displayName": f"{MODEL_ID}-v{version}",
            "dedicatedResources": {"machineSpec": {"machineType": machine}, "minReplicaCount": 1, "maxReplicaCount": 1},
        },
        "trafficSplit": {"0": 100, **{i: 0 for i in current}},
    })
    new = vertex.wait(operation)["deployedModel"]["id"]
    problems = verify_with_retry(vertex, endpoint, version, check, sleep=sleep)
    if problems:
        print("VERIFICATION FAILED: " + "; ".join(problems))
        if previous:
            set_traffic(vertex, endpoint, previous)
            left = verify_with_retry(vertex, endpoint, current[previous], check, sleep=sleep)
            print(f"Traffic returned to version {current[previous]}: {'verified' if not left else '; '.join(left)}")
            vertex.wait(vertex.post(f"{endpoint}:undeployModel", {"deployedModelId": new}))
        raise SystemExit(1)
    for old in current:
        vertex.wait(vertex.post(f"{endpoint}:undeployModel", {"deployedModelId": old}))
    print(f"VERIFIED: version {version} is serving all traffic.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", type=int, required=True)
    args = parser.parse_args()
    load_env()
    deploy(Vertex(os.environ["GCP_PROJECT"], os.environ["GCP_REGION"]), os.environ["ENDPOINT_ID"], args.version)


if __name__ == "__main__":
    main()
