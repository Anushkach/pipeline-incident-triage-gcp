"""Fail the pipeline run visibly when the gate rejects a model."""
import json
from pathlib import Path
import sys

from incident_triage.ml import gate


def main():
    decision = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))["gate"]
    raise SystemExit("Model rejected and not registered.\n" + gate.describe(decision))


if __name__ == "__main__":
    main()
