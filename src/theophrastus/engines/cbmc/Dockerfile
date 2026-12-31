FROM scratch AS download
ADD --checksum=sha256:b3721aa541038384d7801ea3aeabbcddc3e8845ac8f1cbff637cf8dec7481ac8 https://github.com/diffblue/cbmc/releases/download/cbmc-6.11.0/ubuntu-24.04-cbmc-6.11.0-Linux.deb /cbmc.deb

FROM ubuntu:24.04@sha256:541f4bc68ba6724c7bbf055e3f8e9fd1be134f690a5521a22e7904249ed82f09
RUN --mount=from=download,target=/download \
    apt-get update \
    && apt-get install --yes --no-install-recommends /download/cbmc.deb libc6-dev \
    && rm -rf /var/lib/apt/lists/*
USER nobody
RUN cbmc --version
WORKDIR /work
