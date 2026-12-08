# Base image for Dagster code: the project image (projects/Dockerfile) adds
# the pipelines on top. Build context: sdk/ (for the helpers package).
FROM ghcr.io/astral-sh/uv:0.12.22 AS uv

FROM python:3.13.16-slim-trixie
COPY --from=uv /uv /usr/local/bin/uv

COPY images/pipeline-base/requirements.txt /tmp/requirements.txt
# Transitive dependencies too: nothing newer than the pin date (versions.yaml).
RUN uv pip install --system --no-cache --exclude-newer 2026-11-05T00:00:00Z -r /tmp/requirements.txt

COPY helpers /tmp/helpers
RUN uv pip install --system --no-cache --no-deps /tmp/helpers && rm -rf /tmp/helpers

RUN useradd --uid 1000 --create-home dagster
USER 1000
WORKDIR /opt/dagster/app
# DuckDB extensions, preinstalled into the run user's home: run pods have no
# internet to download them. The same list as the notebook image (sdk/images/notebook/Dockerfile),
# so what passes check() in a notebook can load here too.
RUN python -c "import duckdb; con = duckdb.connect(); [con.install_extension(e) for e in ('httpfs', 'spatial', 'postgres', 'excel')]"

ENV DAGSTER_HOME=/opt/dagster/dagster_home \
    RUNTIME__DLTHUB_TELEMETRY=false \
    DLT_DATA_DIR=/tmp/dlt
