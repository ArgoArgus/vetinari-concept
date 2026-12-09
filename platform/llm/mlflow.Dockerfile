# MLflow tracking server and MLflow gateway (one image, two Deployments: `mlflow server` each).
FROM python:3.13.16-slim-trixie
RUN pip install --no-cache-dir "mlflow[gateway]==3.18.0" "boto3==1.43.115" \
 && useradd --uid 1000 --create-home mlflow
USER 1000
WORKDIR /home/mlflow
