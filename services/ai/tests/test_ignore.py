from app.ignore import IgnoreBody, apply_ignore
from app.triage_rules import triage

MESSAGE = triage("Sara <sara@example.com>", "Devis", "Bonjour, quel est votre tarif ?")


def test_ignored_contact_gets_no_reply():
    rules = IgnoreBody(contacts=["  SARA@example.com "]).model_dump()
    result = apply_ignore(MESSAGE, "Sara <sara@example.com>", rules)
    assert result.needs_reply is False and result.urgency == "low"


def test_ignored_category_gets_no_reply():
    rules = {"categories": ["demande_devis"]}
    assert apply_ignore(MESSAGE, "autre@example.com", rules).needs_reply is False


def test_other_messages_are_untouched():
    rules = IgnoreBody(contacts=["a"], categories=["inconnue"]).model_dump()
    assert rules == {"contacts": [], "categories": []}
    assert apply_ignore(MESSAGE, "Sara <sara@example.com>", rules) is MESSAGE


def test_metrics_are_exposed_in_prometheus_format():
    import asyncio

    from app import main

    main.app.state.stats = {"processed": 3}
    assert 'assistant_ai_messages_total{result="processed"} 3' in asyncio.run(main.metrics())
