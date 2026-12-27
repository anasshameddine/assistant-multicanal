# Assistant de réponses multicanal

Lit vos messages Gmail et Telegram, les trie, prépare une réponse avec un modèle local (Ollama)
et attend votre accord avant d'envoyer. Projet EMSI, « Développement et déploiement d'applications intelligentes ».

## Architecture

![Architecture microservices et MLOps](docs/architecture.png)

| Service | Rôle |
|---|---|
| `gateway` (Traefik) | point d'entrée unique `127.0.0.1:8000`, limite de débit |
| `auth` | inscription, connexion (mot de passe ou Google), jetons |
| `channels` | Gmail et Telegram : lecture et envoi |
| `ai` | tri, liste à ignorer, profil, génération des réponses |
| `suggestions` | propositions, décisions, historique, tableau de bord, devis |
| `notification` | bot Telegram avec Accepter, Modifier, Refuser |
| `ui` | interface web `127.0.0.1:8501` |
| `mlflow` | suivi des essais et registre `127.0.0.1:5000` |

PostgreSQL (un schéma et un rôle par service) et RabbitMQ. Événements sur l'échange `assistant.events` :
`message.received` → `proposal.created` → `decision.made` → `reply.sent` ou `reply.failed`.

## Installation (Windows)

1. Installer Docker Desktop et [Ollama](https://ollama.com), puis `ollama pull qwen2.5:3b`.
2. Copier `.env.example` en `.env` et remplir les valeurs. Ne jamais commiter `.env`.
   - `JWT_SECRET` : au moins 32 caractères aléatoires.
   - `TOKEN_ENCRYPTION_KEY` : clé Fernet (32 octets en base64).
   - `GOOGLE_CLIENT_ID` / `SECRET` : identifiant OAuth d'application Web (API Gmail activée).
   - `TELEGRAM_API_ID` / `HASH` : sur my.telegram.org (lecture du compte Telegram).
   - `TELEGRAM_BOT_TOKEN` : facultatif, donné par @BotFather (notifications).
   - `GOOGLE_ALLOWED_EMAILS` : adresses autorisées à se connecter et à s'inscrire.
3. Première fois : `docker compose up -d postgres` puis `powershell -File scripts\init-db.ps1`.
4. Lancer : double-clic sur `scripts\lancer.cmd` (construit, teste, démarre et ouvre l'application).

## Utilisation

![Page de connexion](docs/connexion.png)

![Le parcours d'un message](docs/parcours.png)

- **Mes comptes** : connecter Gmail et Telegram, activer les notifications.
- **Mon profil** : ce que l'assistant doit savoir, et la liste des contacts ou types à ignorer.
- **À valider** : relire, corriger, envoyer ou refuser. Rien ne part sans accord.
- **Telegram** : une conversation n'est lue par l'IA qu'après accord de la personne.
- **Tableau de bord** : filtres, taux d'acceptation, délai, alerte de dérive.
- **Notes** : chaque réponse proposée se note de 1 à 5, avec des critères et un commentaire. Un critère coché
  au moins 2 fois dans les 10 dernières notes d'une plateforme ajoute une consigne fixe au LLM (événement
  `feedback.updated`). Le commentaire n'est jamais envoyé au modèle. Ce n'est pas un réentraînement ;
  la version de la consigne change, ce qui permet de comparer les moyennes avant et après.

## MLOps

![Boucle MLOps du tri des messages](docs/mlops.png)

Le tri utilise des règles, ou le modèle publié dans `models/production.json`.

```powershell
.venv-ml\Scripts\python.exe -m pip install -r services\ai\requirements-ml.txt
.venv-ml\Scripts\Activate.ps1
# Variante Poetry, a la place du pip install ci-dessus : cd services\ai ; poetry install ; cd ..\..
dvc repro          # controle Pandera, decoupage, puis entrainement
dvc push           # copie des donnees et modeles dans ..\assistant-multicanal-dvc
$env:MLFLOW_TRACKING_URI = "http://127.0.0.1:5000"
.venv-ml\Scripts\python.exe services\ai\scripts\run_ml.py registry.py compare --llm
.venv-ml\Scripts\python.exe services\ai\scripts\run_ml.py registry.py train --extra messages-valides.jsonl
.venv-ml\Scripts\python.exe services\ai\scripts\run_ml.py registry.py rollback rules
```

- Découpage : environ 60 % entraînement, 20 % validation, 20 % test, par catégorie et toujours identique.
  La publication se décide sur la validation ; le test reste à part et sert à rendre compte.
- Un modèle n'est publié que s'il fait au moins aussi bien que les règles et que la version en place.
- `messages-valides.jsonl` se télécharge depuis le tableau de bord : ce sont les catégories corrigées.
- Chaque proposition garde en base la version du tri (`triage_version` : règles ou vN) et le modèle LLM ;
  la version de la consigne est écrite dans les journaux du service `ai`.
- Alerte de dérive : acceptation sur 7 jours inférieure d'au moins 15 points à la moyenne (10 décisions minimum).

### Dérive et orchestration

```powershell
.venv-ml\Scripts\python.exe services\ai\scripts\run_ml.py drift.py --simulate
.venv-ml\Scripts\python.exe services\ai\scripts\run_ml.py drift.py messages-valides.jsonl
docker compose --profile flow run --rm --build flow
```

- `drift.py` produit `reports/derive*.html` (Evidently) et des contrôles maison avec seuils : mots inconnus,
  longueur, part de messages incertains, et exactitude quand la vraie catégorie est connue.
- `--simulate` fabrique des messages en anglais : c'est une démonstration, pas une mesure réelle.
- `flow.py` est le flux Prefect (contrôle, dérive, entraînement, publication), lancé à la demande,
  sans serveur permanent. Il tourne dans un conteneur Linux (le serveur temporaire de Prefect plante sous
  Windows) ; pour y inclure les catégories corrigées, placer `messages-valides.jsonl` dans `exports/`.

## Supervision

Éteinte par défaut pour ménager le PC ; à lancer pour une démonstration.

```powershell
docker compose --profile monitoring up -d prometheus grafana
# Grafana : http://localhost:3000    Prometheus : http://localhost:9090
docker compose --profile monitoring stop prometheus grafana
```

Mesures : services joignables, requêtes, erreurs et temps de réponse (vus par la passerelle),
messages traités par l'IA, files RabbitMQ.

## Sécurité

| Protection | Vérification |
|---|---|
| Validation humaine, une seule décision (409) | `suggestions/tests/test_service.py` |
| Un utilisateur n'accède pas aux données d'un autre (404) | `suggestions/tests/test_service.py` |
| Jetons et sessions chiffrés, `.env` hors Git | gitleaks dans la CI |
| Message piégé : marqué suspect, jamais acceptable d'un seul clic sur le bot | tests `ai` et `notification` |
| Argon2, verrouillage après échecs, limite de débit, liste d'inscription | tests `auth`, `gateway/dynamic.yml` |
| Boutons du bot réservés à la conversation liée, lien à usage unique | `notification/tests/test_bot.py` |
| Aucun contenu de message dans les journaux | identifiants et résultats seulement |
| Conteneurs sans privilèges, ports ouverts sur la machine seulement | `docker-compose.yml` |

MLflow et RabbitMQ n'écoutent que sur `127.0.0.1` : ne pas les exposer.

## Tests

La CI (`.github/workflows/ci.yml`) lance gitleaks, Ruff, les tests de chaque service et les tests de contrat.
En local : `scripts\lancer.cmd`, ou `python -m pytest tests` pour les contrats.

## Écarts avec le cahier des charges et limites

- Canaux retenus : Gmail et Telegram (Discord et WhatsApp abandonnés).
- Le bot interroge Telegram (long polling) au lieu d'un webhook : l'application locale n'a pas d'adresse publique.
- Pas d'envoi automatique sans validation (extension non réalisée).
- Le jeu d'évaluation compte 56 messages (objectif : environ 150). Les règles ont été mises au point dessus :
  leur score y est optimiste.
