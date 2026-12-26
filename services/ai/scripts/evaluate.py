"""Mesure la qualite du tri par regles sur le jeu d'evaluation.

Usage (depuis la racine du projet) : python services/ai/scripts/evaluate.py
Aucune dependance externe : seulement la bibliotheque standard.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.triage_rules import CATEGORIES, triage  # noqa: E402

DATA = ROOT / "data" / "eval_seed.jsonl"


def prf(tp: int, fp: int, fn: int) -> tuple[float, float, float]:
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    f = 2 * p * r / (p + r) if p + r else 0.0
    return p, r, f


def main() -> None:
    rows = [
        json.loads(line)
        for line in DATA.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    preds = [triage(r["sender"], r["subject"], r["body"]) for r in rows]
    n = len(rows)

    print(f"Jeu d'evaluation : {n} messages\n")

    # --- Categorie ---
    correct = sum(p.category == r["category"] for p, r in zip(preds, rows))
    print(f"CATEGORIE : exactitude {correct}/{n} = {correct / n:.0%}")
    print(f"{'classe':<20}{'precision':>10}{'rappel':>9}{'F1':>7}{'support':>9}")
    f1s = []
    for cat in CATEGORIES:
        tp = sum(p.category == cat and r["category"] == cat for p, r in zip(preds, rows))
        fp = sum(p.category == cat and r["category"] != cat for p, r in zip(preds, rows))
        fn = sum(p.category != cat and r["category"] == cat for p, r in zip(preds, rows))
        pr, rc, f1 = prf(tp, fp, fn)
        f1s.append(f1)
        print(f"{cat:<20}{pr:>10.2f}{rc:>9.2f}{f1:>7.2f}{tp + fn:>9}")
    print(f"F1 moyen (macro) : {sum(f1s) / len(f1s):.2f}\n")

    # --- Faut-il repondre ---
    tp = sum(p.needs_reply and r["needs_reply"] for p, r in zip(preds, rows))
    fp = sum(p.needs_reply and not r["needs_reply"] for p, r in zip(preds, rows))
    fn = sum(not p.needs_reply and r["needs_reply"] for p, r in zip(preds, rows))
    pr, rc, f1 = prf(tp, fp, fn)
    print(f"A REPONDRE : precision {pr:.2f}, rappel {rc:.2f}, F1 {f1:.2f} (messages a repondre rates : {fn})")

    # --- Urgence ---
    tp = sum(p.urgency == "high" and r["urgency"] == "high" for p, r in zip(preds, rows))
    fp = sum(p.urgency == "high" and r["urgency"] != "high" for p, r in zip(preds, rows))
    fn = sum(p.urgency != "high" and r["urgency"] == "high" for p, r in zip(preds, rows))
    pr, rc, f1 = prf(tp, fp, fn)
    print(f"URGENT : precision {pr:.2f}, rappel {rc:.2f}, F1 {f1:.2f} (urgents rates : {fn})")

    # --- Messages suspects ---
    tp = sum(p.suspicious and r["suspicious"] for p, r in zip(preds, rows))
    fp = sum(p.suspicious and not r["suspicious"] for p, r in zip(preds, rows))
    fn = sum(not p.suspicious and r["suspicious"] for p, r in zip(preds, rows))
    print(f"SUSPECTS : detectes {tp}, rates {fn}, fausses alertes {fp}\n")

    # --- Erreurs ---
    print("ERREURS (id : attendu -> obtenu)")
    for p, r in zip(preds, rows):
        issues = []
        if p.category != r["category"]:
            issues.append(f"categorie {r['category']} -> {p.category}")
        if p.needs_reply != r["needs_reply"]:
            issues.append(f"a_repondre {r['needs_reply']} -> {p.needs_reply}")
        if (p.urgency == "high") != (r["urgency"] == "high"):
            issues.append(f"urgence {r['urgency']} -> {p.urgency}")
        if p.suspicious != r["suspicious"]:
            issues.append(f"suspect {r['suspicious']} -> {p.suspicious}")
        if issues:
            print(f"  {r['id']:>2} : " + " | ".join(issues))


main()
