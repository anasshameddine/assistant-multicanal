from app.llm import PROMPT_VERSION, build_system_prompt, prompt_version
from app.reply_rules import SHORT, instructions


def test_tags_become_fixed_sentences():
    assert instructions(["too_long", "slow", "inconnu"]) == [SHORT]
    assert instructions(["too_long", "too_short"]) == []


def test_rules_change_the_prompt_and_its_version():
    assert build_system_prompt("") == build_system_prompt("", [])
    assert SHORT in build_system_prompt("Professeur", [SHORT])
    assert prompt_version() == PROMPT_VERSION
    assert prompt_version([SHORT]) != PROMPT_VERSION
