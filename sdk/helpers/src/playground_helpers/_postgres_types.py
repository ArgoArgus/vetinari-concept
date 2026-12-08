"""Postgres extension column types for SQLAlchemy, registered when playground_helpers is imported.

The sources and the sandbox use PostGIS (geometry, geography, raster) and pgvector (vector, halfvec,
sparsevec). SQLAlchemy doesn't know these types by itself: reading a table's structure (marimo's data
sources panel, the AI's table lookup, sa.inspect) warns "Did not recognize type" and leaves the type
unknown. GeoAlchemy2 and pgvector register the types when imported, so they are imported here; in an
environment without them (pipelines) nothing changes.

regnamespace (a Postgres system type, a schema reference) has no SQLAlchemy type; only its warning is
hidden.
"""

import warnings

try:
    import geoalchemy2  # noqa: F401
except ImportError:
    pass

try:
    import pgvector.sqlalchemy  # noqa: F401
except ImportError:
    pass

try:
    from sqlalchemy.exc import SAWarning
except ImportError:
    pass
else:
    warnings.filterwarnings("ignore", message=r"Did not recognize type 'regnamespace'", category=SAWarning)
