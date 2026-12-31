"""Model Armor screening for prompts and replies."""
from incident_triage.gcp import call


class ScreeningError(RuntimeError):
    """The screen did not complete, so the content is treated as unsafe."""


class ModelArmor:
    def __init__(self, http, region, template, timeout=10):
        self.http, self.timeout = http, timeout
        self.base = f"https://modelarmor.{region}.rep.googleapis.com/v1/{template}"

    def _screen(self, method, body):
        try:
            result = call(self.http, "POST", f"{self.base}:{method}", body, self.timeout)["sanitizationResult"]
        except Exception as error:
            raise ScreeningError(f"Model Armor unavailable ({type(error).__name__})") from error
        if result.get("invocationResult") != "SUCCESS":
            raise ScreeningError("Model Armor did not run every filter")
        if result.get("filterMatchState") == "NO_MATCH_FOUND":
            return []
        hits = [name for name, value in result.get("filterResults", {}).items() if "'MATCH_FOUND'" in str(value)]
        return sorted(hits) or ["unspecified"]

    def screen_prompt(self, text):
        return self._screen("sanitizeUserPrompt", {"userPromptData": {"text": text}})

    def screen_reply(self, text):
        return self._screen("sanitizeModelResponse", {"modelResponseData": {"text": text}})
