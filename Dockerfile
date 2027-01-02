FROM node:24-slim@sha256:57701ab7c5e907b8a28c043c4ae5dad66156fc2016bc05602f07d688cf2c0202 AS interface
WORKDIR /web
COPY web/package.json web/package-lock.json ./
COPY web/app/package.json app/
COPY web/site/package.json site/
RUN npm ci --workspace app
COPY web/app app
COPY web/shared shared
COPY web/site/public/mark.svg site/public/
# The application offers the examples of the website, which expects them next to its own folder.
COPY web/site/src/playground/examples.ts site/src/playground/
COPY web/site/src/playground/examples site/src/playground/examples
COPY examples /examples
RUN npm exec -- vite build app --outDir /static

FROM docker:29-cli@sha256:cc8dfc3346c62e18fef4a763004e6a4a09edbe23c2796b5a531bc416fea27439 AS docker

FROM ghcr.io/astral-sh/uv:python3.14-trixie-slim@sha256:e77ac878fd4efce2e1def4c187ce5c96b81ad57ef7a744adb29e668650479e02
COPY --from=docker /usr/local/bin/docker /usr/local/bin/
COPY --from=docker /usr/local/libexec/docker/cli-plugins/docker-buildx /usr/local/libexec/docker/cli-plugins/
WORKDIR /app
COPY pyproject.toml uv.lock hatch_build.py README.md LICENSE NOTICE ./
COPY src src
COPY --from=interface /static src/theophrastus/static
RUN uv sync --locked --no-dev --no-editable --compile-bytecode
ENV PATH=/app/.venv/bin:$PATH THEOPHRASTUS_HOST=0.0.0.0 THEOPHRASTUS_DATA_DIR=/data
VOLUME /data
EXPOSE 8080
CMD ["theophrastus", "serve"]
