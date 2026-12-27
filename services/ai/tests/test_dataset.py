import importlib.util
from pathlib import Path

import pytest

pytest.importorskip("pandera")
SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "dataset.py"
if not SCRIPT.exists():  # image de test Docker : sans les scripts hors ligne
    pytest.skip("scripts absents", allow_module_level=True)
SPEC = importlib.util.spec_from_file_location("dataset", SCRIPT)


@pytest.fixture(scope="module")
def dataset():
    module = importlib.util.module_from_spec(SPEC)
    SPEC.loader.exec_module(module)
    return module


def test_the_dataset_is_valid(dataset):
    dataset.validate(dataset.read_rows([dataset.DATA]))


def test_a_bad_row_is_rejected(dataset):
    with pytest.raises(Exception, match="category"):
        dataset.validate([{"sender": "a@b.com", "subject": "x", "body": "y", "category": "inconnue"}])


def test_split_is_stable_and_never_overlaps(dataset):
    rows = dataset.read_rows([dataset.DATA])
    parts = dataset.split(rows)
    assert parts == dataset.split(list(reversed(rows)))
    texts = [(r["sender"], r["subject"], r["body"]) for part in parts.values() for r in part]
    assert len(texts) == len(set(texts)) == len(rows)
    assert parts["test"] and parts["val"]
