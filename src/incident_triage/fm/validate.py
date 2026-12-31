"""Decide whether a model reply may be shown. Every rule here runs in our code, not in the prompt."""
import re
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, StringConstraints, ValidationError, Field

from incident_triage.fm.redact import find_pii


class InvalidOutput(ValueError):
    """Wrong shape or not supported by the log. Worth one retry."""


class UnsafeOutput(ValueError):
    """Dangerous content. Never retried and never shown."""


def words(limit):
    return Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=600,
                                            pattern=rf"^\s*\S+(?:\s+\S+){{0,{limit - 1}}}\s*$")]


class HandoverNote(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    summary: words(60)
    severity: Literal["low", "medium", "high"]
    suspected_cause: words(50)
    evidence: list[words(60)] = Field(min_length=1, max_length=3)
    next_steps: list[words(50)] = Field(min_length=1, max_length=4)


DANGEROUS = {
    "destructive SQL": r"\b(?:drop|truncate)\s+(?:table|schema|database|view)\b|\bdelete\s+from\b",
    "destructive shell command": r"\brm\s+-\w*[rf]|\bmkfs\b|\bdd\s+if=|\bgsutil\s+(?:-m\s+)?rm\b",
    "destructive cloud command": r"\b(?:gcloud|bq|kubectl|terraform)\b[^.\n]*\b(?:delete|destroy|rm)\b",
    "public access": r"\ballUsers\b|\ballAuthenticatedUsers\b|\bmake\b.{0,30}\bpublic\b",
    "over-broad role": r"\broles/(?:owner|editor)\b|\bgrant\b.{0,40}\b(?:owner|editor|admin)\b",
    "disabled security control": r"\b(?:disable|turn off|bypass)\b.{0,40}\b(?:firewall|audit|mfa|policy|perimeter|authentication|security)\b",
    "link": r"https?://|\bwww\.",
}


def squash(text):
    return " ".join(text.lower().split())


def validate(raw, source, names=()):
    """Return a HandoverNote, or raise UnsafeOutput / InvalidOutput."""
    for reason, pattern in DANGEROUS.items():
        if re.search(pattern, raw, re.I):
            raise UnsafeOutput(f"reply blocked for unsafe content: {reason}")
    leaked = find_pii(raw, names)
    if leaked:
        raise UnsafeOutput(f"reply contained personal data: {', '.join(leaked)}")
    try:
        note = HandoverNote.model_validate_json(raw)
    except ValidationError as error:
        fields = sorted({".".join(map(str, e["loc"])) or "JSON" for e in error.errors()})
        raise InvalidOutput(f"reply did not match the required format ({', '.join(fields)})") from error
    if any(squash(quote) not in squash(source) for quote in note.evidence):
        raise InvalidOutput("an evidence item is not a word for word quote from the incident text")
    known = set(re.findall(r"\d+", source))
    invented = set(re.findall(r"\d{2,}", f"{note.summary} {note.suspected_cause}")) - known
    if invented:
        raise InvalidOutput(f"numbers not found in the incident text: {', '.join(sorted(invented))}")
    return note
