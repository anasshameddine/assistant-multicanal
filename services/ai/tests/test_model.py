import json

from app.model import apply_model, load_model, predict
from app.triage_rules import triage

MODEL = {
    "version": "v1",
    "classes": ["examen", "demande_devis", "remerciement"],
    "vocabulary": {"devis": 0, "examen": 1, "merci": 2},
    "idf": [1.0, 1.0, 1.0],
    "coef": [[0, 9, 0], [9, 0, 0], [0, 0, 9]],
    "intercept": [0, 0, 0],
}


def test_prediction():
    category, confidence = predict(MODEL, "Un devis, un DEVIS !")
    assert category == "demande_devis" and confidence > 0.9


def test_model_changes_only_the_category():
    rules = triage("a@b.com", "urgent", "un devis")
    result = apply_model(rules, "a@b.com", "examen", "examen", MODEL)
    assert result.category == "examen" and result.urgency == "high"


def test_without_file_or_with_broken_file_rules_apply(tmp_path):
    assert load_model(tmp_path / "absent.json") is None
    broken = tmp_path / "production.json"
    broken.write_text("{", encoding="utf-8")
    assert load_model(broken) is None
    rules = triage("a@b.com", "", "un devis")
    assert apply_model(rules, "a@b.com", "", "un devis", None) is rules


def test_file_is_loaded(tmp_path):
    path = tmp_path / "production.json"
    path.write_text(json.dumps(MODEL), encoding="utf-8")
    assert load_model(path)["version"] == "v1"
