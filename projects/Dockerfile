# The Dagster code image: the pipeline base plus this project's pipelines.
# Built from main of playground/projects on every merge, in the cluster
# (.gitea/workflows/pipelines-image.yaml); BASE_IMAGE is the platform's
# pipeline base image, given by that build.
ARG BASE_IMAGE=playground-pipeline-base
FROM ${BASE_IMAGE}
COPY --chown=1000:1000 pipelines/pipelines /opt/dagster/app/pipelines
