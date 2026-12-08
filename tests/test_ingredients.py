"""What can I make with chicken, peas and oranges? (issue #1)"""
import pytest

from conftest import make_skill, module, msg


@pytest.mark.parametrize("said,lang,expected", [
    ("kylling, ærter og appelsin", "da-dk", ["chicken", "pea", "orange"]),
    ("chicken, peas and oranges", "en-us", ["chicken", "pea", "orange"]),
    ("Hähnchen und Erbsen", "de-de", ["chicken", "pea"]),
    ("poulet et petits pois", "fr-fr", ["chicken", "pea"]),
    ("kyckling och ärtor", "sv-se", ["chicken", "pea"]),
    ("kylling og erter", "nb-no", ["chicken", "pea"]),
    ("pollo e piselli", "it-it", ["chicken", "pea"]),
    ("pollo y guisantes", "es-es", ["chicken", "pea"]),
    ("frango e ervilhas", "pt-pt", ["chicken", "pea"]),
    ("frango e ervilhas", "pt-br", ["chicken", "pea"]),
    ("kip en erwten", "nl-nl", ["chicken", "pea"]),
    ("pollastre i pèsols", "ca-es", ["chicken", "pea"]),
    ("polo e chícharos", "gl-es", ["chicken", "pea"]),
    ("oilaskoa eta ilarrak", "eu-es", ["chicken", "pea"]),
])
def test_ingredients_are_understood_in_every_language(said, lang, expected):
    known, unknown, found = module.suggest(said, lang)
    assert known == expected and not unknown
    assert len(found) == 3


def test_the_best_recipe_uses_them_all():
    _, _, found = module.suggest("chicken, peas and oranges", "en-us")
    assert module.title_in(*found[0], "en-us") == "Chicken with Orange, Spinach and Cherry Tomatoes"


def test_your_own_cookbook_first_when_equal():
    _, _, found = module.suggest("tomater og basilikum", "da-dk")
    assert all("asilikum" in module.title_in(*f, "da-dk") for f in found)


def test_what_is_not_an_ingredient():
    known, unknown, found = module.suggest("socks and a bicycle", "en-us")
    assert known == [] and found == []


def test_every_ingredient_has_a_name_in_every_cookbook_language():
    for concept, names in module._ingredients().items():
        for source in module.SOURCE_LANGS:
            assert names.get(source), (concept, source)


def test_the_skill_suggests_and_cooks_the_one_chosen(tmp_path, monkeypatch):
    monkeypatch.setattr(module, "_get_translator", lambda: None)
    skill = make_skill(tmp_path)
    asked = {}

    def ask_selection(options, dialog):
        asked["options"] = options
        return options[0]

    skill.ask_selection = ask_selection
    skill.handle_with_ingredients(msg(lang="en-us", ingredients="chicken, peas and oranges"))
    assert skill.spoken[0] == "With chicken, peas and oranges you could make"
    assert asked["options"][0] == "Chicken with Orange, Spinach and Cherry Tomatoes"
    assert skill.spoken[1].startswith("For Chicken with Orange, Spinach and Cherry Tomatoes you'll need:")
    assert skill.gui.shown[0][0] == "SYSTEM_ImageFrame"


def test_nothing_understood(skill):
    skill.handle_with_ingredients(msg(lang="en-us", ingredients="socks"))
    assert skill.spoken == ["I don't know socks as ingredients."]
