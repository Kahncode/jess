ARG FACT_STOCK_IMAGE
FROM ${FACT_STOCK_IMAGE}
USER root
# PostgreSQL 18 for Jess's tests. Ubuntu 24.04 ships only 16, so it comes from the PostgreSQL project's own apt
# repository (PGDG), added by the script and key that Ubuntu's postgresql-common package ships.
RUN apt-get update \
    && apt-get install --yes --no-install-recommends postgresql-common \
    && /usr/share/postgresql-common/pgdg/apt.postgresql.org.sh -y \
    && apt-get install --yes --no-install-recommends postgresql-18 \
    && rm -rf /var/lib/apt/lists/*
# initdb, pg_ctl and postgres on PATH, so tests can start a throwaway server as `fact`.
ENV PATH="/usr/lib/postgresql/18/bin:${PATH}"
USER fact
