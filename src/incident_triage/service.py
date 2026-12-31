"""The triage workflow. Each dependency can fail and the engineer still gets a safe handover."""
from incident_triage.fm.armor import ScreeningError
from incident_triage.fm.gemini import GeminiUnavailable
from incident_triage.fm.redact import RedactionError, redact, redact_local
from incident_triage.fm.validate import InvalidOutput, UnsafeOutput, validate

MANUAL_TEAM = "manual-triage"
CHECKS = {
    "access_permission": "Compare the job identity's current roles with the roles it needs.",
    "data_quality": "Compare the failed records with the source before any reload.",
    "resource_limit": "Check quota, memory and run time against recent successful runs.",
    "schema_change": "Compare the source schema with the expected schema.",
    "upstream_delay": "Ask the source system owner for the new delivery time.",
}


class Classifier:
    """Authenticated call to the deployed Vertex AI endpoint."""

    def __init__(self, vertex, endpoint_id):
        self.vertex, self.path = vertex, f"{vertex.parent}/endpoints/{endpoint_id}:predict"

    def predict(self, text):
        reply = self.vertex.post(self.path, {"instances": [{"text": text}]}, timeout=20)
        return {**reply["predictions"][0], "model_version": reply.get("modelVersionId")}


def template_note(category):
    """Fixed wording with no model output and no log text, so it is always safe to show."""
    kind = category.replace("_", " ") if category else "unclassified"
    return {
        "summary": f"A pipeline incident was received ({kind}). The automatic summary is not available.",
        "severity": "unknown",
        "suspected_cause": "Not assessed automatically.",
        "evidence": [],
        "next_steps": ["Read the original alert in the monitoring system.",
                       CHECKS.get(category, "Decide which team should own this incident.")],
    }


class Triage:
    def __init__(self, classifier, redactor, armor, gemini, minimum_score=0.5, trace=lambda message: None):
        self.classifier, self.redactor, self.armor, self.gemini = classifier, redactor, armor, gemini
        self.minimum_score, self.trace = minimum_score, trace

    def run(self, incident):
        message = incident.get("message")
        if not isinstance(message, str) or not message.strip() or len(message) > 8000:
            raise ValueError("message must be 1 to 8000 characters of text")
        names = [incident["reported_by"]] if incident.get("reported_by") else []
        review = []

        try:
            text, removed = redact(message, names, self.redactor)
            clean = True
            self.trace(f"Redaction      removed {', '.join(removed) or 'nothing'}")
        except RedactionError as error:
            text, removed, clean = redact_local(message, names), [], False
            review.append(f"redaction: {error}")
            self.trace(f"Redaction      FAILED: {error}. Gemini will not be called.")

        category, team, prediction = None, MANUAL_TEAM, None
        try:
            prediction = self.classifier.predict(text)
            if prediction["score"] >= self.minimum_score:
                category, team = prediction["category"], prediction["team"]
            else:
                review.append(f"classifier: score {prediction['score']} is below {self.minimum_score}")
            self.trace(f"ML endpoint    {prediction['category']} score={prediction['score']} "
                       f"model version={prediction['model_version']} -> {team}")
        except Exception as error:
            review.append(f"classifier: unavailable ({type(error).__name__})")
            self.trace(f"ML endpoint    FAILED: {type(error).__name__}: {error} -> {team}")

        note, source = template_note(category), "template_fallback"
        if clean:
            try:
                note, source = self.write_note(text, category, team, names), "gemini"
            except (ScreeningError, GeminiUnavailable, InvalidOutput, UnsafeOutput) as error:
                review.append(f"handover: {error}")
                self.trace(f"Fallback       fixed template used: {error}")

        return {
            "incident_id": incident.get("incident_id"),
            "assigned_team": team,
            "prediction": prediction,
            "handover": note,
            "handover_source": source,
            "pii_removed": removed,
            "needs_human_review": bool(review),
            "review_reasons": review,
        }

    def write_note(self, text, category, team, names):
        hits = self.armor.screen_prompt(text)
        if hits:
            raise UnsafeOutput(f"incident text blocked by Model Armor ({', '.join(hits)})")
        self.trace("Prompt screen  passed Model Armor")
        feedback = None
        for attempt in (1, 2):
            raw = self.gemini.write_note(text, category, team, feedback)
            try:
                note = validate(raw, text, names)
                break
            except InvalidOutput as error:
                self.trace(f"Validation     attempt {attempt} rejected: {error}")
                if attempt == 2:
                    raise
                feedback = str(error)
        self.trace("Validation     format, evidence, numbers, commands and PII checks passed")
        hits = self.armor.screen_reply(raw)
        if hits:
            raise UnsafeOutput(f"reply blocked by Model Armor ({', '.join(hits)})")
        self.trace("Reply screen   passed Model Armor")
        return note.model_dump()
