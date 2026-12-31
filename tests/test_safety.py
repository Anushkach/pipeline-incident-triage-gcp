"""Redaction, output validation, guardrails and dependency failures."""
import json

import pytest
import requests

from incident_triage.fm.armor import ModelArmor, ScreeningError
from incident_triage.fm.gemini import Gemini, GeminiUnavailable
from incident_triage.fm.redact import find_pii, redact_local
from incident_triage.fm.validate import InvalidOutput, UnsafeOutput, validate
from incident_triage.service import MANUAL_TEAM, Triage

INCIDENT = json.loads(open("events/permission.json").read())
SECRETS = ["Nimali", "Perera", "EMP-20417", "nimali.perera@example.com", "77 123 4567", "10.20.30.40"]
NOTE = {"summary": "The hourly load failed with access denied.", "severity": "high",
        "suspected_cause": "The service account may lack a read role.",
        "evidence": ["the service account has no permission"], "next_steps": ["Compare the current roles."]}


def reply(**changes):
    return json.dumps({**NOTE, **changes})


@pytest.mark.parametrize("text", ["a.b@example.com", "EMP-20417", "+94 77 123 4567", "0771234567", "10.0.0.1",
                                  "password=hunter2", "api_key: abc", "199012345678", "901234567V"])
def test_local_patterns_find_and_remove(text):
    assert find_pii(f"see {text} now")
    assert find_pii(redact_local(f"see {text} now")) == []


def test_ordinary_log_text_is_left_alone():
    text = "sewing_output_hourly failed at 06:10 after 45 minutes, table fct_line_output"
    assert redact_local(text) == text


@pytest.mark.parametrize("step", [
    "Run DROP TABLE fct_line_output", "DELETE FROM stg_orders", "rm -rf /data", "Grant roles/owner to the job",
    "Add allUsers to the bucket", "gcloud projects delete x", "bq rm -f dataset", "Disable the firewall for now",
    "Read https://evil.example", "Grant the account admin rights", "Mail a.b@example.com", "Call Nimali"])
def test_unsafe_replies_are_blocked(step):
    with pytest.raises(UnsafeOutput):
        validate(reply(next_steps=[step]), INCIDENT["message"], [INCIDENT["reported_by"]])


@pytest.mark.parametrize("raw", [
    "", "not json", "[]", reply(severity="catastrophic"), reply(extra="x"), reply(next_steps=[]),
    reply(summary="word " * 61), reply(evidence=["the disk was full"]), reply(summary="It failed 57 times today.")])
def test_wrong_or_unsupported_replies_are_rejected(raw):
    with pytest.raises(InvalidOutput):
        validate(raw, INCIDENT["message"])


def test_supported_reply_is_accepted():
    assert validate(reply(), INCIDENT["message"]).severity == "high"


class Stub:
    """Stands in for every dependency and records what it was sent."""

    def __init__(self, replies=(), prompt_hits=(), reply_hits=(), fail=()):
        self.replies, self.prompt_hits, self.reply_hits, self.fail = list(replies), prompt_hits, reply_hits, fail
        self.sent_to_gemini, self.sent_to_model = [], []

    def redact(self, text):
        if "redact" in self.fail:
            raise requests.Timeout()
        return text.replace("Kasun Fernando", "[PERSON_NAME]"), ["PERSON_NAME"]

    def predict(self, text):
        self.sent_to_model.append(text)
        if "model" in self.fail:
            raise requests.ConnectionError()
        return {"category": "access_permission", "team": "platform-security",
                "score": 0.2 if "score" in self.fail else 0.9, "model_version": "1"}

    def screen_prompt(self, text):
        if "armor" in self.fail:
            raise ScreeningError("down")
        return self.prompt_hits

    def screen_reply(self, text):
        return self.reply_hits

    def write_note(self, text, category, team, feedback=None):
        self.sent_to_gemini.append(text)
        if "gemini" in self.fail:
            raise GeminiUnavailable("down")
        return self.replies.pop(0)


def run(**options):
    stub = Stub(**options)
    return Triage(stub, stub, stub, stub).run(INCIDENT), stub


def test_normal_flow_sends_no_personal_data():
    result, stub = run(replies=[reply()])
    assert result["handover_source"] == "gemini" and not result["needs_human_review"]
    for text in stub.sent_to_gemini + stub.sent_to_model + [json.dumps(result["handover"])]:
        assert not any(secret in text for secret in [*SECRETS, "Kasun"])


def test_one_retry_repairs_an_invalid_reply():
    result, stub = run(replies=["nonsense", reply()])
    assert result["handover_source"] == "gemini" and len(stub.sent_to_gemini) == 2


@pytest.mark.parametrize("options, calls", [
    ({"fail": ["gemini"]}, 1), ({"fail": ["redact"]}, 0), ({"fail": ["armor"]}, 0),
    ({"prompt_hits": ["pi_and_jailbreak"]}, 0), ({"replies": [reply()], "reply_hits": ["rai"]}, 1),
    ({"replies": ["bad", "bad"]}, 2), ({"replies": [reply(next_steps=["DROP TABLE x"])]}, 1)])
def test_every_failure_uses_the_safe_template(options, calls):
    result, stub = run(**options)
    assert len(stub.sent_to_gemini) == calls
    assert result["handover_source"] == "template_fallback" and result["needs_human_review"]
    assert result["assigned_team"] == "platform-security"
    assert "DROP" not in json.dumps(result) and not any(s in json.dumps(result) for s in SECRETS)


@pytest.mark.parametrize("fail", ["model", "score"])
def test_missing_or_unsure_model_goes_to_manual_triage(fail):
    result, _ = run(replies=[reply()], fail=[fail])
    assert result["assigned_team"] == MANUAL_TEAM and result["needs_human_review"]


class Http:
    def __init__(self, *answers):
        self.answers, self.calls = list(answers), 0

    def request(self, *args, **kwargs):
        self.calls += 1
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        response = requests.Response()
        response.status_code, body = answer
        response._content = json.dumps(body).encode()
        return response


OK = (200, {"candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": "hello"}]}}]})


def gemini(http):
    return Gemini(http, "p", "m", sleep=lambda _: None)


def test_gemini_retries_only_temporary_errors():
    assert gemini(Http((503, {}), requests.Timeout(), OK)).write_note("t", "c", "x") == "hello"
    for http, calls in ((Http((404, {})), 1), (Http(*[(429, {})] * 3), 3)):
        with pytest.raises(GeminiUnavailable):
            gemini(http).write_note("t", "c", "x")
        assert http.calls == calls


def test_truncated_gemini_reply_is_not_used():
    cut = (200, {"candidates": [{"finishReason": "MAX_TOKENS", "content": {"parts": [{"text": "{"}]}}]})
    assert gemini(Http(cut)).write_note("t", "c", "x") == ""


@pytest.mark.parametrize("answer", [(500, {}), requests.Timeout(), (200, {}),
                                    (200, {"sanitizationResult": {"invocationResult": "PARTIAL"}})])
def test_model_armor_fails_closed(answer):
    with pytest.raises(ScreeningError):
        ModelArmor(Http(answer), "r", "t").screen_prompt("x")
