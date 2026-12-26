# syntax=docker/dockerfile:1

# The `brain` container (tech §1.2, §6.2): GBrain, and what runs it (`python -m jess_brain`). Build from the repository root:
#   docker build -t jess-brain:local -f jess_brain/Dockerfile .
# deploy/compose.yaml runs it as the host's `jess` user, with a read-only file system, `data/` read-only and `index/`.
# Nothing is downloaded once it runs. A release passes its version and commit, as jess/Dockerfile's does.

# Bun, which runs GBrain: its release for the image's platform, checked by digest. `baseline`: any x86-64 server
FROM scratch AS bun-amd64
ADD --checksum=sha256:e0446eb55995772eb9894bebae9a6be368d985a8b9271ee124486f9946eedd76 \
    https://github.com/oven-sh/bun/releases/download/bun-v1.4.4/bun-linux-x64-baseline.zip /bun.zip
FROM scratch AS bun-arm64
ADD --checksum=sha256:baa6bb36f51d6e58561e02bbea825038a9df454f673d6d776e8bbf86f8c7850e \
    https://github.com/oven-sh/bun/releases/download/bun-v1.4.4/bun-linux-aarch64.zip /bun.zip
FROM bun-$TARGETARCH AS bun

# GBrain stable-v0.60.887.0, the release of the trial (docs/research/gbrain-trial.md), by its commit. A new one is a
# change of its own: what jess_brain relies on is tried again
FROM python:3.14-slim AS gbrain
COPY --from=bun /bun.zip /tmp/
RUN python -m zipfile -e /tmp/bun.zip /tmp/bun && install -m 755 /tmp/bun/*/bun /usr/local/bin/bun
ADD --checksum=aa9f1384a6ea3c8cff36b2b1fa886df7a7e70416 \
    https://github.com/garrytan/gbrain.git#aa9f1384a6ea3c8cff36b2b1fa886df7a7e70416 /opt/gbrain
WORKDIR /opt/gbrain
# From its lock, without its packages' install scripts. Then its tests, documentation and other programs go
RUN bun install --frozen-lockfile --production --ignore-scripts \
    && rm -rf test tests evals docs internal rust rust-next apple CHANGELOG.md

FROM python:3.14-slim
# GBrain reads the data folder's commits with git
RUN apt-get update && apt-get install -y --no-install-recommends git && rm -rf /var/lib/apt/lists/*
COPY --from=gbrain /usr/local/bin/bun /usr/local/bin/bun
COPY --from=gbrain /opt/gbrain /opt/gbrain

# Nothing is written under /app or /opt at run time: HOME and the caches are in /tmp, which any UID can write
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    HOME=/tmp \
    XDG_CACHE_HOME=/tmp/.cache

WORKDIR /app
COPY jess_brain/ jess_brain/
RUN python -m compileall -q jess_brain

ARG VERSION=0.0.0+unreleased
ARG COMMIT=unknown
LABEL org.opencontainers.image.title="Jess's brain search" \
      org.opencontainers.image.source="https://github.com/Kahncode/jess" \
      org.opencontainers.image.licenses="Apache-2.0" \
      org.opencontainers.image.version="$VERSION" \
      org.opencontainers.image.revision="$COMMIT"

# No user of its own: Compose sets the host's UID and GID. Until then, not root
USER 65534:65534

ENTRYPOINT ["python", "-m", "jess_brain"]
