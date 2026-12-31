FROM ubuntu:24.04@sha256:541f4bc68ba6724c7bbf055e3f8e9fd1be134f690a5521a22e7904249ed82f09 AS download
ADD --checksum=sha256:2bbee873a85f4ba41b769365a1832fe37c1ae3f0d35351c6f004f282e7d1d8a3 https://github.com/esbmc/esbmc/releases/download/v9.0.2/esbmc-linux.zip /esbmc.zip
RUN apt-get update \
    && apt-get install --yes --no-install-recommends unzip \
    && unzip -q /esbmc.zip

FROM ubuntu:24.04@sha256:541f4bc68ba6724c7bbf055e3f8e9fd1be134f690a5521a22e7904249ed82f09
RUN apt-get update \
    && apt-get install --yes --no-install-recommends g++ libc6-dev \
    && rm -rf /var/lib/apt/lists/*
COPY --from=download /release/license /usr/local/share/licenses/esbmc
COPY --from=download /release/bin/esbmc /usr/local/bin/esbmc
USER nobody
RUN esbmc --version
WORKDIR /work
