"""Register a passing model as a new version in Vertex AI Model Registry."""
import argparse
import json
from pathlib import Path

from incident_triage.gcp import ApiError, Vertex
from incident_triage.ml import gate

MODEL_ID = "incident-classifier"


class GateFailed(RuntimeError):
    pass


def register(vertex, metrics, criteria, artifact_uri, image, release):
    """Check the gate again here, so this step cannot be used to bypass it."""
    decision = gate.check(metrics, criteria)
    if not decision["passed"]:
        raise GateFailed("Registration refused.\n" + gate.describe(decision))
    shown = ("macro_f1", "access_permission_recall", "worst_class_recall")
    model = {
        "displayName": MODEL_ID,
        "description": "Routes data pipeline incidents to a support team.",
        "versionAliases": ["candidate"],
        "versionDescription": "PENDING APPROVAL. " + ", ".join(f"{k}={metrics[k]}" for k in shown),
        "labels": {"gate": "passed", "release": release.lower()[:63]},
        "artifactUri": artifact_uri,
        "containerSpec": {
            "imageUri": image,
            "command": ["python", "-m", "incident_triage.ml.serve"],
            "ports": [{"containerPort": 8080}],
            "predictRoute": "/predict",
            "healthRoute": "/health",
        },
    }
    name = f"{vertex.parent}/models/{MODEL_ID}"
    body = {"model": model}
    try:
        vertex.get(name)
        body["parentModel"] = name
    except ApiError as error:
        if error.status != 404:
            raise
        body["modelId"] = MODEL_ID
    result = vertex.wait(vertex.post(f"{vertex.parent}/models:upload", body))
    return result["modelVersionId"]


def main():
    parser = argparse.ArgumentParser()
    for name in ("project", "region", "artifact-uri", "image", "release"):
        parser.add_argument(f"--{name}", required=True)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    metrics = json.loads(args.report.read_text(encoding="utf-8"))["metrics"]
    version = register(Vertex(args.project, args.region), metrics, gate.load_criteria(),
                       args.artifact_uri, args.image, args.release)
    print(f"Registered {MODEL_ID} version {version} with alias 'candidate'. It still needs human approval.")


if __name__ == "__main__":
    main()
