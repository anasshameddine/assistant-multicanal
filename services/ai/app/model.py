"""Classifieur de categorie publie "en production" (TF-IDF + regression logistique).

Le modele est un fichier JSON : le service l'applique sans scikit-learn ni fichier executable.
Sans fichier, ou s'il est illisible, ce sont les regles qui classent.
"""

import json
import logging
import math
import os
import re
import unicodedata
from collections import Counter
from dataclasses import replace
from pathlib import Path

from app.triage_rules import CATEGORIES, Triage

MODEL_PATH = Path(os.environ.get("MODEL_PATH", "/srv/model/production.json"))
NO_REPLY = {"notification_auto", "remerciement"}
MIN_CONFIDENCE = 0.35
_TOKEN = re.compile(r"(?u)\b\w\w+\b")
_cache: tuple[tuple, dict] | None = None

logger = logging.getLogger("ai.model")


def to_text(sender: str, subject: str, body: str) -> str:
    sender = sender.replace("@", " at ").replace(".", " ")
    return f"{sender} {subject} {body}"


def features(text: str, ngram_max: int = 2) -> Counter:
    text = unicodedata.normalize("NFKD", text.lower())
    words = _TOKEN.findall("".join(c for c in text if not unicodedata.combining(c)))
    return Counter(
        " ".join(words[i : i + n])
        for n in range(1, ngram_max + 1)
        for i in range(len(words) - n + 1)
    )


def predict(model: dict, text: str) -> tuple[str, float]:
    """(categorie, probabilite)."""
    vocabulary, idf = model["vocabulary"], model["idf"]
    vector = {
        vocabulary[term]: (1 + math.log(count)) * idf[vocabulary[term]]
        for term, count in features(text).items()
        if term in vocabulary
    }
    norm = math.sqrt(sum(v * v for v in vector.values())) or 1.0
    scores = [
        intercept + sum(row[i] * v for i, v in vector.items()) / norm
        for row, intercept in zip(model["coef"], model["intercept"])
    ]
    top = max(scores)
    weights = [math.exp(s - top) for s in scores]
    best = scores.index(top)
    return model["classes"][best], weights[best] / sum(weights)


def load_model(path: Path | None = None) -> dict | None:
    """Relu seulement quand le fichier change : publier ou revenir en arriere sans redemarrer."""
    global _cache
    path = path or MODEL_PATH
    try:
        info = path.stat()
        stamp = (str(path), info.st_mtime_ns, info.st_size)
        if _cache is None or _cache[0] != stamp:
            _cache = (stamp, json.loads(path.read_text(encoding="utf-8")))
        return _cache[1]
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as exc:
        logger.warning("modele illisible cause=%s", type(exc).__name__)
        return None


def apply_model(result: Triage, sender: str, subject: str, body: str, model: dict | None) -> Triage:
    """Le modele ne choisit que la categorie ; urgence et messages suspects restent aux regles."""
    if model is None or result.category == "notification_auto":
        return result
    try:
        category, confidence = predict(model, to_text(sender, subject, body[:5000]))
    except (KeyError, IndexError, TypeError, ValueError) as exc:
        logger.warning("modele inutilisable cause=%s", type(exc).__name__)
        return result
    if category not in CATEGORIES:
        return result
    needs_reply = category not in NO_REPLY
    urgency = "high" if result.urgency == "high" else "normal" if needs_reply else "low"
    return replace(
        result,
        category=category,
        needs_reply=needs_reply,
        urgency=urgency,
        uncertain=result.suspicious or category == "autre" or confidence < MIN_CONFIDENCE,
    )
