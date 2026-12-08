import base64
import json

import pytest

import playground_helpers as ph

BAO = "http://bao.test:8200"
GATEWAY = "http://gateway.test:5000"


def sa_jwt(name: str, namespace: str = "data") -> str:
    def enc(obj):
        return base64.urlsafe_b64encode(json.dumps(obj).encode()).decode().rstrip("=")
    return f"{enc({'alg': 'RS256'})}.{enc({'sub': f'system:serviceaccount:{namespace}:{name}'})}.sig"


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    """No real home, service account or cluster addresses."""
    for var in ("PLAYGROUND_MODE", "JUPYTERHUB_USER", "PLAYGROUND_USER", "MLFLOW_GATEWAY_URI",
                "SANDBOX_HOST", "S3_ENDPOINT"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("BAO_ADDR", BAO)
    monkeypatch.setenv("MLFLOW_DEPLOYMENTS_TARGET", GATEWAY)
    monkeypatch.setenv("BAO_TOKEN_FILE", str(tmp_path / ".bao-token"))
    monkeypatch.setenv("SA_TOKEN_FILE", str(tmp_path / "sa-token"))
    ph.clear_cache()
    yield tmp_path
    ph.clear_cache()


@pytest.fixture
def notebook(isolated, monkeypatch):
    (isolated / ".bao-token").write_text("user-token\n")
    monkeypatch.setenv("JUPYTERHUB_USER", "jaco")
    return isolated


@pytest.fixture
def pipeline(isolated, requests_mock):
    (isolated / "sa-token").write_text(sa_jwt("dagster-run"))
    requests_mock.post(f"{BAO}/v1/auth/k8s-playground/login",
                       json={"auth": {"client_token": "pipeline-token", "lease_duration": 3600}})
    return isolated


@pytest.fixture
def app(isolated, requests_mock):
    (isolated / "sa-token").write_text(sa_jwt("marimo-apps"))
    requests_mock.post(f"{BAO}/v1/auth/k8s-playground/login",
                       json={"auth": {"client_token": "app-token", "lease_duration": 3600}})
    return isolated
