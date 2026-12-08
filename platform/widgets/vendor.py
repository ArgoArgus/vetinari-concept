"""Download the browser libraries the widget server serves, at image build
time (pods have no internet). Each npm tarball is checked against its
registry integrity hash before anything is extracted.

Usage: python vendor.py <dest>    (versions recorded in platform/versions.yaml)
"""

import base64
import hashlib
import io
import sys
import tarfile
import urllib.request
from pathlib import Path

PACKAGES = {
    # name: (version, sha512 integrity, files to keep from package/)
    "echarts": ("6.1.0",
                "q0yaFPggC9FUdsWH4blavRWFmxdrIodbkoKNAjJudAI6CA9gNPxHtV2RcZNEepZVlk4yvBYkOkbk6HIVpIyHZA==",
                ["dist/echarts.esm.min.mjs", "LICENSE", "NOTICE"]),
    "maplibre-gl": ("6.16.0",
                    "gApO66EMtoDZuio680RUBvskR7ahFd/NNhLN4tBAs+Y7FeT4gQV8zVFgYVMRmFxQznOEzecW19w6xOd9XjZjiA==",
                    ["dist/maplibre-gl.mjs", "dist/maplibre-gl-worker.mjs", "dist/maplibre-gl.css",
                     "LICENSE.txt"]),
    # H3 cell outlines for maps that draw hexagons (Tiles(kind="hexagons")); loaded only by those maps.
    "h3-js": ("4.5.0",
              "uKmdPc+DuarnR+XqZxEuWOMw7KzzKROrx3MLeJpFnMOs78S9M5eZ+X5RieS9UcSFQqbeXzbfWuX/W9Pyajinqw==",
              ["dist/browser/h3-js.es.js", "LICENSE", "NOTICE"]),
    # The embed demo's React page (no build step: the UMD files).
    "react": ("18.3.1",
              "wS+hAgJShR0KhEvPJArfuPVN1+Hz1t0Y6n5jLrGQbkb4urgPE/0Rve+1kMB1v/oWgHgm4WIcV+i7F2pTVj+2iQ==",
              ["umd/react.production.min.js", "LICENSE"]),
    "react-dom": ("18.3.1",
                  "5m4nQKp+rZRb09LNH59GM4BxTh9251/ylbKIbpe7TpGxfJ+9kv6BLkLBXIjjspbgbnIBNqlI23tRnTWT0snUIw==",
                  ["umd/react-dom.production.min.js", "LICENSE"]),
}


def main(dest: Path) -> None:
    for name, (version, integrity, files) in PACKAGES.items():
        url = f"https://registry.npmjs.org/{name}/-/{name}-{version}.tgz"
        data = urllib.request.urlopen(url, timeout=120).read()
        got = base64.b64encode(hashlib.sha512(data).digest()).decode()
        if got != integrity:
            sys.exit(f"{name}@{version}: integrity mismatch ({got})")
        out = dest / f"{name}-{version}"
        out.mkdir(parents=True, exist_ok=True)
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:
            for f in files:
                member = tar.extractfile(f"package/{f}")
                if member is None:
                    sys.exit(f"{name}@{version}: no {f}")
                (out / Path(f).name).write_bytes(member.read())
        print(f"{name}@{version}: {', '.join(Path(f).name for f in files)}")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
