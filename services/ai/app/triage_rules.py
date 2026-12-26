import re
import unicodedata
from dataclasses import dataclass

CATEGORIES = (
    "notification_auto",
    "reclamation",
    "remerciement",
    "rendez_vous",
    "devis_commercial",
    "demande_info",
    "autre",
)

_AUTOMATED_SENDER = re.compile(
    r"(^|[^a-z])(no-?reply|do-?not-?reply|newsletter|notifications?|mailer-daemon|alerts?)([^a-z]|$)"
)
_COMPLAINT = re.compile(
    r"\b(reclamations?|probleme|problemes|ne fonctionne pas|remboursement|insatisfait|inacceptable|plainte|retard)\b"
)
_THANKS = re.compile(r"\b(merci|thanks?|thank you|remercie|remerciements?)\b")
# "merci de confirmer", "merci d'avance" : une demande polie, pas un remerciement.
_POLITE_REQUEST = re.compile(r"\bmerci (de|d')")
_MEETING = re.compile(
    r"\b(rendez-vous|rdv|reunion|disponibilites?|disponible|creneau|planifier|meeting)\b"
)
_QUOTE = re.compile(
    r"\b(devis|tarifs?|prix|facture|commande|offre|proposition commerciale|budget)\b"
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
    elif _COMPLAINT.search(text):
        category, needs_reply = "reclamation", True
    elif (
        _THANKS.search(text)
        and not _POLITE_REQUEST.search(text)
        and "?" not in raw
        and len(raw) < 200
    ):
        category, needs_reply = "remerciement", False
    elif _MEETING.search(text):
        category, needs_reply = "rendez_vous", True
    elif _QUOTE.search(text):
        category, needs_reply = "devis_commercial", True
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
