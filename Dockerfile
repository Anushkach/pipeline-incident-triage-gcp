FROM python:3.12-slim
WORKDIR /app
COPY requirements-ml.txt .
RUN pip install --no-cache-dir -r requirements-ml.txt
COPY config config
COPY data data
COPY src src
ENV PYTHONPATH=/app/src PYTHONUNBUFFERED=1
USER 65534
CMD ["python", "-m", "incident_triage.ml.serve"]
