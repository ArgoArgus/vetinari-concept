# The widget server: the notebook image (pandas, DuckDB with offline
# extensions, database drivers, the helpers, Starlette and uvicorn via marimo)
# plus the server and the browser libraries it serves.
FROM playground-notebook

USER root
COPY vendor.py /tmp/vendor.py
RUN /opt/conda/bin/python /tmp/vendor.py /opt/widgets-vendor /opt/tools && chmod -R a+rX /opt/widgets-vendor /opt/tools \
    && rm /tmp/vendor.py
COPY playground_widgets_server /opt/widgets-server/playground_widgets_server
COPY web/build.sh web/tsconfig.json /opt/widgets-server/web/
COPY web/src /opt/widgets-server/web/src
# The front end (web/src, TypeScript) bundled into static/js, and the gallery's stylesheet (Tailwind;
# styles/app.css, which reads web/src for class names). Tilt's live update rebuilds both when their inputs change.
RUN ESBUILD=/opt/tools/esbuild bash /opt/widgets-server/web/build.sh \
    && /opt/tools/tailwindcss -i /opt/widgets-server/playground_widgets_server/styles/app.css \
      -o /opt/widgets-server/playground_widgets_server/static/build/app.css --minify \
    && chown -R ${NB_UID}:${NB_GID} /opt/widgets-server
USER ${NB_UID}

ENV PYTHONPATH=/opt/widgets-server
WORKDIR /opt/widgets-server
CMD ["python", "-m", "uvicorn", "playground_widgets_server.app:app", "--host", "0.0.0.0", "--port", "8080"]
