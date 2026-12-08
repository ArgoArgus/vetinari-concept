# The Dagster code image: the pipeline base plus this project's pipelines.
# Built from main of playground/projects on every merge (in the demo by
# platform/pipelines/ci.sh, in production by CI).
FROM playground-pipeline-base
COPY --chown=1000:1000 pipelines/pipelines /opt/dagster/app/pipelines
