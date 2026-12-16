# The ops image: what the charts' setup jobs run (charts/*/files/scripts) and
# what playgroundctl needs, in the cluster: bash, kubectl, the bao CLI, jq,
# git, curl, openssl, playgroundctl, and the seed copy of projects/ (Gitea's
# first content). Build context: the repository root (Dockerfile.dockerignore
# keeps it to what's copied below).
FROM ghcr.io/astral-sh/uv:0.12.22 AS uv
# The same bao and kubectl as the cluster's: copied from their official images.
FROM quay.io/openbao/openbao:2.7.1 AS openbao
FROM registry.k8s.io/kubectl:v1.37.1 AS kubectl

FROM python:3.13.16-slim-trixie
COPY --from=uv /uv /usr/local/bin/uv
COPY --from=openbao /usr/bin/bao /usr/local/bin/bao
COPY --from=kubectl /bin/kubectl /usr/local/bin/kubectl

RUN apt-get update \
 && apt-get install -y --no-install-recommends bash ca-certificates curl git jq openssl \
 && rm -rf /var/lib/apt/lists/*

COPY platform/ops/playgroundctl /tmp/playgroundctl
RUN uv pip install --system --no-cache /tmp/playgroundctl && rm -rf /tmp/playgroundctl

COPY platform/ops/bin/ /usr/local/bin/
# The seed copy of the projects repository (playgroundctl publish-projects and
# the first import into Gitea read it here instead of from a git checkout).
COPY projects /opt/vetinari/projects
# The demo set's files for the projects repository (playgroundctl demo-setup publishes them).
COPY demo/projects /opt/vetinari/demo/projects
# Its dashboards (playgroundctl demo-publish publishes them and their rules).
COPY demo/dashboards /opt/vetinari/demo/dashboards
ENV PLAYGROUND_SEED_ROOT=/opt/vetinari

RUN useradd --uid 1000 --create-home ops
USER 1000
WORKDIR /tmp
