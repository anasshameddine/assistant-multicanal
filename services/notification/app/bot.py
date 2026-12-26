"""Le bot : envoie chaque proposition avec ses boutons et applique la decision.

Les appels a Telegram et au service suggestions sont injectes, ce qui permet de tout tester.
"""
import logging
import uuid

from app.security import service_token

CHANNELS = {"gmail": "Gmail", "telegram": "Telegram"}
ANSWERS = {
    "accept": "Reponse validee, envoi en cours.",
    "edit": "Votre version est validee, envoi en cours.",
    "reject": "Reponse refusee, rien n'est envoye.",
}
ERRORS = {
    404: "Cette proposition n'est plus disponible.",
    409: "Deja traitee, ou aucune reponse proposee.",
}
logger = logging.getLogger("notification.bot")


class Bot:
    def __init__(self, store, telegram, suggestions) -> None:
        self.store = store
        self.telegram = telegram  # async (methode, **parametres) -> resultat
        self.suggestions = suggestions  # async (chemin, jeton, corps) -> code HTTP

    async def notify(self, event: dict) -> bool:
        payload = event.get("payload") or {}
        proposal_id = str(event.get("id", ""))
        chat_id = self.store.chat_of(str(payload.get("user_id")))
        if chat_id is None or not payload.get("needs_reply") or self.store.already_sent(proposal_id):
            return False
        reply = str(payload.get("proposed_reply") or "")
        lines = [
            f"Nouveau message {CHANNELS.get(payload.get('channel'), '')}"
            + (" (URGENT)" if payload.get("urgency") == "high" else ""),
            f"De : {str(payload.get('sender', ''))[:200]}",
            f"Objet : {str(payload.get('subject', ''))[:200]}",
            "",
            str(payload.get("body", ""))[:600],
            "",
            "--- Reponse proposee ---",
            reply[:2500] or "(aucune : utilisez Modifier pour ecrire la votre)",
        ]
        if payload.get("suspicious"):
            lines.insert(0, "ATTENTION : ce message ressemble a une tentative de manipulation.")
        buttons = [("Modifier", "e"), ("Refuser", "r")]
        if reply and not payload.get("suspicious") and len(reply) <= 2500:
            # Accepter seulement si la reponse entiere est visible ici.
            buttons.insert(0, ("Accepter", "a"))
        keyboard = [[{"text": t, "callback_data": f"{k}:{proposal_id}"} for t, k in buttons]]
        # Texte brut (pas de parse_mode) : le contenu recu ne peut pas creer de lien deguise.
        await self.telegram(
            "sendMessage",
            chat_id=chat_id,
            text="\n".join(lines),
            reply_markup={"inline_keyboard": keyboard},
            link_preview_options={"is_disabled": True},
        )
        self.store.mark_sent(proposal_id, chat_id)
        return True

    async def handle(self, update: dict) -> None:
        if "callback_query" in update:
            await self._button(update["callback_query"])
        elif "message" in update:
            await self._message(update["message"])

    async def _say(self, chat_id: int, text: str, **extra) -> None:
        await self.telegram("sendMessage", chat_id=chat_id, text=text, **extra)

    async def _decide(self, chat_id: int, proposal_id: str, action: str, body: dict) -> None:
        user_id = self.store.user_of(chat_id)
        status = await self.suggestions(
            f"/suggestions/{proposal_id}/{action}", service_token(user_id), body
        )
        logger.info("decision proposal_id=%s action=%s code=%s", proposal_id, action, status)
        await self._say(
            chat_id,
            ANSWERS[action] if status == 200 else ERRORS.get(status, "Echec, utilisez l'application."),
        )

    async def _button(self, query: dict) -> None:
        await self.telegram("answerCallbackQuery", callback_query_id=query.get("id"))
        chat_id = ((query.get("message") or {}).get("chat") or {}).get("id")
        kind, _, proposal_id = str(query.get("data", "")).partition(":")
        # Seul le chat lie, pour une proposition qui lui a ete envoyee, peut decider.
        if self.store.user_of(chat_id) is None or not _is_uuid(proposal_id):
            return
        if not self.store.was_sent_to(proposal_id, chat_id):
            return
        if kind == "a":
            await self._decide(chat_id, proposal_id, "accept", {})
        elif kind == "r":
            await self._decide(chat_id, proposal_id, "reject", {})
        elif kind == "e":
            self.store.start_edit(chat_id, proposal_id)
            await self._say(
                chat_id,
                "Ecrivez votre reponse (ou /annuler). Elle sera envoyee telle quelle.",
                reply_markup={"force_reply": True},
            )

    async def _message(self, message: dict) -> None:
        chat = message.get("chat") or {}
        chat_id, text = chat.get("id"), str(message.get("text") or "").strip()
        if chat.get("type") != "private" or not text:
            return
        if text.startswith("/start "):
            linked = self.store.link(text.split(maxsplit=1)[1], chat_id)
            await self._say(
                chat_id,
                "Notifications activees." if linked else
                "Lien expire ou deja utilise. Refaites-le depuis l'application.",
            )
            return
        if self.store.user_of(chat_id) is None:
            await self._say(chat_id, "Activez les notifications depuis l'application.")
            return
        proposal_id = self.store.take_edit(chat_id)
        if text == "/annuler":
            await self._say(chat_id, "Modification annulee.")
        elif proposal_id:
            await self._decide(chat_id, proposal_id, "edit", {"text": text[:5000]})


def _is_uuid(value: str) -> bool:
    try:
        uuid.UUID(value)
    except ValueError:
        return False
    return True
