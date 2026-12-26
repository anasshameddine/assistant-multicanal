FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DEFAULT_TIMEOUT=120 \
    PIP_RETRIES=8

WORKDIR /srv
RUN useradd --create-home appuser \
    && mkdir -p /mlflow/artifacts \
    && chown -R appuser /mlflow

COPY requirements.txt .
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install -r requirements.txt

COPY entrypoint.py .

USER appuser
EXPOSE 5000
CMD ["python", "entrypoint.py"]
