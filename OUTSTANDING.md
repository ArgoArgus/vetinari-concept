# Outstanding

What is still open, as of 15 December 2026. Take items off as they are
done; `README.md` and `DEMO.md` describe what exists.

## 1. The first install (to do together)

Nothing since the move to Helm charts in one namespace (`vetinari`) has run
on a cluster. What passes offline: `task validate` (chart lint and render for
both targets, schemas, Tiltfile, Helmsman file, shellcheck, Python compile),
`task test` (158 unit tests), the templates render, `marimo check` on the
walkthrough, and the bootstrap SQL parses with Postgres's own parser.

- [ ] Install k3d and bring the playground up locally (`task up` the first
      time only; `task start` / `task stop` after that).
- [ ] Run `task check` and fix what fails. Never run so far: milestones m5 to
      m11, the projects workflow and `task skill-eval`.
- [ ] Check the assumptions most likely to be wrong:
  - the sandbox bootstrap runs, with the `entitlements` contract
    (`tenants`, `grants`, `governed_columns`, owned by `pipelines`);
  - Dagster accepts an asset selection on its built-in asset job
    (`__ASSET_JOB`; m6 and the workflow check materialise through it);
  - the browser check serves its host page at a fake origin with
    Playwright's `page.route`, so requests carry the `Origin` header the API
    needs;
  - `add-embed --secret-to vetinari/<name>` writes the keys `embed-key` and
    `embed-secret` that the tenant check (m11) reads;
  - OpenBao keeps its data across restarts (static seal, pebbledb), and
    External Secrets, Gitea Actions with rootless BuildKit, the CoreDNS
    override and the wildcard Ingress work as rendered.
- [ ] Deploy to the shared dev cluster with Helmsman (`task dev:…`; settings
      in `.envrc.local` only).

## 2. Content on the clean base

- [ ] The optional demo set: a step that seeds example data, pipelines, apps,
      widgets and tenants. The old demo material is at the git tag
      `demo-set-source` (local only, not pushed).
- [ ] Examples to build on real data: a dlt load, GeoParquet in `curated` with
      an app map on it, `llm_embed` with pgvector in a pipeline, a per-source
      run limit in Dagster, and an end-to-end check of a MySQL source
      (`add-source --kind mysql` is unit-tested only).

## 3. Tenancy

- [ ] A version row in the `entitlements` contract, and a test that the
      bootstrap, the widget server and `playgroundctl` agree on it.
- [ ] Production hardening (see DEMO.md, "Tenants and entitlements"): tenant
      renders in an isolated runner with a login per tenant, and source logins
      scoped to what tenants may see.

## 4. Open from the friction review

Developers and widget authors:
- [ ] A contract for widget names and parameters: explicit `name=`, aliases
      and deprecations, a pull-request check against `main`, a versioned
      `embed/v1.js`.
- [ ] Gallery snippets built from the key and every parameter (tenant keys
      need a token URL).
- [ ] Previews of unmerged widgets in embeds (`ref` for dev-origin keys), or
      document the limit.
- [ ] A public read-only widget catalogue with a schema per widget, and
      documented event payloads.

Data engineers:
- [ ] Deploy feedback on the pull request (a required Dagster definitions
      check, commit statuses after the merge, the deployed commit in Dagster,
      a "what's running" summary); Gitea Actions is the groundwork.
- [ ] One package list for the notebook and pipeline images (or a check that
      compares them).
- [ ] New assets materialised after a merge (an automation condition in the
      template, or CI launching them).
- [ ] A clear message when the 12-hour OpenBao token expires (git asks for a
      username today).
- [ ] The notebook start hook updating `~/projects` on its own
      (`update_projects()` does it on request).
- [ ] A read-only view of the app server's log for app authors.
- [ ] The skills confirm intent with the requester before building, and
      every pull request states what was asked, the choices made and how to
      check it.
- [ ] Gitea tokens with `write:issue`, so people, agents and a check bot can
      comment on pull requests (`ensure_token` in `playgroundctl`).
- [ ] Uploads over 15 MB through JupyterLab's bucket panels are cut to the
      last 1 MB (jupyter-fs ignores chunks): block or warn, and report it
      upstream. The files page handles large uploads.

Maintainers:
- [ ] Guidance repeated across README, DEMO, the projects guide, skills,
      marimo's guide and the docs: one source, or a test that every name in
      doc snippets exists.
- [ ] A static check that `platform/versions.yaml` matches requirements,
      Dockerfiles and chart flags.
- [ ] An upgrade checklist for marimo (`patch-marimo.sh`).
- [ ] The model name in one setting (it is written in many places).
- [ ] Each widget block declares its type and hooks, with a test that every
      block has a renderer in `embed.js`.
- [ ] Tests for the registry and for `embed.js` itself.
- [ ] A drift line for `projects/` against Gitea in `task check`.
- [ ] A `MAINTAINERS.md`: the two-repository model, the change checklists,
      how to test, live mount versus image.
- [ ] `playgroundctl add-embed --key` and the onboarding password are marked
      DEMO-ONLY: remove them for production.

## 5. Decisions on hold

- [ ] The rename to Vetinari: what people see, then code names
      (`playground_helpers` with an alias, `playgroundctl`, `PLAYGROUND_*`),
      then names that hold state (hosts, realm, OpenBao paths, Gitea, the
      cluster), best at the deployable build. A branding check before the
      name reaches customer-facing pages.
- [ ] The deployable layout: images built from a mono repository with
      versioned packages, deployment in a separate Kubernetes repository with
      Helmsman and sops; and which identity provider production uses.
