# Organizer-controlled runtime. No dataset, evaluator code or secrets.
FROM python:3.12-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/opt/cdo/sdk HOME=/tmp
COPY sdk/python/cdo_agent.py /opt/cdo/sdk/cdo_agent.py
USER 65534:65534
WORKDIR /submission
ENTRYPOINT ["python3", "-B", "-u"]
