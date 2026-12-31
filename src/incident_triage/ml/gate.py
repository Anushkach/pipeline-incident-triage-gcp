"""The release gate. The cloud pipeline, the registration step and the local test all use this code."""
import json
import os
from pathlib import Path

CRITERIA_PATH = Path(os.getenv("RELEASE_CRITERIA", "config/release_criteria.json"))


def load_criteria(path=None):
    return json.loads(Path(path or CRITERIA_PATH).read_text(encoding="utf-8"))


def check(metrics, criteria):
    """A missing or non-numeric metric fails the gate."""
    checks = []
    for name, rule in criteria.items():
        value = metrics.get(name)
        passed = isinstance(value, (int, float)) and value >= rule["minimum"]
        checks.append({"metric": name, "value": value, "minimum": rule["minimum"], "passed": passed})
    return {"passed": bool(checks) and all(c["passed"] for c in checks), "checks": checks}


def describe(decision):
    lines = [
        f"  {'PASS' if c['passed'] else 'FAIL'}  {c['metric']:<26} {c['value']!s:<8} (minimum {c['minimum']})"
        for c in decision["checks"]
    ]
    return "\n".join(lines + [f"GATE: {'PASSED' if decision['passed'] else 'FAILED'}"])
