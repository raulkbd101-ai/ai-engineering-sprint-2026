FROM python:3.12-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1
ENV PYTHONPATH=/app:/app/src

WORKDIR /app

COPY pyproject.toml README.md requirements.txt ./
COPY src/ ./src/
RUN pip install --upgrade pip && pip install -r requirements.txt

COPY scripts/ ./scripts/

RUN mkdir -p /app/data

EXPOSE 8000

CMD ["uvicorn", "ai_engineering_sprint_2026.main:app", "--host", "0.0.0.0", "--port", "8000"]