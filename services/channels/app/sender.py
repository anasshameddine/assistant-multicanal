"""Ecoute decision.made et envoie la reponse acceptee. Au plus un envoi par proposition."""

import base64
import json
import logging
import uuid

import httpx
from sqlalchemy.exc import IntegrityError

from telethon import errors as telegram_errors

from app import broker, gmail_reader, gmail_sender, telegram
from app.crypto import decrypt_json
from app.db import SessionLocal
from app.events import Event
from app.models import ConnectedAccount, SentReply

QUEUE_NAME = "channels.decision_made"

log = logging.getLogger("channels.sender")


async def _publish(exchange, routing_key: str, proposal_id: uuid.UUID, correlation_id: str) -> None:
    event = Event(
        id=uuid.uuid5(proposal_id, routing_key),
        type=routing_key,
        correlation_id=correlation_id,
        payload={"proposal_id": str(proposal_id)},
    )
    await broker.publish(exchange, routing_key, event)


async def handle_decision(exchange, event: dict) -> None:
    payload = event.get("payload") or {}
    if payload.get("decision") not in ("accepted", "edited"):
        return
    proposal_id = uuid.UUID(str(payload["proposal_id"]))
    correlation_id = str(event.get("correlation_id") or "")

    async with SessionLocal() as session:
        account = await session.get(ConnectedAccount, uuid.UUID(str(payload["account_id"])))
        # Le compte doit appartenir a l'utilisateur qui a valide.
        if (
            account is None
            or str(account.user_id) != str(payload.get("user_id"))
            or account.channel not in ("gmail", "telegram")
            or account.channel != payload.get("channel", "gmail")
            or account.status != "active"
        ):
            log.warning("envoi impossible proposal_id=%s cause=compte", proposal_id)
            await _publish(exchange, "reply.failed", proposal_id, correlation_id)
            return

        # La trace est ecrite AVANT l'envoi : un doublon de l'evenement est ignore.
        session.add(SentReply(proposal_id=proposal_id))
        try:
            await session.commit()
        except IntegrityError:
            await session.rollback()
            log.info("envoi deja traite proposal_id=%s", proposal_id)
            return

        attachment = payload.get("attachment")
        if account.channel == "telegram":
            sent = await _send_telegram(account, payload, proposal_id)
            if sent is None:
                return  # resultat inconnu : jamais de renvoi automatique
            if not sent:
                await session.delete(await session.get(SentReply, proposal_id))
                await session.commit()
                await _publish(exchange, "reply.failed", proposal_id, correlation_id)
                return
            log.info("reponse envoyee proposal_id=%s", proposal_id)
            await _publish(exchange, "reply.sent", proposal_id, correlation_id)
            return

        try:
            refresh_token = decrypt_json(account.credentials_encrypted)["refresh_token"]
            raw = gmail_sender.build_reply(
                str(payload.get("to", "")),
                str(payload.get("subject", "")),
                str(payload.get("text") or ""),
                payload.get("message_id_header"),
                attachment,
            )
            async with httpx.AsyncClient(timeout=60 if attachment else 15) as client:
                token = await gmail_reader.refresh_access_token(client, refresh_token)
                send = gmail_sender.send_with_file if attachment else gmail_sender.send
                try:
                    await send(client, token, raw, payload.get("thread_id"))
                except httpx.HTTPStatusError as exc:
                    if exc.response.status_code >= 500:
                        raise _Unknown from exc
                    raise
                except httpx.HTTPError as exc:
                    raise _Unknown from exc
        except _Unknown:
            # Le message est peut-etre parti : on ne le renvoie jamais automatiquement.
            log.error("envoi au resultat inconnu proposal_id=%s", proposal_id)
            return
        except Exception as exc:  # noqa: BLE001
            # Rien n'est parti : la proposition redevient validable.
            log.warning("envoi refuse proposal_id=%s erreur=%s", proposal_id, type(exc).__name__)
            await session.delete(await session.get(SentReply, proposal_id))
            await session.commit()
            await _publish(exchange, "reply.failed", proposal_id, correlation_id)
            return

    log.info("reponse envoyee proposal_id=%s", proposal_id)
    await _publish(exchange, "reply.sent", proposal_id, correlation_id)


async def _send_telegram(account, payload: dict, proposal_id: uuid.UUID) -> bool | None:
    """True envoye, False rien n'est parti, None resultat inconnu."""
    try:
        client = await telegram.client_for(account)
        chat_id = int(payload["thread_id"])
        attachment = payload.get("attachment")
        if attachment:
            attachment = (str(attachment["name"]), base64.b64decode(attachment["content"], validate=True))
        await telegram.person(client, chat_id)
    except Exception as exc:  # noqa: BLE001
        log.warning("envoi refuse proposal_id=%s erreur=%s", proposal_id, type(exc).__name__)
        return False
    try:
        await telegram.send(client, chat_id, str(payload.get("text") or ""), attachment)
    except telegram_errors.RPCError as exc:
        # Refus explicite de Telegram. Un texte en plusieurs messages peut etre parti en partie.
        log.warning("envoi refuse proposal_id=%s erreur=%s", proposal_id, type(exc).__name__)
        single = len(str(payload.get("text") or "")) <= telegram.MAX_CAPTION or not attachment
        return False if single and len(str(payload.get("text") or "")) <= telegram.MAX_MESSAGE else None
    except Exception:  # noqa: BLE001
        log.error("envoi au resultat inconnu proposal_id=%s", proposal_id)
        return None
    return True


class _Unknown(Exception):
    """Delai depasse ou erreur serveur pendant l'envoi."""


async def start_consumer(channel, exchange) -> None:
    queue = await channel.declare_queue(QUEUE_NAME, durable=True)
    await queue.bind(exchange, routing_key="decision.made")

    async def handle(message) -> None:
        async with message.process(requeue=False):
            try:
                await handle_decision(exchange, json.loads(message.body))
            except (ValueError, KeyError):
                log.warning("decision illisible, ignoree")

    await queue.consume(handle)
