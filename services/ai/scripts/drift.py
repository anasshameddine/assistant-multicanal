"""Derive des donnees : rapport Evidently et controles statistiques maison.

    run_ml.py drift.py --simulate                 donnees derivees fabriquees (demonstration)
    run_ml.py drift.py messages-valides.jsonl     messages corriges dans l'application

La reference est le jeu d'entrainement. Quand les messages courants ont leur vraie
categorie, le tri est aussi evalue dessus.
"""
import argparse
import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from app.model import features  # noqa: E402
from app.triage_rules import triage  # noqa: E402
from dataset import DATA, read_rows, split, validate  # noqa: E402

REPORTS = ROOT.parent.parent / "reports"
# Au-dela de ces seuils, l'ecart avec la reference est signale.
MAX_UNKNOWN_WORDS = 0.20  # part de mots inconnus en plus
MAX_LENGTH_RATIO = 1.5
MAX_UNCERTAIN = 0.15  # part de messages incertains en plus
MIN_ACCURACY = 0.80

# Messages INVENTES pour la demonstration : langue et sujets absents de l'entrainement.
SIMULATED = [
    ("Invoice overdue", "Hello, your invoice is overdue, please settle the outstanding balance this week.", "autre"),
    ("Job application", "Dear team, please find my resume attached. I am applying for the developer position.", "autre"),
    ("Partnership proposal", "We would love to explore a marketing partnership with your company next quarter.", "autre"),
    ("Refund request", "I was charged twice for my subscription and I would like my money back.", "reclamation"),
    ("Pricing question", "Could you send me your pricing for a monthly maintenance contract?", "demande_devis"),
    ("Meeting", "Are you available on Thursday afternoon for a short call about the project?", "rendez_vous"),
    ("Thank you", "Thanks a lot for the quick help yesterday, really appreciated.", "remerciement"),
    ("Delivery issue", "My order never arrived and nobody answers the phone. This is unacceptable.", "reclamation"),
]


def simulated_rows() -> list[dict]:
    return [
        {"sender": f"contact{i}@example.org", "subject": subject, "body": (body + " ") * (i % 3 + 1),
         "category": category}
        for i, (subject, body, category) in enumerate(SIMULATED * 2)
    ]


def words(row: dict) -> list[str]:
    return list(features(f"{row.get('subject', '')} {row.get('body', '')}", ngram_max=1).elements())


def profile(rows: list[dict], vocabulary: set[str]) -> pd.DataFrame:
    """Une ligne par message : ce qu'on surveille."""
    lines = []
    for row in rows:
        result = triage(row["sender"], row.get("subject", ""), row.get("body", ""))
        tokens = words(row)
        lines.append({
            "longueur": len(tokens),
            "mots_inconnus": sum(t not in vocabulary for t in tokens) / max(1, len(tokens)),
            "categorie": result.category,
            "urgence": result.urgency,
            "incertain": str(result.uncertain),
        })
    return pd.DataFrame(lines)


def reference_vocabulary(rows: list[dict]) -> set[str]:
    return {t for row in rows for t in words(row)}


def checks(reference: list[dict], current: list[dict]) -> dict:
    """Controles maison : un nom, la valeur mesuree et s'il y a alerte."""
    vocabulary = reference_vocabulary(reference)
    # La reference se mesure sur des messages hors vocabulaire : chacun contre tous les autres.
    unknown_ref = []
    for i, row in enumerate(reference):
        others = reference_vocabulary(reference[:i] + reference[i + 1 :])
        tokens = words(row)
        unknown_ref.append(sum(t not in others for t in tokens) / max(1, len(tokens)))
    ref, cur = profile(reference, vocabulary), profile(current, vocabulary)

    unknown = cur["mots_inconnus"].mean() - sum(unknown_ref) / len(unknown_ref)
    ratio = cur["longueur"].mean() / max(1.0, ref["longueur"].mean())
    uncertain = (cur["incertain"] == "True").mean() - (ref["incertain"] == "True").mean()
    result = {
        "mots_inconnus_en_plus": (round(float(unknown), 3), bool(unknown > MAX_UNKNOWN_WORDS)),
        "rapport_de_longueur": (round(float(ratio), 3), bool(not 1 / MAX_LENGTH_RATIO <= ratio <= MAX_LENGTH_RATIO)),
        "incertains_en_plus": (round(float(uncertain), 3), bool(uncertain > MAX_UNCERTAIN)),
    }
    labelled = [r for r in current if r.get("category")]
    if labelled:
        hits = sum(triage(r["sender"], r.get("subject", ""), r.get("body", "")).category == r["category"]
                   for r in labelled)
        accuracy = hits / len(labelled)
        result["exactitude_sur_reponses_connues"] = (round(accuracy, 3), accuracy < MIN_ACCURACY)
    return {name: {"valeur": value, "alerte": alert} for name, (value, alert) in result.items()}


def html_report(reference: list[dict], current: list[dict], path: Path) -> None:
    from evidently import DataDefinition, Dataset, Report
    from evidently.presets import DataDriftPreset

    vocabulary = reference_vocabulary(reference)
    definition = DataDefinition(
        numerical_columns=["longueur", "mots_inconnus"],
        categorical_columns=["categorie", "urgence", "incertain"],
    )
    ref, cur = (Dataset.from_pandas(profile(rows, vocabulary), data_definition=definition)
                for rows in (reference, current))
    Report([DataDriftPreset()]).run(cur, ref).save_html(str(path))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fichier", nargs="?", type=Path)
    parser.add_argument("--simulate", action="store_true")
    args = parser.parse_args()
    if bool(args.fichier) == args.simulate:
        parser.error("donner un fichier JSONL ou --simulate")

    rows = read_rows([DATA])
    validate(rows)
    reference = split(rows)["train"]
    if args.simulate:
        current, name = simulated_rows(), "derive_simulee"
        print("Donnees courantes INVENTEES pour la demonstration (simulation de derive).")
    else:
        current, name = read_rows([args.fichier]), "derive"
        validate(current)

    REPORTS.mkdir(exist_ok=True)
    result = checks(reference, current)
    for check, values in result.items():
        print(f"{check:<34}{values['valeur']:>8}  {'ALERTE' if values['alerte'] else 'ok'}")
    (REPORTS / f"{name}.json").write_text(json.dumps(
        {"reference": len(reference), "courant": len(current), "simulation": args.simulate, "controles": result},
        indent=2), encoding="utf-8")
    html_report(reference, current, REPORTS / f"{name}.html")
    print(f"Rapport Evidently : {REPORTS / (name + '.html')}")


if __name__ == "__main__":
    main()
