FROM ubuntu:24.04@sha256:541f4bc68ba6724c7bbf055e3f8e9fd1be134f690a5521a22e7904249ed82f09 AS download
ADD --checksum=sha256:dd881cd289f588cae10e098b675fe77e2dc66cba7246a2ef2381f33a0f363c13 https://static.rust-lang.org/rustup/archive/1.29.4/x86_64-unknown-linux-gnu/rustup-init /rustup-init
ADD --checksum=sha256:5ba9497f2f90cf652b3aced4b5cb259cac6345b69f47c4c704c6a8702e78ac75 https://github.com/verus-lang/verus/releases/download/release/0.2026.12.27.fb52791/verus-0.2026.12.27.fb52791-x86-linux.zip /verus.zip
RUN chmod +x /rustup-init \
    && apt-get update \
    && apt-get install --yes --no-install-recommends unzip \
    && unzip -q /verus.zip -d /opt

FROM ubuntu:24.04@sha256:541f4bc68ba6724c7bbf055e3f8e9fd1be134f690a5521a22e7904249ed82f09
ENV RUSTUP_HOME=/opt/rustup CARGO_HOME=/opt/cargo RUSTUP_TOOLCHAIN=1.100.1-x86_64-unknown-linux-gnu
COPY --from=download /opt/verus-x86-linux /opt/verus
RUN --mount=from=download,target=/download \
    apt-get update \
    && apt-get install --yes --no-install-recommends ca-certificates gcc libc6-dev \
    && rm -rf /var/lib/apt/lists/* \
    && /download/rustup-init -y --no-modify-path --profile minimal --default-toolchain $RUSTUP_TOOLCHAIN
ENV PATH=/opt/verus:/opt/cargo/bin:$PATH
USER nobody
RUN verus --version
WORKDIR /work
