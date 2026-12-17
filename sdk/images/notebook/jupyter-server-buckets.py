
# --- Data Playground: buckets in JupyterLab (appended by the Dockerfile) -----
# jupyter-fs adds a sidebar panel per bucket: browse, upload (drag files in
# or use the upload button), download, rename and delete, as the person. The
# panels use the playground:// filesystem from playground_helpers, which
# fetches the person's own S3 keys from OpenBao: no key is in this config, and
# jupyter-fs sends resource definitions to the browser, so none must be.
# SeaweedFS enforces what each person may do (curated is read-only).
import os as _os

_user = _os.environ.get("JUPYTERHUB_USER")
if _user:
    c.ServerApp.contents_manager_class = "jupyterfs.metamanager.MetaManager"
    c.JupyterFs.allow_user_resources = False
    c.JupyterFs.surface_init_errors = True

    def _bucket(name, bucket, writable=True):
        return {"name": name, "url": f"playground://{bucket}", "type": "fsspec", "auth": "none",
                "defaultWritable": writable}

    c.JupyterFs.resources = [
        _bucket(f"Bucket user-{_user} (yours)", f"user-{_user}"),
        _bucket("Bucket team (shared)", "team"),
        _bucket("Bucket curated (read-only)", "curated", writable=False),
        # A folder per tenant (tenants/tenant_<id>/, made by sync-tenants): staff upload a tenant's files here,
        # and that tenant's widgets read them (tenant_file()).
        _bucket("Bucket tenants (a folder per tenant)", "tenants"),
    ]
    # Right-click a file in a bucket panel -> copy code that reads it.
    _duckdb = ("import duckdb\nfrom playground_helpers import s3_setup\n"
               "con = s3_setup(duckdb.connect())\n")
    c.JupyterFs.snippets = [
        {"label": "Read with pandas", "caption": "pd.read_csv", "pattern": r"\.csv$",
         "template": 'import pandas as pd\ndf = pd.read_csv("{{full_url}}")\ndf.head()'},
        {"label": "Read with pandas", "caption": "pd.read_csv, tab-separated", "pattern": r"\.(tsv|tab)$",
         "template": 'import pandas as pd\ndf = pd.read_csv("{{full_url}}", sep="\\t")\ndf.head()'},
        {"label": "Read with pandas", "caption": "pd.read_excel (first sheet; sheet_name= for others)",
         "pattern": r"\.xlsx?$",
         "template": 'import pandas as pd\ndf = pd.read_excel("{{full_url}}")\ndf.head()'},
        {"label": "Read with pandas", "caption": "pd.read_parquet", "pattern": r"\.parquet$",
         "template": 'import pandas as pd\ndf = pd.read_parquet("{{full_url}}")\ndf.head()'},
        {"label": "Query with DuckDB", "caption": "SQL straight on the file",
         "pattern": r"\.(csv|tsv|parquet|json|jsonl)$",
         "template": _duckdb + "con.sql(\"SELECT * FROM 's3://{{resource}}/{{path}}' LIMIT 10\")"},
        {"label": "Query with DuckDB", "caption": "read_xlsx (excel extension)", "pattern": r"\.xlsx$",
         "template": _duckdb + "con.sql(\"SELECT * FROM read_xlsx('s3://{{resource}}/{{path}}') LIMIT 10\")"},
        {"label": "Copy S3 path", "caption": "s3://bucket/key, for DuckDB or s3_storage_options()",
         "pattern": r".", "template": "s3://{{resource}}/{{path}}"},
    ]
