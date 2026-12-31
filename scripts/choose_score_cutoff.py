"""Choose the lowest score at which predictions may be routed without a person.

Rule, fixed before looking at the numbers: the lowest cut-off where at least 98% of
automatically routed incidents are correct. Uses grouped cross-validation on training
templates only, so neither the test set nor the demo incidents influence it.
"""
import numpy as np
from sklearn.model_selection import GroupKFold, cross_val_predict

from incident_triage.ml.dataset import load, split
from incident_triage.ml.train import build_model

TARGET = 0.98


def main():
    rows, _ = split(load("data/incidents.csv"))
    truth = np.array([r["label"] for r in rows])
    scores = cross_val_predict(build_model(), [r["text"] for r in rows], truth, method="predict_proba",
                               groups=[r["template_id"] for r in rows], cv=GroupKFold(7), n_jobs=7)
    best, right = scores.max(axis=1), np.unique(truth)[scores.argmax(axis=1)] == truth
    chosen = None
    print("cut-off  routed automatically  correct when routed")
    for cutoff in np.arange(0.40, 0.96, 0.05):
        routed = best >= cutoff
        accuracy = right[routed].mean()
        if chosen is None and accuracy >= TARGET:
            chosen = cutoff
        print(f"{cutoff:.2f}     {routed.mean():6.1%}                {accuracy:.1%}{'  <- chosen' if chosen == cutoff else ''}")


if __name__ == "__main__":
    main()
