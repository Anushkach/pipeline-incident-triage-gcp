"""Load, validate and split the incident data."""
import argparse
import csv
from collections import Counter
from pathlib import Path
import shutil

from incident_triage.fm.redact import find_pii

LABELS = ("access_permission", "data_quality", "resource_limit", "schema_change", "upstream_delay")
TEAMS = {
    "access_permission": "platform-security",
    "data_quality": "data-governance",
    "resource_limit": "cloud-platform",
    "schema_change": "data-engineering",
    "upstream_delay": "source-systems",
}
HOLDOUT = {3, 6, 9}


def load(path):
    with open(path, newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def is_test(row):
    """Hold out whole templates (6 of the 20 originals per class) so test wording is never seen in training."""
    if row["template_id"].startswith("extra-"):
        return False
    return int(row["template_id"].rsplit("-", 1)[1]) % 10 in HOLDOUT


def split(rows):
    return [r for r in rows if not is_test(r)], [r for r in rows if is_test(r)]


def validate(rows):
    problems = []
    counts = Counter(row.get("label") for row in rows)
    if set(counts) != set(LABELS):
        problems.append(f"labels must be exactly {LABELS}, found {sorted(map(str, counts))}")
    elif max(counts.values()) > 3 * min(counts.values()):
        problems.append(f"classes are too imbalanced: {dict(counts)}")
    if any(not (row.get("text") or "").strip() for row in rows):
        problems.append("some rows have no text")
    if any(find_pii(row.get("text") or "") for row in rows):
        problems.append("training text contains personal data")
    train, test = split(rows)
    if {r["text"] for r in train} & {r["text"] for r in test}:
        problems.append("the same text is in train and test")
    return problems


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", default="data/incidents.csv")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    rows = load(args.source)
    problems = validate(rows)
    if problems:
        raise SystemExit("Data validation failed: " + "; ".join(problems))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(args.source, args.output)
    print(f"Data validation passed: {len(rows)} rows")


if __name__ == "__main__":
    main()
