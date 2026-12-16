-- Sandbox bootstrap. Idempotent; run as the postgres superuser by bootstrap.sh
-- on every Tilt start. Per-user roles and schemas come from `playgroundctl`.
\set ON_ERROR_STOP on

CREATE EXTENSION IF NOT EXISTS vector;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;

-- Roles. Login roles get their passwords from OpenBao static roles, so
-- openbao_admin holds ADMIN OPTION on them (without being able to use them).
DO $$
DECLARE r record;
BEGIN
  FOR r IN SELECT * FROM (VALUES
      ('openbao_admin', 'LOGIN CREATEROLE'),
      ('team_writer',   'NOLOGIN'),
      ('team_reader',   'NOLOGIN'),
      ('pipelines',     'LOGIN'),
      ('apps_reader',   'LOGIN'),
      ('widgets_reader', 'LOGIN'),
      ('dashboards_writer', 'LOGIN'),
      ('curated_reader', 'NOLOGIN'),
      ('app_view',      'NOLOGIN'),
      ('dagster',       'LOGIN')) AS t(name, opts)
  LOOP
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r.name) THEN
      EXECUTE format('CREATE ROLE %I %s', r.name, r.opts);
    END IF;
  END LOOP;
END $$;

GRANT team_reader TO team_writer;
GRANT team_reader TO apps_reader;
GRANT pipelines   TO openbao_admin WITH ADMIN OPTION, INHERIT FALSE, SET FALSE;
GRANT apps_reader TO openbao_admin WITH ADMIN OPTION, INHERIT FALSE, SET FALSE;
GRANT widgets_reader TO openbao_admin WITH ADMIN OPTION, INHERIT FALSE, SET FALSE;
GRANT dashboards_writer TO openbao_admin WITH ADMIN OPTION, INHERIT FALSE, SET FALSE;
-- curated_reader holds nothing but what PUBLIC has (curated), so a person can
-- `SET ROLE curated_reader` to see the sandbox as the widget server does.
GRANT curated_reader TO team_writer;
-- app_view holds what apps read (team through team_reader, and curated, which PUBLIC has); the app server's
-- login gets it from there, so grant app access to app_view, not apps_reader. A person can
-- `SET ROLE app_view` to see the sandbox as an app does (playground_helpers.run_as_app).
GRANT team_reader TO app_view;
GRANT app_view TO apps_reader;
GRANT app_view TO team_writer;
GRANT dagster     TO openbao_admin WITH ADMIN OPTION, INHERIT FALSE, SET FALSE;

-- curated: written by pipelines, readable by everyone.
CREATE SCHEMA IF NOT EXISTS curated AUTHORIZATION pipelines;
GRANT USAGE ON SCHEMA curated TO PUBLIC;
ALTER DEFAULT PRIVILEGES FOR ROLE pipelines IN SCHEMA curated GRANT SELECT ON TABLES TO PUBLIC;

-- team: shared work. Write with `SET ROLE team_writer`; team_reader can read.
CREATE SCHEMA IF NOT EXISTS team AUTHORIZATION team_writer;
GRANT USAGE ON SCHEMA team TO team_reader;
ALTER DEFAULT PRIVILEGES FOR ROLE team_writer IN SCHEMA team GRANT SELECT ON TABLES TO team_reader;

-- entitlements: the tenancy contract. Who (a tenant) may see what (grants):
-- the platform makes the tables and enforces them, and assumes nothing about
-- their content. The team fills them, usually with a pipeline asset from
-- wherever customers' subscriptions are kept: pipelines owns the schema, so a
-- change of grants is reviewed like any asset. A dimension is any name the team chooses; `widget`,
-- `dataset` and `column` are reserved (see the SDK's playground_helpers.widgets
-- _scope module and projects/widgets/README.md). Not PUBLIC like curated:
-- tenants are customers. The widget server reads it to scope tenant renders;
-- people (team_writer, which every person's login holds) read it to test
-- widgets as a tenant. Not team_reader: apps hold that one, and apps don't
-- see tenants.
CREATE SCHEMA IF NOT EXISTS entitlements AUTHORIZATION pipelines;
CREATE TABLE IF NOT EXISTS entitlements.tenants (
  tenant_id   text PRIMARY KEY,                   -- what tokens carry, e.g. "acme" or "<provider>:<their id>"
  name        text NOT NULL,
  provider    text NOT NULL DEFAULT 'manual',     -- where it comes from (shown, not interpreted)
  external_id text,                               -- its id there
  active      boolean NOT NULL DEFAULT true,
  starts      date,                               -- valid from (NULL: always)
  ends        date,                               -- valid to, inclusive (NULL: open-ended)
  version     text NOT NULL DEFAULT '',           -- change it when the grants change (it keys caches)
  synced_at   timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS entitlements.grants (
  tenant_id   text NOT NULL REFERENCES entitlements.tenants ON DELETE CASCADE,
  dimension   text NOT NULL,                      -- the team's name ("region"), or widget / dataset / column
  value       text NOT NULL,                      -- a value of it; '*' grants every value
  PRIMARY KEY (tenant_id, dimension, value)
);
CREATE TABLE IF NOT EXISTS entitlements.governed_columns (
  column_name text PRIMARY KEY                    -- tenants see it only with a `column` grant for it
);
ALTER TABLE entitlements.tenants OWNER TO pipelines;
ALTER TABLE entitlements.grants OWNER TO pipelines;
ALTER TABLE entitlements.governed_columns OWNER TO pipelines;
REVOKE ALL ON SCHEMA entitlements FROM PUBLIC, team_reader;
GRANT USAGE ON SCHEMA entitlements TO widgets_reader, team_writer;
ALTER DEFAULT PRIVILEGES FOR ROLE pipelines IN SCHEMA entitlements REVOKE SELECT ON TABLES FROM team_reader;
ALTER DEFAULT PRIVILEGES FOR ROLE pipelines IN SCHEMA entitlements GRANT SELECT ON TABLES TO widgets_reader, team_writer;
REVOKE ALL ON ALL TABLES IN SCHEMA entitlements FROM team_reader;
GRANT SELECT ON ALL TABLES IN SCHEMA entitlements TO widgets_reader, team_writer;

-- Data curated for one tenant lives in that tenant's own schema
-- (tenant_<id>, e.g. tenant_acme), readable only by that
-- tenant's group role of the same name and by people (team_writer); Postgres,
-- not widget code, keeps tenants apart. entitlements.ensure_tenant(id) makes
-- the role and schema; pipelines call it, then write the tenant's tables there.
-- The widget server's login (widgets_reader) holds every tenant role without
-- inheriting it: it reads a tenant's schema only after SET ROLE to that
-- tenant, which the SDK does for that tenant's renders.
DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'tenant_admin') THEN
    CREATE ROLE tenant_admin NOLOGIN CREATEROLE;
  END IF;
END $$;
GRANT pipelines TO tenant_admin;                 -- to make schemas pipelines owns, and set their defaults
GRANT CREATE ON DATABASE sandbox TO tenant_admin;

CREATE OR REPLACE FUNCTION entitlements.tenant_name(tenant_id text) RETURNS text
  LANGUAGE sql IMMUTABLE STRICT
  AS $$ SELECT left('tenant_' || lower(regexp_replace(tenant_id, '[^A-Za-z0-9]+', '_', 'g')), 63) $$;
GRANT EXECUTE ON FUNCTION entitlements.tenant_name(text) TO PUBLIC;

CREATE OR REPLACE FUNCTION entitlements.ensure_tenant(tenant_id text) RETURNS text
  LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog
  AS $$
DECLARE n text := entitlements.tenant_name(tenant_id);
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = n) THEN
    EXECUTE format('CREATE ROLE %I NOLOGIN', n);
  END IF;
  EXECUTE format('GRANT %I TO widgets_reader WITH INHERIT FALSE, SET TRUE', n);
  EXECUTE format('CREATE SCHEMA IF NOT EXISTS %I AUTHORIZATION pipelines', n);
  EXECUTE format('REVOKE ALL ON SCHEMA %I FROM PUBLIC', n);
  EXECUTE format('GRANT USAGE ON SCHEMA %I TO %I, team_writer', n, n);
  EXECUTE format('ALTER DEFAULT PRIVILEGES FOR ROLE pipelines IN SCHEMA %I GRANT SELECT ON TABLES TO %I, team_writer', n, n);
  EXECUTE format('GRANT SELECT ON ALL TABLES IN SCHEMA %I TO %I, team_writer', n, n);
  RETURN n;
END $$;
ALTER FUNCTION entitlements.ensure_tenant(text) OWNER TO tenant_admin;
REVOKE ALL ON FUNCTION entitlements.ensure_tenant(text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION entitlements.ensure_tenant(text) TO pipelines;

-- dashboards: layouts of widgets that apps embed (docs/dashboards-plan.md). Staff
-- publish versions: playgroundctl (as postgres) and the gallery's builder (the
-- widget server's own writer login, dashboards_writer: these tables only, never
-- DELETE). The widget server reads them as widgets_reader. Nothing is
-- hard-deleted: dashboards are archived, assignments removed with a date.
CREATE SCHEMA IF NOT EXISTS dashboards;
CREATE TABLE IF NOT EXISTS dashboards.dashboards (
  name        text PRIMARY KEY CHECK (name ~ '^[a-z][a-z0-9-]{1,62}$'),
  title       text NOT NULL,
  created_by  text NOT NULL,
  created_at  timestamptz NOT NULL DEFAULT now(),
  archived_at timestamptz
);
CREATE TABLE IF NOT EXISTS dashboards.versions (
  dashboard  text NOT NULL REFERENCES dashboards.dashboards,
  version    int  NOT NULL CHECK (version > 0),
  status     text NOT NULL CHECK (status IN ('draft', 'published', 'discarded')),
  layout     jsonb NOT NULL,
  note       text,
  created_by text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (dashboard, version)
);
-- A draft set aside (the builder's Discard, or publishing an earlier version over it): kept, and History can
-- bring it back as the draft. (Tables made before 'discarded' get the wider check here.)
ALTER TABLE dashboards.versions DROP CONSTRAINT IF EXISTS versions_status_check;
ALTER TABLE dashboards.versions ADD CONSTRAINT versions_status_check
  CHECK (status IN ('draft', 'published', 'discarded'));
CREATE TABLE IF NOT EXISTS dashboards.assignments (
  id         bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  dashboard  text NOT NULL REFERENCES dashboards.dashboards,
  rule       jsonb NOT NULL,
  note       text,
  created_by text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  removed_by text,
  removed_at timestamptz
);
REVOKE ALL ON SCHEMA dashboards FROM PUBLIC;
GRANT USAGE ON SCHEMA dashboards TO widgets_reader;
GRANT SELECT ON ALL TABLES IN SCHEMA dashboards TO widgets_reader;
GRANT USAGE ON SCHEMA dashboards TO dashboards_writer;
GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA dashboards TO dashboards_writer;
GRANT USAGE ON ALL SEQUENCES IN SCHEMA dashboards TO dashboards_writer;
ALTER ROLE dashboards_writer SET search_path = dashboards;

ALTER ROLE pipelines   SET search_path = curated, public;
ALTER ROLE apps_reader SET search_path = curated, team, public;
-- widgets_reader: curated only (no team: work in progress stays out of embeds).
ALTER ROLE widgets_reader SET search_path = curated, public;

-- Dagster's own database (run storage, schedules), owned by its own role.
SELECT 'CREATE DATABASE dagster OWNER dagster'
WHERE NOT EXISTS (SELECT 1 FROM pg_database WHERE datname = 'dagster') \gexec
REVOKE ALL ON DATABASE dagster FROM PUBLIC;
