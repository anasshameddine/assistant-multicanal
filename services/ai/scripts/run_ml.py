"""Lance un script de ce dossier avec deux contournements propres a Windows.

1. Journal coupe : sur ce PC, apres `import mlflow`, la creation d'un message
   de journal fait planter Python (access violation). On evite tout message.
2. Console cp1252 : MLflow affiche un emoji ; on le remplace au lieu de planter.

Usage : python services/ai/scripts/run_ml.py train_eval.py
"""
import logging
import runpy
import sys
from pathlib import Path

logging.disable(logging.CRITICAL)
for flux in (sys.stdout, sys.stderr):
    flux.reconfigure(errors="replace")

if len(sys.argv) < 2:
    sys.exit("usage : python services/ai/scripts/run_ml.py <script.py>")

script = Path(__file__).resolve().parent / sys.argv[1]
sys.argv = [str(script)] + sys.argv[2:]
runpy.run_path(str(script), run_name="__main__")
