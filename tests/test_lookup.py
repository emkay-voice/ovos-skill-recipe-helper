"""Finding a recipe: in its own cookbook first, then by its title
translated ahead of time, in every Emkay language."""
import pytest

from conftest import module, msg
from test_locale import EMKAY


def title(found, lang):
    return module.title_in(*found, module.norm_lang(lang))


@pytest.mark.parametrize("utterance", [
    "set intercom name to living room",   # ovos-skill-intercom
    "can you see my Sony TV",             # ovos-skill-network-scanner
    "how do i make a phone call",
    "how do i make money",
    "what do i need for my passport",
])
def test_the_fallback_declines_what_is_not_a_recipe(skill, utterance):
    """Issue #5: it used to say yes to anything."""
    assert skill.can_answer(msg(utterance)) is False


@pytest.mark.parametrize("utterance,lang", [
    ("how do i make pancakes", "en-us"),
    ("what do i need for carbonara", "en-us"),
    ("recipe for bobotie", "en-us"),
    ("hvordan laver jeg pandekager", "da-dk"),
    ("wie mache ich pfannkuchen", "de-de"),
    ("recette de bobotie", "fr-fr"),           # no French cookbook: the English one
    ("opskrift på kachumbari", "da-dk"),       # only in the English cookbook
])
def test_the_fallback_takes_a_real_recipe(skill, utterance, lang):
    assert skill.can_answer(msg(utterance, lang)) is True


@pytest.mark.parametrize("phrase,expected", [
    ("pancakes", "Corn Pancakes"),       # the dish as a word in a title
    ("carbonara", "Carbonara Pasta"),
    ("a cake", "Cola Cake"),             # article dropped
    ("bobotie", "Bobotie"),              # exact
])
def test_dish_names_find_a_recipe(phrase, expected):
    assert title(module.resolve(phrase, "en-us"), "en-us") == expected


def test_danish_and_german_compounds():
    assert title(module.resolve("pandekager", "da-dk"), "da-dk") == "Kikærtepandekage"
    assert title(module.resolve("pfannkuchen", "de-de"), "de-de") == "Eierpfannkuchen"


def test_your_own_cookbook_comes_first():
    """"pancakes" in English finds an English recipe, not the German
    Eierpfannkuchen whose title translates to exactly "Pancakes"."""
    assert module.resolve("pancakes", "en-us")[0] == "en-us"
    assert module.resolve("pandekager", "da-dk")[0] == "da-dk"


def test_a_dish_only_another_cookbook_has_is_found():
    assert module.resolve("kachumbari", "da-dk") == ("en-us", "Cookbook:Kachumbari")
    assert module.resolve("bobotie", "sv-se")[0] == "en-us"


def test_a_translated_title_finds_the_recipe():
    """Every language has every other cookbook's titles translated."""
    for lang in EMKAY:
        translated = module._titles(lang)
        assert translated, lang
        source, titles = next((s, t) for s, t in translated.items() if t)
        key, name = next(iter(titles.items()))
        assert module.resolve(name, lang) is not None, (lang, name)


def test_short_words_find_nothing():
    """"Eel" is no recipe's title, and as a word it would pick anything."""
    assert module.resolve("eel", "en-us") is None


def test_languages_are_matched_to_the_nearest():
    assert module.norm_lang("da-DK") == "da-dk"
    assert module.norm_lang("en-GB") == "en-us"
    assert module.norm_lang("pt") in ("pt-br", "pt-pt")


def test_a_question_may_put_the_dish_first():
    """Basque: "pizza nola egiten da"."""
    assert module.dish_in("pizza nola egiten da", "eu-es") == "pizza"
    assert module.dish_in("How do I make Pancakes?", "en-us") == "Pancakes"
    assert module.dish_in("what is the capital of france", "en-us") is None


def test_an_exact_recipe_wins_common_query(skill):
    answer, confidence = skill.handle_common_query("recipe for bobotie", "en-us")
    assert confidence == 1.0 and "Bobotie" in answer and "Step 1:" in answer
    answer, confidence = skill.handle_common_query("what do i need for pancakes", "en-us")
    assert confidence == 0.8       # Corn Pancakes: a guess
    assert skill.handle_common_query("what is the capital of france", "en-us") is None


def test_common_query_in_another_language_says_where_the_recipe_is(skill):
    answer, confidence = skill.handle_common_query("recette de bobotie", "fr-fr")
    assert "anglais" in answer and confidence == 0.6


def test_the_big_cookbooks_load_only_when_a_recipe_is_read():
    module._cookbook_file.cache_clear()
    module.title_indexes.cache_clear()
    module.resolve("bobotie", "fr-fr")
    assert module._cookbook_file.cache_info().currsize == 0


@pytest.mark.parametrize("dish,lang,source", [
    ("crêpes", "fr-fr", "fr-fr"),
    ("tortilla", "es-es", "es-es"),
    ("bitterballen", "nl-nl", "nl-nl"),
    ("tiramisù", "it-it", "it-it"),
    ("brigadeiro", "pt-br", "pt-br"),
    ("brigadeiro", "pt-pt", "pt-br"),     # the Brazilian cookbook is Portugal's own too
])
def test_the_new_cookbooks_are_their_languages_own(dish, lang, source):
    found = module.resolve(dish, lang)
    assert found[0] == source
    read, _, notice = module.prepare(*found, lang)
    assert read is not None and notice is None
