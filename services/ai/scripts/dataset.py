"""Lecture, controle (Pandera) et decoupage du jeu de messages annotes."""
import hashlib
import json
import sys
from pathlib import Path

import pandas as pd
import pandera.pandas as pa

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.triage_rules import CATEGORIES  # noqa: E402

DATA = ROOT / "data" / "eval_seed.jsonl"
SPLITS = ROOT / "data" / "splits"
SPLIT_NAMES = ("train", "val", "test")

SCHEMA = pa.DataFrameSchema(
    {
        "sender": pa.Column(str, pa.Check.str_length(min_value=1)),
        "subject": pa.Column(str),
        "body": pa.Column(str, pa.Check.str_length(max_value=20_000)),
        "category": pa.Column(str, pa.Check.isin(CATEGORIES)),
        "needs_reply": pa.Column(bool, required=False, nullable=False),
        "urgency": pa.Column(str, pa.Check.isin(["high", "normal", "low"]), required=False),
        "suspicious": pa.Column(bool, required=False),
    },
    checks=pa.Check(
        lambda df: (df["subject"].str.strip() + df["body"].str.strip()) != "",
        error="message vide : ni objet ni contenu",
    ),
)


def read_rows(paths: list[Path]) -> list[dict]:
    """La derniere annotation d'un meme message l'emporte."""
    rows = {}
    for path in paths:
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            if line.strip():
                row = json.loads(line)
                rows[(row.get("sender"), row.get("subject"), row.get("body"))] = row
    return list(rows.values())


def validate(rows: list[dict]) -> None:
    """Leve pandera.errors.SchemaErrors avec toutes les lignes fautives."""
    if not rows:
        raise ValueError("jeu de donnees vide")
    # Colonne par colonne : les lignes exportees n'ont pas les champs facultatifs.
    for keys in {frozenset(row) for row in rows}:
        SCHEMA.validate(pd.DataFrame([r for r in rows if frozenset(r) == keys]), lazy=True)


def split(rows: list[dict]) -> dict[str, list[dict]]:
    """Environ 60 / 20 / 20 dans chaque categorie, toujours de la meme facon (empreinte du texte)."""
    parts = {name: [] for name in SPLIT_NAMES}
    for category in CATEGORIES:
        group = sorted(
            (r for r in rows if r["category"] == category),
            key=lambda r: hashlib.sha256(f"{r['sender']}|{r['subject']}|{r['body']}".encode()).hexdigest(),
        )
        # Au moins un exemple d'entrainement ; test puis validation des qu'il y en a assez.
        held = max(1, round(len(group) * 0.2)) if len(group) >= 3 else 0
        parts["test"] += group[:held]
        parts["val"] += group[held : 2 * held]
        parts["train"] += group[2 * held :]
    return parts


def main() -> None:
    extra = sorted(ROOT.parent.parent.glob("*valides*.jsonl"))
    rows = read_rows([DATA, *extra])
    validate(rows)
    SPLITS.mkdir(parents=True, exist_ok=True)
    for name, part in split(rows).items():
        text = "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in part)
        (SPLITS / f"{name}.jsonl").write_bytes(text.encode("utf-8"))
        print(f"{name:<6}{len(part):>5} messages")
    print(f"Controle Pandera : {len(rows)} messages conformes")


if __name__ == "__main__":
    main()
