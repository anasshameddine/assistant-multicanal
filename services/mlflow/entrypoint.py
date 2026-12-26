import os
import urllib.parse

# Le mot de passe peut contenir des caracteres speciaux : on l'encode pour l'URL.
password = urllib.parse.quote(os.environ["MLFLOW_DB_PASSWORD"], safe="")
database = os.environ.get("POSTGRES_DB", "assistant")

# Les tables MLflow vont dans le schema "mlflow" (role mlflow_svc, droits limites a ce schema).
backend_store = (
    f"postgresql+psycopg2://mlflow_svc:{password}@postgres:5432/{database}"
    "?options=-csearch_path%3Dmlflow"
)

os.execvp(
    "mlflow",
    [
        "mlflow",
        "server",
        "--host", "0.0.0.0",
        "--port", "5000",
        "--workers", "1",
        "--backend-store-uri", backend_store,
        "--artifacts-destination", "/mlflow/artifacts",
        "--serve-artifacts",
        "--allowed-hosts", "mlflow:*,localhost:*,127.0.0.1:*",
    ],
)
