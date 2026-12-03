# Organizer-controlled C++ compiler and runtime; no benchmark data, no MPI.
FROM debian:bookworm-slim
RUN apt-get update && apt-get install -y --no-install-recommends g++ nlohmann-json3-dev libeigen3-dev && rm -rf /var/lib/apt/lists/*
ENV HOME=/tmp OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
COPY sdk/cpp/cdo_agent.hpp /opt/cdo/sdk/cdo_agent.hpp
USER 65534:65534
WORKDIR /submission
