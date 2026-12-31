FROM scratch AS download
ADD --checksum=sha256:dd354d8f12414de3ca9c53290c70c38f4272bd6d6c9b659da24fd3438873bea1 https://github.com/leanprover/lean4/releases/download/v4.37.1/lean-4.37.1-linux.tar.zst /lean.tar.zst

FROM ubuntu:24.04@sha256:541f4bc68ba6724c7bbf055e3f8e9fd1be134f690a5521a22e7904249ed82f09
ENV PATH=/opt/lean/bin:$PATH LEAN_PATH=/opt/library
WORKDIR /tmp/mathlib
RUN --mount=from=download,target=/download \
    apt-get update \
    && apt-get install --yes --no-install-recommends ca-certificates curl git zstd \
    && rm -rf /var/lib/apt/lists/* \
    && mkdir /opt/lean /opt/library \
    && tar --extract --zstd --file /download/lean.tar.zst --directory /opt/lean --strip-components 1 --no-same-owner \
    && git init --quiet \
    && git fetch --quiet --depth 1 https://github.com/leanprover-community/mathlib4 58f6e1abecd1dd1ec62c854c5c1d0aa266502bcf \
    && git checkout --quiet FETCH_HEAD \
    && MATHLIB_CACHE_DIR=/tmp/cache LEAN_PATH= lake exe cache get \
    && mv .lake/build/lib/lean/* .lake/packages/*/.lake/build/lib/lean/* /opt/library \
    && find /opt/library -type f \( -name '*.hash' -o -name '*.ilean' -o -name '*.trace' \) -delete \
    && chmod -R a+rX /opt/library \
    && install -D --mode 644 LICENSE /usr/local/share/licenses/mathlib/LICENSE \
    && rm -rf /tmp/cache /tmp/mathlib/.??* /tmp/mathlib/* /opt/lean/lib/lean/*.a /opt/lean/lib/libLLVM* /opt/lean/lib/libclang*
USER nobody
RUN echo 'import Mathlib.Tactic' | lean --stdin
WORKDIR /work
