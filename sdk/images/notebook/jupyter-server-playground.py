
# --- Data Playground (appended by sdk/images/notebook/Dockerfile) -----------
# marimo inside JupyterLab: run it from this environment. The extension's
# default, a uv sandbox per notebook, downloads packages, and pods have no
# internet.
c.MarimoProxyConfig.sandbox = None
c.MarimoProxyConfig.skip_update_check = True
# marimo's MCP endpoint for agents (see /usr/local/bin/marimo-mcp), and reload
# the editor when a notebook's file changes on disk (an agent edited it).
c.MarimoProxyConfig.marimo_path = "/usr/local/bin/marimo-mcp"
c.MarimoProxyConfig.watch = True
