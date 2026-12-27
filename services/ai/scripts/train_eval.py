"""Compare le tri par regles et un classifieur TF-IDF + regression logistique.

Usage (depuis la racine du projet) :
    .venv-ml/Scripts/python.exe services/ai/scripts/train_eval.py
Evaluation par validation croisee a 5 plis : chaque message est predit par un
modele qui ne l'a pas vu a l'entrainement.

Si la variable MLFLOW_TRACKING_URI est definie (ex. http://127.0.0.1:5000),
les deux essais sont enregistres dans l'experience "triage" de MLflow.
"""
import hashlib
import json
import os
import sys
from pathlib import Path

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import StratifiedKFold, cross_val_predict
from sklearn.pipeline import make_pipeline

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.model import to_text as message_text  # noqa: E402
from app.triage_rules import CATEGORIES, triage  # noqa: E402

DATA = ROOT / "data" / "eval_seed.jsonl"
RULES_FILE = ROOT / "app" / "triage_rules.py"
NO_REPLY = {"notification_auto", "remerciement"}
EXPERIMENT = "triage"

NGRAM_RANGE = (1, 2)
CLASS_WEIGHT = "balanced"
CV_FOLDS = 5
SEED = 42


def sha12(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:12]


def prf(tp: int, fp: int, fn: int) -> tuple[float, float, float]:
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    f = 2 * p * r / (p + r) if p + r else 0.0
    return p, r, f


def to_text(row: dict) -> str:
    return message_text(row["sender"], row["subject"], row["body"])


def class_metrics(y_true: list, y_pred: list) -> dict:
    out = {}
    for cat in CATEGORIES:
        tp = sum(t == cat and p == cat for t, p in zip(y_true, y_pred))
        fp = sum(t != cat and p == cat for t, p in zip(y_true, y_pred))
        fn = sum(t == cat and p != cat for t, p in zip(y_true, y_pred))
        pr, rc, f1 = prf(tp, fp, fn)
        out[cat] = (pr, rc, f1, tp + fn)
    return out


def print_table(title: str, metrics: dict) -> None:
    print(f"--- {title} ---")
    print(f"{'classe':<20}{'precision':>10}{'rappel':>9}{'F1':>7}{'support':>9}")
    for cat, (pr, rc, f1, support) in metrics.items():
        print(f"{cat:<20}{pr:>10.2f}{rc:>9.2f}{f1:>7.2f}{support:>9}")
    print()


def reply_recall(gold: list, pred: list) -> tuple[float, int]:
    tp = sum(g and p for g, p in zip(gold, pred))
    fn = sum(g and not p for g, p in zip(gold, pred))
    return (tp / (tp + fn) if tp + fn else 0.0), fn


def summarize(y_true: list, y_pred: list, gold_reply: list, pred_reply: list) -> dict:
    per_class = class_metrics(y_true, y_pred)
    recall, missed = reply_recall(gold_reply, pred_reply)
    summary = {
        "accuracy": sum(t == p for t, p in zip(y_true, y_pred)) / len(y_true),
        # Moyenne sur les categories presentes : une categorie absente d'un petit jeu ne compte pas pour zero.
        "f1_macro": sum(f for _, _, f, n in per_class.values() if n) / sum(1 for m in per_class.values() if m[3]),
        "reply_recall": recall,
        "reply_missed": float(missed),
    }
    for cat, (_, rc, f1, _) in per_class.items():
        summary[f"f1_{cat}"] = f1
        summary[f"recall_{cat}"] = rc
    return {"per_class": per_class, "summary": summary}


def errors_text(rows: list, y_pred: list) -> str:
    lines = [
        f"{r['id']}: {r['category']} -> {pred}"
        for r, pred in zip(rows, y_pred)
        if pred != r["category"]
    ]
    return "\n".join(lines) + "\n"


def main() -> None:
    rows = [
        json.loads(line)
        for line in DATA.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    y = [r["category"] for r in rows]
    gold_reply = [r["needs_reply"] for r in rows]
    print(f"Jeu d'evaluation : {len(rows)} messages\n")

    # Regles
    rules = [triage(r["sender"], r["subject"], r["body"]) for r in rows]
    y_rules = [t.category for t in rules]
    res_rules = summarize(y, y_rules, gold_reply, [t.needs_reply for t in rules])

    # TF-IDF + regression logistique, validation croisee stratifiee
    model = make_pipeline(
        TfidfVectorizer(strip_accents="unicode", lowercase=True, ngram_range=NGRAM_RANGE, sublinear_tf=True),
        LogisticRegression(max_iter=1000, class_weight=CLASS_WEIGHT),
    )
    cv = StratifiedKFold(n_splits=CV_FOLDS, shuffle=True, random_state=SEED)
    y_tfidf = list(cross_val_predict(model, [to_text(r) for r in rows], y, cv=cv))
    res_tfidf = summarize(y, y_tfidf, gold_reply, [c not in NO_REPLY for c in y_tfidf])

    print_table("TF-IDF + REGRESSION LOGISTIQUE", res_tfidf["per_class"])

    print("COMPARAISON")
    print(f"{'methode':<28}{'exactitude':>11}{'F1 macro':>10}{'rappel a repondre':>20}{'rates':>7}")
    for label, res in (("regles", res_rules), ("tfidf + reg. logistique", res_tfidf)):
        s = res["summary"]
        print(
            f"{label:<28}{s['accuracy']:>11.0%}{s['f1_macro']:>10.2f}"
            f"{s['reply_recall']:>20.2f}{int(s['reply_missed']):>7}"
        )
    print()

    print("ERREURS TF-IDF (id : attendu -> obtenu)")
    print(errors_text(rows, y_tfidf), end="")

    # Suivi des essais
    uri = os.environ.get("MLFLOW_TRACKING_URI")
    if not uri:
        print("\n(MLFLOW_TRACKING_URI non defini : essais non enregistres)")
        return
    try:
        import mlflow

        mlflow.set_tracking_uri(uri)
        mlflow.set_experiment(EXPERIMENT)
        common = {"dataset_sha": sha12(DATA), "dataset_size": len(rows)}

        with mlflow.start_run(run_name="rules"):
            mlflow.log_params({**common, "method": "rules", "code_sha": sha12(RULES_FILE)})
            mlflow.log_metrics(res_rules["summary"])
            mlflow.log_text(errors_text(rows, y_rules), "errors.txt")

        with mlflow.start_run(run_name="tfidf_logreg"):
            mlflow.log_params(
                {
                    **common,
                    "method": "tfidf_logreg",
                    "ngram_range": f"{NGRAM_RANGE[0]}-{NGRAM_RANGE[1]}",
                    "sublinear_tf": True,
                    "class_weight": CLASS_WEIGHT,
                    "cv_folds": CV_FOLDS,
                    "seed": SEED,
                }
            )
            mlflow.log_metrics(res_tfidf["summary"])
            mlflow.log_text(errors_text(rows, y_tfidf), "errors.txt")
        print(f"\n2 essais enregistres dans MLflow ({uri}), experience '{EXPERIMENT}'")
    except Exception as exc:  # le suivi ne doit jamais masquer les resultats
        print(f"\nMLflow : enregistrement impossible ({type(exc).__name__}: {exc})")


if __name__ == "__main__":
    main()
