"""Curated parquet files that maps draw as vector tiles: the team's dataset(...)s.

Nothing is registered yet. A pipeline writes the file under s3://curated/;
register it here, and a widget draws every row with
Map(overlays=[Tiles("curated", "<name>", ...)]):

    from playground_helpers.widgets import dataset

    stations = dataset("stations", "stations/stations.parquet", id="station_id", lat="lat", lon="lon",
                       properties=["name", "kind", "region"], filters=["kind", "region"],
                       tenant_scope={"region": "region"})    # optional: tenant embeds see their regions only

See playground_helpers.widgets.dataset for every option.
"""
