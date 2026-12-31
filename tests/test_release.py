"""Data checks, release gate, registration, approval and deployment."""
import json

from fastapi.testclient import TestClient
import pytest

import deploy_model
import registry
from incident_triage.gcp import ApiError
from incident_triage.ml import gate
from incident_triage.ml.dataset import LABELS, load, split, validate
from incident_triage.ml.evaluate import evaluate
from incident_triage.ml.register import GateFailed, register
from incident_triage.ml.serve import create_app
from incident_triage.ml.train import train

GOOD = {"macro_f1": 0.9, "access_permission_recall": 0.9, "worst_class_recall": 0.8, "test_rows": 120}


@pytest.fixture(scope="module")
def rows():
    return load("data/incidents.csv")


@pytest.fixture(scope="module")
def good_model(rows, tmp_path_factory):
    folder = tmp_path_factory.mktemp("model")
    return train(rows, folder, "test-release"), folder


def test_data_is_valid_and_templates_do_not_leak(rows):
    assert validate(rows) == []
    training, test = split(rows)
    assert not {r["template_id"] for r in training} & {r["template_id"] for r in test}


def test_data_validation_rejects_personal_data(rows):
    bad = [*rows, {"template_id": "data_quality-01", "text": "ask a.b@example.com", "label": "data_quality"}]
    assert "training text contains personal data" in validate(bad)


def test_good_model_passes_and_corrupted_model_fails(rows, good_model, tmp_path):
    criteria = gate.load_criteria()
    assert gate.check(evaluate(good_model[0], rows), criteria)["passed"]
    assert not gate.check(evaluate(train(rows, tmp_path, "bad", 0.7), rows), criteria)["passed"]


@pytest.mark.parametrize("metric", GOOD)
@pytest.mark.parametrize("value", [None, 0, float("nan"), "0.99"])
def test_any_bad_or_missing_metric_fails_the_gate(metric, value):
    assert not gate.check({**GOOD, metric: value}, gate.load_criteria())["passed"]


def test_empty_criteria_fail_the_gate():
    assert not gate.check(GOOD, {})["passed"]


class FakeVertex:
    parent, base = "p", "https://example.invalid"

    def __init__(self, model=None, endpoint=None):
        self.model, self.endpoint, self.calls = model, endpoint, []

    def get(self, name):
        if "/models/" in name:
            if self.model is None:
                raise ApiError(404, "not found")
            return self.model
        return self.endpoint

    def post(self, path, body, timeout=0):
        self.calls.append((path.rsplit(":", 1)[1], body))
        return {"deployedModel": {"id": "new"}, "modelVersionId": "1"}

    def patch(self, name, body, mask):
        self.calls.append(("patch", body))

    def wait(self, operation):
        return operation


def test_register_refuses_a_failed_model_without_calling_the_registry():
    vertex = FakeVertex()
    with pytest.raises(GateFailed):
        register(vertex, {**GOOD, "macro_f1": 0.1}, gate.load_criteria(), "gs://x", "image", "r1")
    assert vertex.calls == []


def test_register_creates_then_adds_versions():
    first, later = FakeVertex(), FakeVertex(model={})
    for vertex in (first, later):
        register(vertex, GOOD, gate.load_criteria(), "gs://x", "image", "r1")
    assert first.calls[0][1]["modelId"] == "incident-classifier"
    assert later.calls[0][1]["parentModel"] == "p/models/incident-classifier"
    assert first.calls[0][1]["model"]["versionAliases"] == ["candidate"]


def test_approval_needs_a_passed_gate_and_exact_confirmation():
    for labels, answer in (({}, "approve 2"), ({"gate": "passed"}, "yes")):
        vertex = FakeVertex(model={"labels": labels})
        with pytest.raises(SystemExit):
            registry.approve(vertex, 2, "me", "ok", confirm=lambda _: answer)
        assert vertex.calls == []


def approved(version):
    return {"versionAliases": [f"approved-v{version}"], "labels": {"gate": "passed"}}


LIVE_V1 = {"trafficSplit": {"old": 100}, "deployedModels": [{"id": "old", "modelVersionId": "1"}]}


@pytest.mark.parametrize("model", [
    {"versionAliases": ["candidate"], "labels": {"gate": "passed"}},
    {"versionAliases": ["approved-v1"], "labels": {"gate": "passed"}},
    {"versionAliases": ["approved-v2"], "labels": {}},
])
def test_unapproved_version_is_never_deployed(model):
    vertex = FakeVertex(model=model, endpoint=LIVE_V1)
    with pytest.raises(deploy_model.NotApproved):
        deploy_model.deploy(vertex, "1", 2)
    assert vertex.calls == []


def test_old_version_is_removed_only_after_the_new_one_is_verified():
    vertex = FakeVertex(model=approved(2), endpoint=LIVE_V1)

    def check(v, endpoint, version):
        assert [name for name, _ in v.calls] == ["deployModel"]
        return []

    deploy_model.deploy(vertex, "1", 2, check=check, sleep=lambda _: None)
    assert vertex.calls[-1] == ("undeployModel", {"deployedModelId": "old"})


def test_failed_verification_restores_the_old_version():
    vertex = FakeVertex(model=approved(2), endpoint=LIVE_V1)
    with pytest.raises(SystemExit):
        deploy_model.deploy(vertex, "1", 2, sleep=lambda _: None,
                            check=lambda v, e, version: ["bad"] if str(version) == "2" else [])
    assert vertex.calls[1:] == [("patch", {"trafficSplit": {"old": 100}}),
                                ("undeployModel", {"deployedModelId": "new"})]


def test_verify_detects_wrong_version_and_open_endpoint():
    golden = json.loads(deploy_model.GOLDEN.read_text())
    vertex = FakeVertex()
    vertex.post = lambda *a, **k: {"modelVersionId": "1", "predictions": [
        {"category": g["category"], "team": deploy_model.TEAMS[g["category"]]} for g in golden]}
    assert deploy_model.verify(vertex, "e", 1, anonymous=lambda *_: 401) == []
    assert len(deploy_model.verify(vertex, "e", 2, anonymous=lambda *_: 200)) == 2


def test_server_answers_known_incidents_and_rejects_bad_requests(good_model):
    client = TestClient(create_app(good_model[1]))
    golden = json.loads(deploy_model.GOLDEN.read_text())
    reply = client.post("/predict", json={"instances": [{"text": g["text"]} for g in golden]}).json()
    assert [p["category"] for p in reply["predictions"]] == [g["category"] for g in golden]
    assert set(p["category"] for p in reply["predictions"]) == set(LABELS)
    assert client.get("/health").status_code == 200
    for bad in ({}, {"instances": []}, {"instances": [{"text": ""}]}, {"instances": [{"text": "  "}]}):
        assert client.post("/predict", json=bad).status_code in (400, 422)
