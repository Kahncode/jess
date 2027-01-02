# syntax=docker/dockerfile:1

# The `sandbox` container (tech §1.6): Python with uv, Node with npm, git, Chromium and bubblewrap, and what runs programs for Jess
# in them
# (`python -m jess_sandbox`). Build from the repository root:
#   docker build -t jess-sandbox:local -f jess_sandbox/Dockerfile .
# deploy/compose.yaml runs it with its seccomp and AppArmor profiles, without which it doesn't start.
# A release passes its version and commit, as jess/Dockerfile's does.
#
# Pinned whole: the two images by digest, which Dependabot moves, and Debian's packages by the day of its archive below
FROM ghcr.io/astral-sh/uv:0.14.0@sha256:63f073253f2826c7776cfd6072c08003422c4ada0ed87c7edc734ad2358f2c7f AS uv

FROM python:3.14-slim-trixie@sha256:6d1ef73b35eb9aa9e2e268517bc82e2e8ec7a74dbac397b46c70b020331084d0
# To take newer packages, their security fixes included, move the day
ARG DEBIAN_DAY=20261226T000000Z
RUN rm -f /etc/apt/sources.list.d/* \
    && for suite in "debian trixie" "debian trixie-updates" "debian-security trixie-security"; do \
        set -- $suite; \
        echo "deb [check-valid-until=no] http://snapshot.debian.org/archive/$1/$DEBIAN_DAY $2 main"; \
    done > /etc/apt/sources.list \
    && apt-get -o Acquire::Retries=5 update \
    && apt-get -o Acquire::Retries=5 install -y --no-install-recommends bubblewrap ca-certificates git \
        chromium-headless-shell fontconfig fonts-liberation \
    && rm -rf /var/lib/apt/lists/*
# A browser without a font stops at its first page, and a run sees no /etc/fonts: its fonts are told here (jess/browser)
COPY jess_sandbox/fonts.conf /usr/local/lib/jess-sandbox/fonts.conf
COPY --from=uv /uv /uvx /usr/local/bin/
# What the script library's checks run, and Pydantic, by the hashes of the library's own lock (jess/library/seed)
COPY jess/library/seed/pyproject.toml jess/library/seed/uv.lock /tmp/library/
RUN uv export --project /tmp/library --frozen --quiet --no-emit-project --output-file /tmp/library/requirements.txt \
    && uv pip install --system --no-cache --no-build --require-hashes --compile-bytecode --requirement /tmp/library/requirements.txt \
    && rm -rf /tmp/library
# For the MCP servers written for Node: the Node and the npm that came with these checks
RUN there="$(python -c 'import pathlib, nodejs_wheel; print(pathlib.Path(nodejs_wheel.__file__).parent)')" \
    && chmod a+rx "$there/bin/node" "$there/lib/node_modules/npm/bin/npm-cli.js" \
    && ln -s "$there/bin/node" /usr/local/bin/node \
    && ln -s "$there/lib/node_modules/npm/bin/npm-cli.js" /usr/local/bin/npm \
    && node --version && npm --version
# What the programs Jess sends here use (`sandbox` in pyproject.toml), as uv.lock pins it, by its hashes
COPY pyproject.toml uv.lock /tmp/locked/
RUN uv export --project /tmp/locked --frozen --only-group sandbox --output-file /tmp/locked/requirements.txt \
    && uv pip install --system --no-cache --require-hashes --only-binary :all: --compile-bytecode -r /tmp/locked/requirements.txt \
    && rm -rf /tmp/locked
# Playwright and Debian's Chromium are pinned apart: a pair that doesn't work together is no image
RUN FONTCONFIG_FILE=/usr/local/lib/jess-sandbox/fonts.conf python -c "from playwright.sync_api import sync_playwright as start; \
    p = start().start(); b = p.chromium.launch(executable_path='/usr/bin/chromium-headless-shell', chromium_sandbox=False); \
    page = b.new_page(); page.set_content('<p>It works'); print(b.version, page.inner_text('p'), len(page.screenshot())); \
    b.close(); p.stop()"
# Python's image leaves its library uncompiled, and nothing can write here at run time: each run would compile it again
RUN python -m compileall -q -j 0 -x "/(test|idlelib|site-packages)/" /usr/local/lib/python3.14

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    HOME=/tmp

WORKDIR /app
COPY shared/__init__.py shared/sandbox_frames.py shared/
COPY jess_sandbox/ jess_sandbox/
# The one file of these that a run sees (jess_sandbox/confine.py).
RUN python -m compileall -q jess_sandbox shared \
    && install -D --mode=644 jess_sandbox/inside.py /usr/local/lib/jess-sandbox/inside.py

ARG VERSION=0.0.0+unreleased
ARG COMMIT=unknown
LABEL org.opencontainers.image.title="Jess's sandbox" \
      org.opencontainers.image.source="https://github.com/Kahncode/jess" \
      org.opencontainers.image.licenses="Apache-2.0" \
      org.opencontainers.image.version="$VERSION" \
      org.opencontainers.image.revision="$COMMIT"

# A user of its own, which owns nothing here or on the server: Compose sets the same
USER 47610:47610

ENTRYPOINT ["python", "-m", "jess_sandbox"]
