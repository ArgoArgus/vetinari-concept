#!/usr/bin/env bash
# Seed MLflow with one example experiment and three runs (once; idempotent).
# Runs inside the tracking server's pod, so it needs no credentials.
set -euo pipefail
kubectl -n local-infra rollout status deploy/mlflow --timeout=600s >/dev/null
kubectl -n local-infra exec -i deploy/mlflow -- python - <<'PY'
import os, random
os.environ["MLFLOW_TRACKING_URI"] = "http://localhost:5000"
import mlflow

NAME = "examples/churn-baseline"
client = mlflow.MlflowClient()
exp = client.get_experiment_by_name(NAME)
if exp and client.search_runs([exp.experiment_id], max_results=1):
    print(f"experiment {NAME}: already seeded")
    raise SystemExit(0)
mlflow.set_experiment(NAME)
random.seed(42)
for model, depth in (("logistic_regression", None), ("random_forest", 6), ("gradient_boosting", 4)):
    with mlflow.start_run(run_name=model):
        mlflow.set_tag("seeded_by", "platform/stand-ins/mlflow/seed.sh")
        mlflow.log_params({"model": model, "max_depth": depth, "features": 12})
        auc = round(0.71 + random.random() * 0.12, 3)
        mlflow.log_metrics({"roc_auc": auc, "accuracy": round(auc - 0.05, 3)})
        mlflow.log_text(f"{model}: synthetic example run for the demo\n", "notes.txt")
print(f"experiment {NAME}: seeded 3 runs")
PY
