"""Every Emkay language has every text, with the same {fields}."""
import json
import re
from pathlib import Path

import pytest

from conftest import module

ROOT = Path(module.__file__).parent
#: Emkay's languages (emkay-voice/design's languages.json) have every text. Other
#: languages come one file at a time from OVOS Localize, so they may be partial.
EMKAY = ["ca-es", "da-dk", "de-de", "en-us", "es-es", "eu-es", "fr-fr", "gl-es", "it-it", "nb-no",
         "nl-nl", "pt-br", "pt-pt", "sv-se"]
FILES = sorted(p.name for p in (ROOT / "locale" / "en-us").iterdir())
FIELD = re.compile(r"\{(\w+)\}")


def test_every_emkay_language_is_there():
    assert set(EMKAY) <= set(module.known_langs())


@pytest.mark.parametrize("lang", EMKAY)
def test_every_file_with_the_same_fields(lang):
    for name in FILES:
        if name == "article.voc" and lang == "eu-es":     # Basque has no articles
            continue
        path = ROOT / "locale" / lang / name
        assert path.exists(), path
        if name.endswith((".dialog", ".intent")) or name == "question.voc":
            english = {f for line in module.texts("en-us", name) for f in FIELD.findall(line)}
            for line in module.texts(lang, name):
                assert set(FIELD.findall(line)) == english, (lang, name, line)


@pytest.mark.parametrize("lang", EMKAY)
def test_skill_json(lang):
    data = json.loads((ROOT / "locale" / lang / "skill.json").read_text(encoding="utf-8"))
    assert data["skill_id"] == "ovos-skill-recipe-helper.emkay-voice"
    assert data["license"] == "Apache-2.0" and data["author"] == "emkay-voice"
    assert "emkay" in data["tags"] and data["examples"]


@pytest.mark.parametrize("lang", EMKAY)
def test_the_examples_find_a_recipe_or_a_step(lang, skill):
    """The skill.json examples ask for a recipe the skill has, or name a step command."""
    data = json.loads((ROOT / "locale" / lang / "skill.json").read_text(encoding="utf-8"))
    recipe_examples = [e for e in data["examples"] if module.dish_in(e, lang)]
    assert recipe_examples, lang
    for example in recipe_examples:
        assert module.find(example, lang), (lang, example)
