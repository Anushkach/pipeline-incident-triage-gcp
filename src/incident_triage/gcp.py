"""Small authenticated REST client. Credentials always come from ADC, never from files in the repo."""
import time

import google.auth
from google.auth.transport.requests import AuthorizedSession


class ApiError(RuntimeError):
    def __init__(self, status, message):
        super().__init__(f"HTTP {status}: {message}")
        self.status = status


def session():
    credentials, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
    return AuthorizedSession(credentials)


def call(http, method, url, body=None, timeout=30):
    response = http.request(method, url, json=body, timeout=timeout)
    if response.status_code >= 400:
        try:
            message = response.json()["error"]["message"]
        except (ValueError, KeyError, TypeError):
            message = response.reason
        raise ApiError(response.status_code, message)
    return response.json() if response.content else {}


class Vertex:
    """The Vertex AI calls this project needs: registry, endpoint and pipeline jobs."""

    def __init__(self, project, region, http=None):
        self.http = http or session()
        self.parent = f"projects/{project}/locations/{region}"
        self.base = f"https://{region}-aiplatform.googleapis.com/v1"

    def get(self, name):
        return call(self.http, "GET", f"{self.base}/{name}")

    def post(self, path, body, timeout=60):
        return call(self.http, "POST", f"{self.base}/{path}", body, timeout)

    def patch(self, name, body, mask):
        return call(self.http, "PATCH", f"{self.base}/{name}?updateMask={mask}", body)

    def wait(self, operation, timeout=2400, poll=10):
        deadline = time.monotonic() + timeout
        while not operation.get("done"):
            if time.monotonic() > deadline:
                raise TimeoutError(f"Operation still running: {operation['name']}")
            time.sleep(poll)
            operation = self.get(operation["name"])
        if "error" in operation:
            raise RuntimeError(operation["error"].get("message", "operation failed"))
        return operation.get("response", {})
