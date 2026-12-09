# Apps

Each marimo notebook here (`<name>.py`) is an app at
`https://apps.<domain>/<name>/`, live within about 15 seconds of a merge to
`main`, for everyone signed in to the playground.

Start one with Claude Code (the `build-app` skill) or
`copier copy /opt/playground/templates/marimo-app ~/projects`, and test it
the way the app server runs it before opening a pull request:

```python
from playground_helpers import check
check("~/projects/apps/<name>.py")
```

Apps read the registered sources and stores (read-only), `curated` and
`team`, as the app server's identity: not your own schema or bucket. See
`../CLAUDE.md` for what each kind of code may read and write.
