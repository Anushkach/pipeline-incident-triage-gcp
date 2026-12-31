"""Train the incident classifier: TF-IDF features with logistic regression."""
import argparse
import json
from pathlib import Path
import random

import joblib
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline, make_union

from incident_triage.ml.dataset import LABELS, load, split
from incident_triage.ml.features import normalise


def build_model():
    """Chosen by grouped cross-validation on training templates only."""
    features = make_union(
        TfidfVectorizer(preprocessor=normalise, ngram_range=(1, 2), sublinear_tf=True),
        TfidfVectorizer(preprocessor=normalise, analyzer="char_wb", ngram_range=(3, 5), sublinear_tf=True),
    )
    return make_pipeline(features, LogisticRegression(C=10, max_iter=2000, class_weight="balanced"))


def corrupt(labels, fraction, seed=5804):
    """Fault injection for the gate test: replace a share of the labels with wrong ones."""
    rng = random.Random(seed)
    return [rng.choice([x for x in LABELS if x != y]) if rng.random() < fraction else y for y in labels]


def train(rows, model_dir, release, label_noise=0.0):
    rows, _ = split(rows)
    labels = corrupt([r["label"] for r in rows], label_noise)
    model = build_model().fit([r["text"] for r in rows], labels)
    model_dir = Path(model_dir)
    model_dir.mkdir(parents=True, exist_ok=True)
    joblib.dump(model, model_dir / "model.joblib")
    metadata = {"release": release, "train_rows": len(rows), "injected_label_noise": label_noise}
    (model_dir / "metadata.json").write_text(json.dumps(metadata), encoding="utf-8")
    return model


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", required=True)
    parser.add_argument("--model-dir", required=True)
    parser.add_argument("--release", required=True)
    parser.add_argument("--label-noise", type=float, default=0.0)
    args = parser.parse_args()
    train(load(args.data), args.model_dir, args.release, args.label_noise)
    print(f"Trained release {args.release} (injected label noise: {args.label_noise})")


if __name__ == "__main__":
    main()
