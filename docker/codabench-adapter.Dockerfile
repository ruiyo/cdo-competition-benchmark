FROM python:3.12-slim-bookworm
RUN apt-get update && apt-get install -y --no-install-recommends openssl && rm -rf /var/lib/apt/lists/*
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
# No Docker CLI, private signing key, evaluator or benchmark data.
RUN mkdir -p /app /run/cdo-pilot
