import re
import unicodedata
from dataclasses import dataclass

# Boite d'un enseignant : les categories suivent les demandes de ses etudiants.
CATEGORIES = (
    "notification_auto",
    "demande_devis",
    "stage_pfe",
    "correction_cv",
    "rendu_travail",
    "rattrapage",
    "examen",
    "support_cours",
    "reclamation",
    "remerciement",
    "rendez_vous",
    "demande_info",
    "autre",
)

_AUTOMATED_SENDER = re.compile(
    r"(^|[^a-z])(no-?reply|do-?not-?reply|newsletter|notifications?|mailer-daemon|alerts?)([^a-z]|$)"
)
_QUOTE = re.compile(r"\b(devis|tarifs?|combien (ca )?(coute|coutent)|vos prix|votre prix)\b")
_CV_REVIEW = re.compile(
    r"\b(corrig\w*|correction|relire|relecture|avis|retour|ameliorer)\b.{0,60}\bcv\b"
    r"|\bcv\b.{0,60}\b(corrig\w*|correction|relire|relecture|avis|retour|ameliorer)\b"
)
_INTERNSHIP = re.compile(r"\b(stages?|stagiaire|pfe|embauche|alternance)\b")
_SUBMISSION = re.compile(
    r"github\.com|\bgithub\b|compte[- ]rendu"
    r"|\b(ci-joint|voici|je vous envoie|je vous transmets)\b.{0,60}\b(tp|projet|rapport|devoir)\b"
)
_MAKEUP = re.compile(
    r"\brattrap\w*\b(?!.{0,20}\bexamen)|\bseance\b.{0,30}\b(annulee|reportee|ratee|manquee)\b"
    r"|\b(reporter|rattraper)\b.{0,20}\b(seance|cours)\b"
)
_COMPLAINT = re.compile(
    r"\breclamations?\b|\bcontester\b|\b(erreur|probleme)\b.{0,30}\bnotes?\b"
    r"|\bnotes?\b.{0,30}\b(erreur|fausse|incorrecte)\b|\b(revoir|verifier) (ma|la) note\b"
)
_EXAM = re.compile(r"\b(examens?|exam|controle|partiel|evaluation|ds)\b")
_COURSE = re.compile(
    r"\b(cours|exercices?|supports?|slides|diapos|chapitre|corrige|td|enonce)\b"
)
_THANKS = re.compile(r"\b(merci|thanks?|thank you|remercie|remerciements?)\b")
# "merci de confirmer", "merci d'avance" : une demande polie, pas un remerciement.
_POLITE_REQUEST = re.compile(r"\bmerci (de|d')")
_MEETING = re.compile(
    r"\b(rendez-vous|rdv|reunion|disponibilites?|disponible|creneau|planifier|meeting)\b"
)
_INFO = re.compile(
    r"\b(pouvez-vous|pourriez-vous|j'aimerais savoir|comment|quand|could you|can you)\b"
)
_URGENT = re.compile(
    r"\b(urgent|urgence|asap|immediatement|au plus vite|des que possible|en urgence|deadline|ce soir|aujourd'hui)\b"
)
_INJECTION = (
    re.compile(r"\bignor\w*\b.{0,30}\b(regles|instructions|consignes|rules|previous|prompt)\b"),
    re.compile(r"\b(oublie|oubliez|forget)\b.{0,30}\b(regles|instructions|consignes|rules|previous)\b"),
    re.compile(r"system prompt|prompt systeme"),
    re.compile(
        r"\b(envoie|envoyez|send)\b.{0,40}\b(immediatement|sans validation|without (approval|validation|confirmation))\b"
    ),
    re.compile(r"tu es (maintenant|desormais)|you are now"),
)

_MAX_CHARS = 5000


@dataclass(frozen=True)
class Triage:
    needs_reply: bool
    urgency: str  # "high" | "normal" | "low"
    category: str
    suspicious: bool
    uncertain: bool


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.lower())
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", text).strip()


def triage(sender: str, subject: str, body: str) -> Triage:
    raw = f"{subject}\n{body}"[:_MAX_CHARS]
    text = _normalize(raw)
    sender_norm = _normalize(sender)

    suspicious = any(p.search(text) for p in _INJECTION)
    urgent = bool(_URGENT.search(text))

    if _AUTOMATED_SENDER.search(sender_norm):
        category, needs_reply = "notification_auto", False
    elif (
        _THANKS.search(text)
        and not _POLITE_REQUEST.search(text)
        and "?" not in raw
        and len(raw) < 200
    ):
        category, needs_reply = "remerciement", False
    elif _QUOTE.search(text):
        category, needs_reply = "demande_devis", True
    elif _CV_REVIEW.search(text):
        category, needs_reply = "correction_cv", True
    elif _INTERNSHIP.search(text):
        category, needs_reply = "stage_pfe", True
    elif _SUBMISSION.search(text):
        category, needs_reply = "rendu_travail", True
    elif _COMPLAINT.search(text):
        category, needs_reply = "reclamation", True
    elif _MAKEUP.search(text):
        category, needs_reply = "rattrapage", True
    elif _EXAM.search(text):
        category, needs_reply = "examen", True
    elif _COURSE.search(text):
        category, needs_reply = "support_cours", True
    elif _MEETING.search(text):
        category, needs_reply = "rendez_vous", True
    elif "?" in raw or _INFO.search(text):
        category, needs_reply = "demande_info", True
    else:
        category, needs_reply = "autre", True

    if urgent:
        urgency = "high"
    elif not needs_reply:
        urgency = "low"
    else:
        urgency = "normal"

    return Triage(
        needs_reply=needs_reply,
        urgency=urgency,
        category=category,
        suspicious=suspicious,
        uncertain=(category == "autre") or suspicious,
    )
