"""Remove personal data and secrets before any text leaves the application.

Layer 1 is local patterns plus the known reporter name. Layer 2 is Sensitive Data Protection,
which also finds names in free text. The result is scanned again before it may be used.
"""
import re

from incident_triage.gcp import call

PATTERNS = {
    "EMAIL_ADDRESS": re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b"),
    "EMPLOYEE_ID": re.compile(r"\bEMP-?\d{4,6}\b", re.I),
    "PHONE_NUMBER": re.compile(r"(?<![\w-])(?:\+94[\s-]?|0)\d{2}[\s-]?\d{3}[\s-]?\d{4}\b"),
    "NATIONAL_ID": re.compile(r"\b(?:\d{9}[VXvx]|(?:19|20)\d{10})\b"),
    "IP_ADDRESS": re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b"),
    "SECRET": re.compile(
        r"\b(?:password|passwd|pwd|secret|token|api[_-]?key)\s*[=:]\s*[^\s,;]+|\bAIza[\w-]{30,}|\bya29\.[\w.-]+", re.I),
}


class RedactionError(RuntimeError):
    """Text could not be proven clean, so it must not be sent to the foundation model."""


def find_pii(text, names=()):
    found = {kind for kind, pattern in PATTERNS.items() if pattern.search(text)}
    if any(re.search(rf"\b{re.escape(part)}\b", text, re.I) for part in name_parts(names)):
        found.add("PERSON_NAME")
    return sorted(found)


def name_parts(names):
    parts = {p for name in names for p in [name, *name.split()] if len(p) > 2}
    return sorted(parts, key=len, reverse=True)


def redact_local(text, names=()):
    for kind, pattern in PATTERNS.items():
        text = pattern.sub(f"[{kind}]", text)
    for part in name_parts(names):
        text = re.sub(rf"\b{re.escape(part)}\b", "[PERSON_NAME]", text, flags=re.I)
    return text


class SensitiveDataProtection:
    def __init__(self, http, project, inspect_template, deidentify_template, timeout=10):
        self.http, self.timeout = http, timeout
        self.url = f"https://dlp.googleapis.com/v2/projects/{project}/locations/global/content:deidentify"
        self.templates = {"inspectTemplateName": inspect_template, "deidentifyTemplateName": deidentify_template}

    def redact(self, text):
        result = call(self.http, "POST", self.url, {"item": {"value": text}, **self.templates}, self.timeout)
        summaries = result.get("overview", {}).get("transformationSummaries", [])
        return result["item"]["value"], sorted({s["infoType"]["name"] for s in summaries if "infoType" in s})


def redact(text, names, service):
    """Return clean text and the kinds of data removed, or raise RedactionError."""
    local = redact_local(text, names)
    removed = set(find_pii(text, names))
    try:
        clean, kinds = service.redact(local)
    except Exception as error:
        raise RedactionError(f"Sensitive Data Protection unavailable ({type(error).__name__})") from error
    if find_pii(clean, names):
        raise RedactionError("personal data was still present after redaction")
    return clean, sorted(removed | set(kinds))
