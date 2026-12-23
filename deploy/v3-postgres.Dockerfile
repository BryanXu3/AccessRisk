FROM postgres:17-bookworm@sha256:837bed18782820fe967067cb5328b02b0d9992c1be9a37ee0c9c492cfc03af3b
ARG PGAUDIT_DEB_VERSION=17.2-1.pgdg12+1
RUN apt-get update \
    && apt-get install -y --no-install-recommends "postgresql-17-pgaudit=${PGAUDIT_DEB_VERSION}" \
    && rm -rf /var/lib/apt/lists/*
