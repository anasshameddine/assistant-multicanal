import sys
from pathlib import Path

import pytest

pytest.importorskip("pandera")
SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
if not SCRIPTS.exists():  # image de test Docker : sans les scripts hors ligne
    pytest.skip("scripts absents", allow_module_level=True)
sys.path.insert(0, str(SCRIPTS))

import dataset  # noqa: E402
import drift  # noqa: E402


@pytest.fixture(scope="module")
def reference():
    return dataset.split(dataset.read_rows([dataset.DATA]))["train"]


def test_simulated_drift_raises_alerts(reference):
    result = drift.checks(reference, drift.simulated_rows())
    assert result["mots_inconnus_en_plus"]["alerte"]
    assert result["exactitude_sur_reponses_connues"]["alerte"]


def test_the_reference_itself_raises_no_alert(reference):
    result = drift.checks(reference, reference)
    assert not any(values["alerte"] for values in result.values())
