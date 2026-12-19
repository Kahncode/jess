ARG FACT_STOCK_IMAGE
FROM ${FACT_STOCK_IMAGE}
USER root
# PostgreSQL 18 for Jess's tests. Ubuntu 24.04 ships only 16, so it comes from the PostgreSQL project's own apt
# repository (PGDG), set up as https://www.postgresql.org/download/linux/ubuntu/ describes.
RUN apt-get update \
    && apt-get install --yes --no-install-recommends ca-certificates curl \
    && install -d /usr/share/postgresql-common/pgdg \
    && curl --fail --silent --show-error --location \
        -o /usr/share/postgresql-common/pgdg/apt.postgresql.org.asc \
        https://www.postgresql.org/media/keys/ACCC4CF8.asc \
    && . /etc/os-release \
    && echo "deb [signed-by=/usr/share/postgresql-common/pgdg/apt.postgresql.org.asc] https://apt.postgresql.org/pub/repos/apt ${VERSION_CODENAME}-pgdg main" \
        > /etc/apt/sources.list.d/pgdg.list \
    && apt-get update \
    && apt-get install --yes --no-install-recommends postgresql-18 \
    && rm -rf /var/lib/apt/lists/*
# initdb, pg_ctl and postgres on PATH, so tests can start a throwaway server as `fact`.
ENV PATH="/usr/lib/postgresql/18/bin:${PATH}"
USER fact
