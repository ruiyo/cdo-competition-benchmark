# Organizer-controlled runtime. No dataset, evaluator code or secrets.
FROM debian:bookworm-slim AS launcher
RUN apt-get update && apt-get install -y --no-install-recommends gcc libc6-dev && rm -rf /var/lib/apt/lists/*
COPY docker/socket_launcher.c /src/socket_launcher.c
RUN gcc -O2 -Wall -Wextra /src/socket_launcher.c -o /cdo-socket-launcher
FROM python:3.12-slim-bookworm
COPY --from=launcher /cdo-socket-launcher /opt/cdo/socket-launcher
RUN mkdir -p /run/cdo
RUN python3 -m pip install --no-cache-dir numpy==2.2.6
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/opt/cdo/sdk HOME=/tmp OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1
COPY sdk/python/cdo_agent.py sdk/python/cdo_wire.py /opt/cdo/sdk/
USER 65534:65534
WORKDIR /submission
ENTRYPOINT ["python3", "-B", "-u"]
