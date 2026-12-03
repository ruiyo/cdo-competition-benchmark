FROM ubuntu:24.04
ENV DEBIAN_FRONTEND=noninteractive PYTHONUNBUFFERED=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
RUN apt-get update && apt-get install -y --no-install-recommends g++ git openmpi-bin libopenmpi-dev libeigen3-dev python3 python3-numpy ca-certificates && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY . /app
RUN python3 tools/prepare.py && python3 tools/audit.py && python3 tools/build.py
ENTRYPOINT ["python3","tools/run_validation.py"]
CMD ["--profile","representative"]
