# The notebook image: Jupyter Docker Stacks scipy plus the playground's data
# tools, the bao CLI and playground_helpers. Also used by the marimo app server.
# Build context: sdk/ (so the helpers package and the templates are in reach).
#
# Layers are ordered from heaviest and rarest to change to smallest and most
# often changed: Docker rebuilds every layer after the first one that changed,
# so an edit to the start hook, the helpers, a template or an example rebuilds
# only the last few small layers, not Chromium and the Python packages.
FROM quay.io/openbao/openbao:2.7.1 AS bao
FROM ghcr.io/astral-sh/uv:0.12.22 AS uv

FROM quay.io/jupyter/scipy-notebook:2026-10-19

COPY --from=bao /usr/bin/bao /usr/local/bin/bao
COPY --from=uv /uv /usr/local/bin/uv
# (called by full path below: the base image has its own, newer uv on PATH)

# 1. Playwright and Chromium for marimo's PDF export, installed at build time
#    because pods can't download them. The heaviest layer (a browser and its
#    system libraries); it changes only with the Playwright version.
ENV PLAYWRIGHT_BROWSERS_PATH=/opt/ms-playwright
RUN /usr/local/bin/uv pip install --python /opt/conda/bin/python --no-cache \
      --exclude-newer 2026-11-01T00:00:00Z playwright==1.64.1
USER root
RUN /opt/conda/bin/playwright install --with-deps chromium && chmod -R a+rX /opt/ms-playwright \
    && rm -rf /var/lib/apt/lists/*
USER ${NB_UID}

# 2. Python packages, into the image's conda environment; packages already in
#    the base image keep their versions unless a pin needs another.
COPY images/notebook/requirements.txt /tmp/requirements.txt
RUN /usr/local/bin/uv pip install --python /opt/conda/bin/python --no-cache -r /tmp/requirements.txt
# Pinned by date:
# - jupyterlab-git (the git panel) and copier (the templates, sdk/templates);
# - MCP, for agents such as Claude Code on a person's computer: jupyter-mcp-server
#   (a Jupyter server extension at /user/<you>/mcp) and the mcp package, which
#   marimo's own MCP endpoint needs (see marimo-mcp);
# - plotly, for maps on a basemap in apps and notebooks (px.scatter_map; the
#   tiles come from the viewer's browser, not the pod);
# - jupyter-fs, the bucket panels in JupyterLab over the playground:// filesystem
#   (see jupyter-server-buckets.py). Its wheel doesn't enable its server
#   extension itself, and `jupyter server extension enable` fails its own
#   validation here, so the enable file is written directly.
RUN /usr/local/bin/uv pip install --python /opt/conda/bin/python --no-cache \
      --exclude-newer 2026-11-01T00:00:00Z jupyterlab-git==0.55.0 copier==9.19.1 \
      jupyter-mcp-server==2.2.4 mcp==2.3.0 plotly==7.1.0 jupyter-fs==1.2.1 \
    && echo '{"ServerApp": {"jpserver_extensions": {"jupyterfs": true}}}' \
         > /opt/conda/etc/jupyter/jupyter_server_config.d/jupyterfs.json

# 3. DuckDB extensions (excel for read_xlsx), preinstalled because pods have
#    no internet to download them. Kept outside $HOME (a volume in JupyterHub);
#    the start hook copies them into ~/.duckdb, where DuckDB looks by default.
USER root
RUN mkdir -p /opt/duckdb && chown ${NB_UID}:${NB_GID} /opt/duckdb
USER ${NB_UID}
RUN python -c "import duckdb; con = duckdb.connect(config={'extension_directory': '/opt/duckdb/extensions'}); [con.install_extension(e) for e in ('httpfs', 'spatial', 'postgres', 'excel')]"

# 4. Jupyter Server settings appended to the image's server config (Jupyter
#    Server reads jupyter_server_config.d/*.json only for extensions): marimo
#    inside JupyterLab, and the bucket panels. Then two small fixes to marimo for
#    this setting (see patch-marimo.sh).
COPY images/notebook/jupyter-server-playground.py images/notebook/jupyter-server-buckets.py /tmp/
USER root
RUN cat /tmp/jupyter-server-playground.py /tmp/jupyter-server-buckets.py >> /etc/jupyter/jupyter_server_config.py \
    && rm /tmp/jupyter-server-playground.py /tmp/jupyter-server-buckets.py
USER ${NB_UID}
COPY --chmod=0755 --chown=${NB_UID}:${NB_GID} images/notebook/patch-marimo.sh /tmp/patch-marimo.sh
RUN /tmp/patch-marimo.sh && rm /tmp/patch-marimo.sh

# 5. What changes most, as small layers, last.
# The helpers (an edit to sdk/helpers rebuilds the image).
COPY --chown=${NB_UID}:${NB_GID} helpers /tmp/helpers
# Compiled here and then read-only: people read them (~/reference/playground_helpers links here), never edit
# the installed copy (their source is the platform repository's sdk/helpers).
RUN /usr/local/bin/uv pip install --python /opt/conda/bin/python --no-cache --no-deps /tmp/helpers && rm -rf /tmp/helpers \
    && pkg=$(/opt/conda/bin/python -c "import os, playground_helpers; print(os.path.dirname(playground_helpers.__file__))") \
    && /opt/conda/bin/python -m compileall -q "$pkg" && chmod -R a-w "$pkg"
COPY templates /opt/playground/templates
# The credential helper fetches the person's Gitea token from OpenBao whenever
# git needs it (never stored); marimo-mcp starts marimo's MCP endpoint; the
# start hook is JupyterHub's postStart hook (see charts/vetinari-workspace/values.yaml).
COPY --chmod=0755 images/notebook/git-credential-playground images/notebook/marimo-mcp \
     images/notebook/playground-start.sh /usr/local/bin/
# Example notebooks, copied into ~/examples by the start hook (never
# overwriting a person's edited copy), and the versions earlier images shipped.
COPY images/notebook/examples /opt/playground/examples
COPY images/notebook/examples-shipped.sha256 /opt/playground/examples-shipped.sha256

# mlflow's CLI and marimo's own update check would try the internet.
ENV MARIMO_SKIP_UPDATE_CHECK=1 \
    DO_NOT_TRACK=1
