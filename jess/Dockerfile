# syntax=docker/dockerfile:1

# One image: the API and the worker, the migrations' one-shot step, the web app the API serves, and `secrets`
# and `backups` (`python -m jess secrets` and `backups`, which import nothing of the app). Build from the repository root:
#   docker build -t jess -f jess/Dockerfile .
# deploy/compose.yaml runs it as the host's `jess` user, whatever its UID and GID (tech §1.14), with the database
# passwords in mounted secret files: config.prod.yaml for the API and the worker (`api`, `worker`), and
# config.prod.migrate.yaml for `migrate upgrade head`. `healthcheck api|worker` is the containers' health check.
# A release passes its version and commit, which the image's labels and `/health` give, and its notes:
#   docker buildx build --build-arg VERSION=1.2.0 --build-arg COMMIT=$(git rev-parse HEAD) \
#     --build-arg BRAIN_IMAGE=ghcr.io/kahncode/jess-brain@sha256:... \
#     --build-arg SANDBOX_IMAGE=ghcr.io/kahncode/jess-sandbox@sha256:... \
#     --build-context release-notes=<a folder with notes.md> ...

# The web app, built once and copied into the image as files: Node is not in the image. Built on the build machine's
# platform, whatever the image's: the files are the same for every platform
FROM --platform=$BUILDPLATFORM node:26-slim AS web
ENV COREPACK_ENABLE_DOWNLOAD_PROMPT=0
RUN corepack enable pnpm
WORKDIR /web
COPY web/package.json web/pnpm-lock.yaml web/pnpm-workspace.yaml ./
RUN pnpm install --frozen-lockfile
COPY web/ ./
RUN pnpm build

# The release notes. The Release workflow gives them as the build context `release-notes`, a folder with notes.md,
# which takes this stage's place; a build from the sources alone gets this one. The updater reads them from the
# verified image, for the update card and the history (tech §1.10)
FROM python:3.14-slim AS release-notes
RUN echo "Built from the sources, not released." > /notes.md

# wal-g, for the database's backups (jess_backups, tech §2.8): its release for the image's platform, checked by digest
FROM scratch AS wal-g-amd64
ADD --chmod=755 --checksum=sha256:ef16ca5fc079feab65c79cfdb75d80ce0d84622a3ab25b1fd2c8a3b9f1e0d9e5 \
    https://github.com/wal-g/wal-g/releases/download/v3.0.10/wal-g-pg-22.04-amd64 /wal-g
FROM scratch AS wal-g-arm64
ADD --chmod=755 --checksum=sha256:b137200f2adef0787ac5b460d0c2be56be0284811bbb42f5f8819daa82058223 \
    https://github.com/wal-g/wal-g/releases/download/v3.0.10/wal-g-pg-22.04-aarch64 /wal-g
FROM wal-g-$TARGETARCH AS wal-g

# git-lfs, for the large files of the data folder (jess/data_lfs.py, tech §4.9), pinned the same way
FROM scratch AS git-lfs-amd64
ADD --checksum=sha256:e72cf723a4a660438862282e8aecf3885fc8123e88bfcad534cf6b941a354b75 \
    https://github.com/git-lfs/git-lfs/releases/download/v3.8.1/git-lfs-linux-amd64-v3.8.1.tar.gz /git-lfs.tar.gz
FROM scratch AS git-lfs-arm64
ADD --checksum=sha256:67895dd77b63329796bc5efdd47b57f218e1f7b98717ebaf936a8238dbcaec0f \
    https://github.com/git-lfs/git-lfs/releases/download/v3.8.1/git-lfs-linux-arm64-v3.8.1.tar.gz /git-lfs.tar.gz
FROM git-lfs-$TARGETARCH AS git-lfs

FROM python:3.14-slim
# The data folder is a git repository (jess/data_repo.py)
RUN apt-get update && apt-get install -y --no-install-recommends git && rm -rf /var/lib/apt/lists/*
RUN --mount=type=bind,from=git-lfs,target=/mnt/git-lfs \
    tar --extract --gzip --file /mnt/git-lfs/git-lfs.tar.gz --directory /usr/local/bin --no-same-owner \
        --strip-components=1 git-lfs-3.8.1/git-lfs && git lfs version
COPY --from=ghcr.io/astral-sh/uv:0.14.0 /uv /bin/
COPY --from=wal-g /wal-g /usr/local/bin/wal-g
# `backups` runs as PostgreSQL's user (999 in its official image): wal-g stops when its UID has no account in the image
RUN useradd --uid 999 --user-group --no-create-home --home-dir /nonexistent --shell /usr/sbin/nologin postgres

# Nothing is written under /app at run time: bytecode is compiled here, and HOME and the caches are in /tmp, which any
# UID can write
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    UV_NO_CACHE=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_PYTHON_DOWNLOADS=0 \
    HOME=/tmp \
    XDG_CACHE_HOME=/tmp/.cache \
    PATH="/app/.venv/bin:$PATH" \
    CONFIG_YAML_PATH=/app/jess/config/config.prod.yaml

WORKDIR /app

# Dependencies first, from the lock alone, so a code change reuses this layer. The host tools are a member of the
# workspace: uv reads their pyproject.toml, but they are not installed in the image
COPY pyproject.toml uv.lock ./
COPY host/pyproject.toml host/
RUN uv sync --locked --no-dev --no-install-workspace

COPY README.md ./
COPY shared/ shared/
COPY jess/ jess/
COPY jess_backups/ jess_backups/
COPY jess_secrets/ jess_secrets/
RUN uv sync --locked --no-dev && python -m compileall -q jess jess_backups jess_secrets shared

# Served by the API (`web.dist` in config.prod.yaml)
COPY --from=web /web/dist/ web/

# What a server takes from the release, copied out by the installer from a container that never starts (tech §1.10):
# the Compose file and the files it mounts, and the host tools' sources, lock and Python version. Not installed here
COPY .python-version ./
COPY deploy/ deploy/
# The release's own images of `brain` and `sandbox`, by digest, go into its Compose file: an updater that verified this
# image needs no other setting to start them. Built from the sources alone, they stay the local ones
# (jess_brain/Dockerfile, jess_sandbox/Dockerfile)
ARG BRAIN_IMAGE=jess-brain:local
ARG SANDBOX_IMAGE=jess-sandbox:local
RUN sed -i "s|jess-brain:local|$BRAIN_IMAGE|; s|jess-sandbox:local|$SANDBOX_IMAGE|" deploy/compose.yaml \
    && grep -qF ":-$BRAIN_IMAGE}" deploy/compose.yaml && grep -qF ":-$SANDBOX_IMAGE}" deploy/compose.yaml
COPY host/ host/
COPY --from=release-notes /notes.md release-notes.md

# Last, so a new version reuses every layer above. APP_VERSION and APP_COMMIT override the config file's
ARG VERSION=0.0.0+unreleased
ARG COMMIT=unknown
LABEL org.opencontainers.image.title="Jess" \
      org.opencontainers.image.source="https://github.com/Kahncode/jess" \
      org.opencontainers.image.licenses="Apache-2.0" \
      org.opencontainers.image.version="$VERSION" \
      org.opencontainers.image.revision="$COMMIT"
ENV APP_VERSION=$VERSION \
    APP_COMMIT=$COMMIT

# No user of its own: Compose sets the host's UID and GID. Until then, not root
USER 65534:65534

EXPOSE 8080

# `python -m jess` sets the umask to 002, so the files it writes are group-readable and group-writable
ENTRYPOINT ["python", "-m", "jess"]
CMD ["api"]
