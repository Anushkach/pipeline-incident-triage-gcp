"""Prediction server for a Vertex AI endpoint. Vertex AI handles authentication before requests get here."""
import json
import os
from pathlib import Path
import tempfile
from urllib.parse import quote

from fastapi import FastAPI, HTTPException
import joblib
from pydantic import BaseModel, Field
import uvicorn

from incident_triage.ml.dataset import TEAMS


class Instance(BaseModel):
    text: str = Field(min_length=1, max_length=8000)


class Request(BaseModel):
    instances: list[Instance] = Field(min_length=1, max_length=32)


def fetch(uri):
    """Return a local directory holding the model files, downloading them from GCS if needed."""
    if not uri.startswith("gs://"):
        return Path(uri)
    from incident_triage.gcp import session
    bucket, _, prefix = uri[5:].partition("/")
    target, http = Path(tempfile.mkdtemp()), session()
    for name in ("model.joblib", "metadata.json"):
        key = quote(f"{prefix.rstrip('/')}/{name}", safe="")
        response = http.get(f"https://storage.googleapis.com/storage/v1/b/{bucket}/o/{key}?alt=media", timeout=60)
        response.raise_for_status()
        (target / name).write_bytes(response.content)
    return target


def create_app(model_dir):
    model = joblib.load(Path(model_dir) / "model.joblib")
    release = json.loads((Path(model_dir) / "metadata.json").read_text(encoding="utf-8"))["release"]
    app = FastAPI()

    @app.get("/health")
    def health():
        return {"status": "ok", "release": release}

    @app.post("/predict")
    def predict(request: Request):
        if any(not i.text.strip() for i in request.instances):
            raise HTTPException(400, "text must not be blank")
        results = []
        for row in model.predict_proba([i.text for i in request.instances]):
            best = row.argmax()
            category = str(model.classes_[best])
            results.append({"category": category, "team": TEAMS[category],
                            "score": round(float(row[best]), 4), "release": release})
        return {"predictions": results}

    return app


if __name__ == "__main__":
    uvicorn.run(create_app(fetch(os.environ["AIP_STORAGE_URI"])), host="0.0.0.0",
                port=int(os.getenv("AIP_HTTP_PORT", "8080")))
