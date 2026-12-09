"""What tenant-safe widgets are scoped by: the team's scope kinds and tile rules.

Nothing is declared yet. Tenants (customers we show widgets to) get grants in
the sandbox schema `entitlements`: tenant, dimension, value. The dimensions are
ours to choose. Declare here how a widget's inputs map to them:

    from playground_helpers.widgets import query, scope_kind, tile_scope

    # Direct: Param(str, scope="region") must be one of the tenant's "region" grants.
    region = scope_kind("region")

    # Resolved: Param("uuid", scope="site") is looked up, and each of its
    # dimension values must be granted (first column the id, then one column
    # per dimension).
    site = scope_kind("site", params=["site_id"], resolve=lambda ids: query(
        "curated", "select id::text, region from sites where id = any(%(ids)s::uuid[])", ids=ids))

    # Map tiles for tenants: what a tenant's map may ask a registered tile server.
    sites_tiles = tile_scope("tiles", "sites", params=["kind"], force={"region": "region"})

See README.md ("Tenants") and the widget docs for the whole mechanism.
"""
