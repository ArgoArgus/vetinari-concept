"""Download the browser libraries the widget server serves, at image build
time (pods have no internet). Each npm tarball is checked against its
registry integrity hash before anything is extracted.

Usage: python vendor.py <dest> [<tools>]    (versions recorded in platform/versions.yaml)
       python vendor.py --tools <tools>     the build tools only (deploy/page-css.sh, on a workstation)

<tools> gets the build tools (not served): Tailwind's standalone CLI, which builds the gallery's stylesheet
(styles/app.css), and esbuild, which bundles the front end (web/build.sh), in the image and in Tilt's live
update. Tailwind is checked against its release's SHA-256, esbuild against its npm registry integrity hash.
"""

import base64
import hashlib
import io
import os
import platform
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
}


TOOLS = {
    # name: (version, {machine: (release file, sha256)})
    "tailwindcss": ("4.3.0", {
        "x86_64": ("tailwindcss-linux-x64", "73f0e5459054e5cfaa8ab6f3b940f3fbe0f13cc7fd83bc24e7c655033c203400"),
        "aarch64": ("tailwindcss-linux-arm64", "8f48dcb72be3b351c10563c5329b4638ba8516820dc3b3a1609625a166e87cbd"),
    }),
}


NPM_TOOLS = {
    # name: (version, {machine: (npm package, sha512 integrity)}, the binary inside package/)
    "esbuild": ("0.28.2", {
        "x86_64": ("@esbuild/linux-x64",
                   "4xTZr1FUmSoQW4XIWmit3tzQrUTZM+N3P0XV8xROKYF50XfI7xeO90+1bZvNwxIufQ9hDQVRJH5YhgPVF8A/HQ=="),
        "aarch64": ("@esbuild/linux-arm64",
                    "pW4AC0P3it8c7do9MVM4p51FzHzdM/TZrerurgRcHJ2WTa1VQ1CIq18xncfpBJw4ojkiZZrKW2yIBWBP92j6Ug=="),
    }, "bin/esbuild"),
}


def tools(dest: Path) -> None:
    dest.mkdir(parents=True, exist_ok=True)
    for name, (version, builds, inside) in NPM_TOOLS.items():
        machine = platform.machine()
        if machine not in builds:
            sys.exit(f"{name}@{version}: no build for {machine}")
        package, integrity = builds[machine]
        url = f"https://registry.npmjs.org/{package}/-/{package.split('/')[-1]}-{version}.tgz"
        data = urllib.request.urlopen(url, timeout=300).read()
        if base64.b64encode(hashlib.sha512(data).digest()).decode() != integrity:
            sys.exit(f"{name}@{version}: integrity mismatch")
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:
            member = tar.extractfile(f"package/{inside}")
            if member is None:
                sys.exit(f"{name}@{version}: no {inside}")
            out = dest / name
            out.write_bytes(member.read())
        os.chmod(out, 0o755)
        print(f"{name}@{version}: {package}")
    for name, (version, builds) in TOOLS.items():
        machine = platform.machine()
        if machine not in builds:
            sys.exit(f"{name}@{version}: no build for {machine}")
        file, sha = builds[machine]
        url = f"https://github.com/tailwindlabs/tailwindcss/releases/download/v{version}/{file}"
        data = urllib.request.urlopen(url, timeout=300).read()
        if hashlib.sha256(data).hexdigest() != sha:
            sys.exit(f"{name}@{version}: sha256 mismatch")
        out = dest / name
        out.write_bytes(data)
        os.chmod(out, 0o755)
        print(f"{name}@{version}: {file}")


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
    if sys.argv[1] == "--tools":
        tools(Path(sys.argv[2]))
        sys.exit(0)
    main(Path(sys.argv[1]))
    if len(sys.argv) > 2:
        tools(Path(sys.argv[2]))
