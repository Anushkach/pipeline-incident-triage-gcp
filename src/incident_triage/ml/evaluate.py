"""Score a trained model on held-out templates and apply the release gate."""
import argparse
import json
from pathlib import Path

import joblib
from sklearn.metrics import classification_report, confusion_matrix

from incident_triage.ml import gate
from incident_triage.ml.dataset import LABELS, load, split


def evaluate(model, rows):
    _, test = split(rows)
    truth = [r["label"] for r in test]
    predicted = model.predict([r["text"] for r in test])
    report = classification_report(truth, predicted, labels=LABELS, output_dict=True, zero_division=0)
    recalls = {label: round(report[label]["recall"], 4) for label in LABELS}
    return {
        "macro_f1": round(report["macro avg"]["f1-score"], 4),
        "access_permission_recall": recalls["access_permission"],
        "worst_class_recall": min(recalls.values()),
        "test_rows": len(test),
        "test_templates": len({r["template_id"] for r in test}),
        "recall_by_class": recalls,
        "confusion_matrix": {"labels": LABELS, "rows": confusion_matrix(truth, predicted, labels=LABELS).tolist()},
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", required=True)
    parser.add_argument("--model-dir", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--decision", type=Path, required=True)
    args = parser.parse_args()
    metrics = evaluate(joblib.load(args.model_dir / "model.joblib"), load(args.data))
    decision = gate.check(metrics, gate.load_criteria())
    for path in (args.report, args.decision):
        path.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps({"metrics": metrics, "gate": decision}, indent=2), encoding="utf-8")
    args.decision.write_text("pass" if decision["passed"] else "fail", encoding="utf-8")
    print(json.dumps(metrics, indent=2))
    print(gate.describe(decision))


if __name__ == "__main__":
    main()
