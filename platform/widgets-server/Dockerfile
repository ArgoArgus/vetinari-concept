# The widget server: the notebook image (pandas, DuckDB with offline
# extensions, database drivers, the helpers, Starlette and uvicorn via marimo)
# plus the server and the browser libraries it serves.
FROM playground-notebook

USER root
COPY vendor.py /tmp/vendor.py
RUN /opt/conda/bin/python /tmp/vendor.py /opt/widgets-vendor && chmod -R a+rX /opt/widgets-vendor && rm /tmp/vendor.py
COPY playground_widgets_server /opt/widgets-server/playground_widgets_server
RUN chown -R ${NB_UID}:${NB_GID} /opt/widgets-server
USER ${NB_UID}

ENV PYTHONPATH=/opt/widgets-server
WORKDIR /opt/widgets-server
CMD ["python", "-m", "uvicorn", "playground_widgets_server.app:app", "--host", "0.0.0.0", "--port", "8080"]
