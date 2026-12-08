"""Move one local-path volume from one k3d node to another, keeping its data.

    uv run --project platform/tools/check python platform/tools/move-volume.py <namespace> <claim> [--to NODE]

Used once to fold the playground's agent node into the server (2026-11-19). For one claim:
1. stop what uses it (a Deployment scaled to 0, or a CNPG cluster hibernated) and wait until no pod uses it;
2. copy its folder between the node containers (tar, owners and permissions kept) and compare every entry's
   name, owner and mode, and every file's size and SHA-256;
3. recreate its PersistentVolume, which can't change node in place: same name, path and claim, pinned to the new
   node (the volume must keep its data on delete: persistentVolumeReclaimPolicy Retain, checked first);
4. wait until the claim is bound again, start the workload again and wait until it runs on the new node.
The old folder stays on the old node until that node is deleted.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time

STORAGE = "/var/lib/rancher/k3s/storage"
CTX = ["--context", "k3d-playground"]
STOPPED = "playground/move-volume-stopped"


def kubectl(*args: str, input: str | None = None, check: bool = True) -> str:
    p = subprocess.run(["kubectl", *CTX, *args], input=input, capture_output=True, text=True)
    if check and p.returncode != 0:
        sys.exit(f"kubectl {' '.join(args[:4])}: {p.stderr.strip()}")
    return p.stdout


def get(*args: str) -> dict:
    return json.loads(kubectl("get", *args, "-o", "json"))


def users(ns: str, claim: str) -> list[dict]:
    return [p for p in get("-n", ns, "pods")["items"]
            if any(v.get("persistentVolumeClaim", {}).get("claimName") == claim for v in p["spec"].get("volumes", []))]


def wait(what: str, fn, timeout: int = 300) -> None:
    end = time.time() + timeout
    while time.time() < end:
        if fn():
            print(f"  {what}")
            return
        time.sleep(3)
    sys.exit(f"timed out waiting: {what}")


def listing(node: str, folder: str) -> list[str]:
    out = subprocess.run(["docker", "exec", f"k3d-playground-{node}", "sh", "-c",
                          # folders: name, owner, mode (a folder's own size depends on its history);
                          # files: also size and SHA-256 (the workload is stopped, so nothing changes meanwhile)
                          f"cd {STORAGE}/{folder} && {{ find . -type d -printf '%p d %U:%G %m\\n'; "
                          f"find . ! -type d -printf '%p %y %U:%G %m %s ' -exec sh -c 'sha256sum < \"$1\" | cut -c1-64' _ {{}} \\; ; }} | sort"],
                         capture_output=True, text=True, check=True).stdout
    return out.splitlines()


def main() -> None:
    a = argparse.ArgumentParser()
    a.add_argument("namespace")
    a.add_argument("claim")
    a.add_argument("--to", default="k3d-playground-server-0")
    args = a.parse_args()
    ns, claim, to = args.namespace, args.claim, args.to

    pvc = get("-n", ns, "pvc", claim)
    pv = get("pv", pvc["spec"]["volumeName"])
    name = pv["metadata"]["name"]
    terms = pv["spec"]["nodeAffinity"]["required"]["nodeSelectorTerms"]
    frm = terms[0]["matchExpressions"][0]["values"][0]
    path = pv["spec"]["local"]["path"] if "local" in pv["spec"] else pv["spec"]["hostPath"]["path"]
    folder = path.removeprefix(STORAGE + "/")
    print(f"{ns}/{claim}: {name} on {frm}, {path}")
    if frm == to:
        print("  already there")
        return
    if pv["spec"]["persistentVolumeReclaimPolicy"] != "Retain":
        sys.exit("  the volume would delete its data with its object: set persistentVolumeReclaimPolicy to Retain first")

    # 1. stop its users
    owners = []
    for p in users(ns, claim):
        ref = p["metadata"].get("ownerReferences", [{}])[0]
        if ref.get("kind") == "ReplicaSet":
            rs = get("-n", ns, "rs", ref["name"])
            owners.append(("deployment", rs["metadata"]["ownerReferences"][0]["name"]))
        elif ref.get("kind") == "Cluster":                   # CloudNativePG
            owners.append(("cnpg", ref["name"]))
        else:
            sys.exit(f"  don't know how to stop {p['metadata']['name']} ({ref.get('kind')})")
    owners = sorted(set(owners))
    replicas = {}
    for kind, n in owners:
        if kind == "deployment":
            replicas[n] = get("-n", ns, "deployment", n)["spec"].get("replicas", 1)
    # What this run stops is noted on the claim, so a re-run (after a failed copy) still starts it again.
    noted = pvc["metadata"].get("annotations", {}).get(STOPPED)
    if noted and not owners:
        state = json.loads(noted)
        owners, replicas = [tuple(o) for o in state["owners"]], state["replicas"]
        print(f"  stopped by an earlier run: {owners}")
    else:
        kubectl("-n", ns, "annotate", "pvc", claim, "--overwrite",
                f"{STOPPED}={json.dumps({'owners': owners, 'replicas': replicas})}")
    for kind, n in owners:
        if kind == "deployment":
            kubectl("-n", ns, "scale", "deployment", n, "--replicas=0")
        else:
            kubectl("-n", ns, "annotate", "cluster.postgresql.cnpg.io", n, "cnpg.io/hibernation=on", "--overwrite")
        print(f"  stopping {kind} {n}")
    wait("no pod uses it", lambda: not users(ns, claim))

    # 2. copy and compare
    copy = (f"docker exec k3d-playground-{frm.removeprefix('k3d-playground-')} tar -C {STORAGE} -cf - {folder} | "
            f"docker exec -i k3d-playground-{to.removeprefix('k3d-playground-')} tar -C {STORAGE} --numeric-owner -xpf -")
    subprocess.run(["bash", "-o", "pipefail", "-c", copy], check=True)
    src = listing(frm.removeprefix("k3d-playground-"), folder)
    dst = listing(to.removeprefix("k3d-playground-"), folder)
    if src != dst:
        sys.exit(f"  the copy differs ({len(src)} vs {len(dst)} entries); the workload stays stopped, nothing else changed")
    print(f"  copied: {len(src)} files and folders, identical names, owners, modes, sizes and checksums")

    # 3. recreate the PersistentVolume on the new node
    new = {"apiVersion": "v1", "kind": "PersistentVolume",
           "metadata": {"name": name, "labels": pv["metadata"].get("labels", {}),
                        "annotations": pv["metadata"].get("annotations", {})},
           "spec": pv["spec"]}
    for t in new["spec"]["nodeAffinity"]["required"]["nodeSelectorTerms"]:
        for e in t["matchExpressions"]:
            if e["key"] == "kubernetes.io/hostname":
                e["values"] = [to]
    kubectl("delete", "pv", name, "--wait=false")
    kubectl("patch", "pv", name, "--type=merge", "-p", '{"metadata":{"finalizers":null}}', check=False)
    wait("old volume object gone", lambda: kubectl("get", "pv", name, check=False) == "")
    kubectl("create", "-f", "-", input=json.dumps(new))
    kubectl("-n", ns, "annotate", "pvc", claim, f"volume.kubernetes.io/selected-node={to}", "--overwrite")
    wait("claim bound again", lambda: get("-n", ns, "pvc", claim)["status"].get("phase") == "Bound")

    # 4. start again
    for kind, n in owners:
        if kind == "deployment":
            kubectl("-n", ns, "scale", "deployment", n, f"--replicas={replicas[n]}")
        else:
            kubectl("-n", ns, "annotate", "cluster.postgresql.cnpg.io", n, "cnpg.io/hibernation-")
    def running() -> bool:
        ps = users(ns, claim)
        return bool(ps) and all(p["spec"].get("nodeName") == to and p["status"].get("phase") == "Running"
                                and all(c.get("ready") for c in p["status"].get("containerStatuses", [])) for p in ps)
    wait(f"running again on {to}", running, timeout=600)
    kubectl("-n", ns, "annotate", "pvc", claim, f"{STOPPED}-")


if __name__ == "__main__":
    main()
