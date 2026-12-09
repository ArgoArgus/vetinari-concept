"""Addresses inside the cluster. Every value can be overridden by environment
variable; the defaults match the demo's services."""

from __future__ import annotations

import os
from pathlib import Path


def env(name: str, default: str) -> str:
    return os.environ.get(name) or default


def domain() -> str:
    """The playground's web domain: every UI is https://<name>.<domain>."""
    return env("PLAYGROUND_DOMAIN", "playground.localhost")


def bao_addr() -> str:
    return env("BAO_ADDR", "http://openbao.vetinari.svc:8200").rstrip("/")


def gateway_uri() -> str:
    # The gateway's base URL (llm.py adds /gateway/mlflow/v1). MLFLOW_DEPLOYMENTS_TARGET is the name
    # mlflow.deployments uses; the pods set both.
    return env("MLFLOW_DEPLOYMENTS_TARGET",
               env("MLFLOW_GATEWAY_URI", "http://mlflow-gateway.vetinari.svc:5000")).rstrip("/")


def sandbox_host() -> str:
    return env("SANDBOX_HOST", "sandbox-rw.vetinari.svc")


def sandbox_port() -> int:
    return int(env("SANDBOX_PORT", "5432"))


def sandbox_db() -> str:
    return env("SANDBOX_DB", "sandbox")


def s3_endpoint() -> str:
    """host:port, no scheme (DuckDB's form). TLS is off inside the cluster."""
    return env("S3_ENDPOINT", "seaweedfs-s3.vetinari.svc:8333").removeprefix("http://")


def s3_region() -> str:
    return env("S3_REGION", "us-east-1")


def egress_proxy() -> str:
    """The HTTP(S) proxy for registered outside stores (empty: none). Pods
    have no direct internet; the proxy lets through only the stores' hosts."""
    return env("PLAYGROUND_EGRESS_PROXY", "")


def bao_token_file() -> Path:
    return Path(env("BAO_TOKEN_FILE", str(Path.home() / ".bao-token")))


def sa_token_file() -> Path:
    return Path(env("SA_TOKEN_FILE", "/var/run/secrets/kubernetes.io/serviceaccount/token"))


def k8s_auth_mount() -> str:
    return env("BAO_K8S_MOUNT", "k8s-playground")
