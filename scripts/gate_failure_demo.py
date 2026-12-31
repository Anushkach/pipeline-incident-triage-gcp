"""Local test: show that a bad model is rejected and that the registry is never called."""
from pathlib import Path
import tempfile

from incident_triage.ml import gate
from incident_triage.ml.dataset import load
from incident_triage.ml.evaluate import evaluate
from incident_triage.ml.register import GateFailed, register
from incident_triage.ml.train import train


class RecordingRegistry:
    parent, calls = "projects/local/locations/local", []

    def __getattr__(self, name):
        return lambda *args, **kwargs: self.calls.append(name)


def main():
    rows, registry = load("data/incidents.csv"), RecordingRegistry()
    with tempfile.TemporaryDirectory() as folder:
        print("Training on data with 70% wrong labels, as if an upstream labelling job had broken.\n")
        model = train(rows, Path(folder), "bad-release", label_noise=0.7)
    metrics = evaluate(model, rows)
    print(gate.describe(gate.check(metrics, gate.load_criteria())))
    try:
        register(registry, metrics, gate.load_criteria(), "gs://none", "none", "bad-release")
    except GateFailed:
        print(f"\nRegistration refused. Calls made to Model Registry: {len(registry.calls)}")
        raise SystemExit(0 if not registry.calls else 1)
    raise SystemExit("ERROR: a bad model was registered")


if __name__ == "__main__":
    main()
