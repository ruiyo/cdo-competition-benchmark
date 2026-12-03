# Organizer-controlled runtime. No dataset, evaluator code or secrets.
FROM python:3.12-slim-bookworm
RUN python3 -m pip install --no-cache-dir numpy==2.2.6
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/opt/cdo/sdk HOME=/tmp OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1
COPY sdk/python/cdo_agent.py sdk/python/cdo_wire.py /opt/cdo/sdk/
USER 65534:65534
WORKDIR /submission
ENTRYPOINT ["python3", "-B", "-u"]
