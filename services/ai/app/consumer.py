import json
import logging

from app import broker
from app.ignore import apply_ignore, load_ignore
from app.db import SessionLocal
from app.llm import prompt_version
from app.model import apply_model, load_model
from app.profile import load_profile
from app.proposals import build_proposal
from app.reply_rules import load_rules, store_rules
from app.triage_rules import triage

QUEUE_NAME = "ai.message_received"
ROUTING_KEY = "message.received"
RULES_QUEUE = "ai.feedback_updated"
RULES_KEY = "feedback.updated"

logger = logging.getLogger("ai.consumer")


async def start_consumer(channel, exchange, stats: dict) -> None:
    await channel.set_qos(prefetch_count=1)
    queue = await channel.declare_queue(QUEUE_NAME, durable=True)
    await queue.bind(exchange, routing_key=ROUTING_KEY)

    async def handle(message) -> None:
        # Ack a la sortie du bloc ; en cas d'exception : rejet sans remise en file.
        async with message.process(requeue=False):
            try:
                event = json.loads(message.body)
            except ValueError:
                stats["rejected"] += 1
                logger.warning("Evenement illisible, ignore")
                return

            payload = event.get("payload")
            if not isinstance(payload, dict):
                payload = {}
            result = triage(
                str(payload.get("sender", "")),
                str(payload.get("subject", "")),
                str(payload.get("body", "")),
            )
            model = load_model()
            version = str((model or {}).get("version", "regles"))
            result = apply_model(
                result,
                str(payload.get("sender", "")),
                str(payload.get("subject", "")),
                str(payload.get("body", "")),
                model,
            )
            result = apply_ignore(
                result, str(payload.get("sender", "")), await load_ignore(payload.get("user_id"))
            )

            # Jamais de contenu de message dans les logs : identifiants et resultat seulement.
            logger.info(
                "triage id=%s modele=%s correlation_id=%s needs_reply=%s urgency=%s category=%s suspicious=%s uncertain=%s",
                event.get("id"),
                version,
                event.get("correlation_id"),
                result.needs_reply,
                result.urgency,
                result.category,
                result.suspicious,
                result.uncertain,
            )
            stats["processed"] += 1

            profile = await load_profile(payload.get("user_id"), payload.get("channel"))
            rules = await load_rules(payload.get("user_id"), payload.get("channel"))
            proposal = await build_proposal(
                event, result, profile=profile, triage_version=version, rules=rules
            )
            await broker.publish(exchange, proposal.type, proposal)
            status = proposal.payload["generation_status"]
            if status != "no_reply_needed":
                stats[status] = stats.get(status, 0) + 1
            logger.info(
                "proposition publiee id=%s correlation_id=%s statut=%s modele=%s consigne=%s",
                proposal.id,
                proposal.correlation_id,
                proposal.payload["generation_status"],
                proposal.payload["model"],
                prompt_version(rules),
            )

    await queue.consume(handle)

    rules_queue = await channel.declare_queue(RULES_QUEUE, durable=True)
    await rules_queue.bind(exchange, routing_key=RULES_KEY)

    async def handle_rules(message) -> None:
        async with message.process(requeue=False):
            try:
                payload = json.loads(message.body)["payload"]
            except (ValueError, KeyError, TypeError):
                logger.warning("Evenement illisible, ignore")
                return
            async with SessionLocal() as session:
                applied = await store_rules(session, payload)
            logger.info("consignes mises a jour applique=%s", applied)

    await rules_queue.consume(handle_rules)
