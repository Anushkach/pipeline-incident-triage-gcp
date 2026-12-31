"""Review and approve model versions.

  python scripts/registry.py list
  python scripts/registry.py approve 2 --by GITHUB_USER --reason "Metrics reviewed"
"""
import argparse
from datetime import datetime, timezone
import os

from incident_triage.cli import load_env
from incident_triage.gcp import ApiError, Vertex
from incident_triage.ml.register import MODEL_ID


def approval_alias(version):
    return f"approved-v{version}"


def approve(vertex, version, by, reason, confirm=input):
    name = f"{vertex.parent}/models/{MODEL_ID}@{version}"
    model = vertex.get(name)
    if model.get("labels", {}).get("gate") != "passed":
        raise SystemExit(f"Version {version} has no passed gate. It cannot be approved.")
    print(f"Version {version}: {model.get('versionDescription')}")
    if confirm(f"Type 'approve {version}' to approve this version for production: ") != f"approve {version}":
        raise SystemExit("Not approved.")
    metrics = model.get("versionDescription", "").replace("PENDING APPROVAL. ", "")
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    vertex.patch(name, {"versionDescription": f"APPROVED by {by} at {stamp}: {reason}. {metrics}"}, "versionDescription")
    vertex.post(f"{name}:mergeVersionAliases", {"versionAliases": [approval_alias(version)]})
    print(f"Approved. Version {version} now has the alias {approval_alias(version)}.")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list")
    command = commands.add_parser("approve")
    command.add_argument("version", type=int)
    command.add_argument("--by", required=True, help="GitHub user name of the approver")
    command.add_argument("--reason", required=True)
    args = parser.parse_args()
    load_env()
    vertex = Vertex(os.environ["GCP_PROJECT"], os.environ["GCP_REGION"])
    if args.command == "approve":
        return approve(vertex, args.version, args.by, args.reason)
    try:
        models = vertex.get(f"{vertex.parent}/models/{MODEL_ID}:listVersions").get("models", [])
    except ApiError as error:
        if error.status != 404:
            raise
        return print("No model has been registered yet.")
    for model in models:
        print(f"v{model['versionId']}  release={model.get('labels', {}).get('release')}  "
              f"aliases={','.join(model.get('versionAliases', []))}\n    {model.get('versionDescription')}")


if __name__ == "__main__":
    main()
