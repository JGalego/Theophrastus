FROM ubuntu:24.04@sha256:541f4bc68ba6724c7bbf055e3f8e9fd1be134f690a5521a22e7904249ed82f09 AS download
ADD --checksum=sha256:dd881cd289f588cae10e098b675fe77e2dc66cba7246a2ef2381f33a0f363c13 https://static.rust-lang.org/rustup/archive/1.29.4/x86_64-unknown-linux-gnu/rustup-init /rustup-init
ADD --checksum=sha256:1e1085ea784c153027bc0160b37fc530efbebad31751158f2a8063684de23e35 https://github.com/model-checking/kani/releases/download/kani-0.69.0/kani-0.69.0-x86_64-unknown-linux-gnu.tar.gz /kani.tar.gz
RUN chmod +x /rustup-init \
    && mkdir /opt/kani \
    && tar --extract --gzip --file /kani.tar.gz --directory /opt/kani --strip-components 1 --no-same-owner

FROM ubuntu:24.04@sha256:541f4bc68ba6724c7bbf055e3f8e9fd1be134f690a5521a22e7904249ed82f09
ENV RUSTUP_HOME=/opt/rustup CARGO_HOME=/opt/cargo RUSTUP_TOOLCHAIN=beta-2026-12-22-x86_64-unknown-linux-gnu
COPY --from=download /opt/kani /opt/kani
RUN --mount=from=download,target=/download \
    apt-get update \
    && apt-get install --yes --no-install-recommends ca-certificates gcc libc6-dev \
    && rm -rf /var/lib/apt/lists/* \
    && /download/rustup-init -y --no-modify-path --profile minimal --default-toolchain $RUSTUP_TOOLCHAIN \
    && ln -s $RUSTUP_HOME/toolchains/$RUSTUP_TOOLCHAIN /opt/kani/toolchain \
    && ln -s /opt/kani/bin/kani-driver /usr/local/bin/kani \
    && ln -s /opt/kani/bin/kani-driver /usr/local/bin/cargo-kani
ENV PATH=/opt/kani/bin:/opt/cargo/bin:$PATH
USER nobody
RUN kani --version
WORKDIR /work
