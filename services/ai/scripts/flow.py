"""Orchestration Prefect du reentrainement, lancee a la demande (aucun serveur permanent).

    .venv-ml/Scripts/python.exe services/ai/scripts/run_ml.py flow.py

Etapes : controler les donnees, mesurer la derive, entrainer, evaluer et publier.
La publication garde sa regle : jamais un modele moins bon que les regles ou que la version en place.
"""
import importlib.util
import os
import sys
import tempfile
from pathlib import Path

import yaml

# Pas de telemetrie : rien ne sort du PC.
os.environ.setdefault("PREFECT_SERVER_ANALYTICS_ENABLED", "false")
os.environ.setdefault("DO_NOT_TRACK", "1")


def without_api_log_handlers(config: dict) -> dict:
    """Retire les gestionnaires qui envoient les journaux au serveur Prefect.

    Sur Windows, leur vidage a l'arret fait planter le serveur temporaire (access violation).
    Les messages restent affiches dans la console.
    """
    removed = {"api", "worker_api"}
    for name in removed:
        config["handlers"].pop(name, None)
    for logger in [*config.get("loggers", {}).values(), config.get("root", {})]:
        if "handlers" in logger:
            logger["handlers"] = [h for h in logger["handlers"] if h not in removed]
    return config


if sys.platform == "win32" and "PREFECT_LOGGING_SETTINGS_PATH" not in os.environ:
    source = Path(importlib.util.find_spec("prefect").origin).parent / "logging" / "logging.yml"
    target = Path(tempfile.gettempdir()) / "assistant-prefect-logging.yml"
    target.write_text(
        yaml.safe_dump(without_api_log_handlers(yaml.safe_load(source.read_text(encoding="utf-8")))),
        encoding="utf-8",
    )
    # Herite par le processus du serveur temporaire.
    os.environ["PREFECT_LOGGING_SETTINGS_PATH"] = str(target)

from prefect import flow, task  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import dataset  # noqa: E402
import drift  # noqa: E402

REPO = ROOT.parent.parent


@task
def check_data(extra: Path | None) -> list[dict]:
    rows = dataset.read_rows([dataset.DATA] + ([extra] if extra else []))
    dataset.validate(rows)
    print(f"1. Donnees conformes : {len(rows)} messages")
    return rows


@task
def check_drift(extra: Path | None) -> list[str]:
    if extra is None:
        print("2. Derive : aucun message corrige, rien a comparer")
        return []
    reference = dataset.split(dataset.read_rows([dataset.DATA]))["train"]
    result = drift.checks(reference, dataset.read_rows([extra]))
    alerts = [name for name, values in result.items() if values["alerte"]]
    print(f"2. Derive : {', '.join(alerts) if alerts else 'aucune alerte'}")
    return alerts


@task
def train_and_publish(extra: Path | None) -> None:
    import registry  # charge scikit-learn : seulement a cette etape

    print("3. Entrainement, evaluation et publication si meilleur")
    registry.train(extra, force=False, report=REPO / "reports" / "metrics.json")


@flow(name="reentrainement-tri")
def retrain() -> None:
    exports = sorted(REPO.glob("*valides*.jsonl"), key=lambda p: p.stat().st_mtime)
    extra = exports[-1] if exports else None
    check_data(extra)
    check_drift(extra)
    train_and_publish(extra)


if __name__ == "__main__":
    retrain()
