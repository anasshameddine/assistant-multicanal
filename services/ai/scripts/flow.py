"""Orchestration Prefect du reentrainement, lancee a la demande (aucun serveur permanent).

    docker compose --profile flow run --rm --build flow

Dans un conteneur Linux : sous Windows, le serveur temporaire de Prefect plante (access violation).

Etapes : controler les donnees, mesurer la derive, entrainer, evaluer et publier.
La publication garde sa regle : jamais un modele moins bon que les regles ou que la version en place.
"""
import os
import sys
from pathlib import Path

# Pas de telemetrie : rien ne sort du PC.
os.environ.setdefault("PREFECT_SERVER_ANALYTICS_ENABLED", "false")
os.environ.setdefault("DO_NOT_TRACK", "1")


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
    exports = sorted(
        [*REPO.glob("*valides*.jsonl"), *REPO.glob("exports/*valides*.jsonl")], key=lambda p: p.stat().st_mtime
    )
    extra = exports[-1] if exports else None
    check_data(extra)
    check_drift(extra)
    train_and_publish(extra)


if __name__ == "__main__":
    retrain()
