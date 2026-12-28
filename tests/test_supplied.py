"""Recipes from other skills, over the bus."""
import pytest
from ovos_bus_client.message import Message

import ovos_skill_recipe_helper as module
from conftest import make_skill

BASICS = "ovos-skill-kitchen-basics.emkay-voice"
PANCAKES = {"title": "Pandekager", "names": ["Pandekager", "pandekage"], "serves": "4", "time": "40 min.",
            "ingredients": ["250 g hvedemel", "5 dl mælk", "3 æg"], "steps": ["Pisk.", "Steg."]}


@pytest.fixture(autouse=True)
def nobody_else():
    module._supplied.clear()
    yield
    module._supplied.clear()


def supply(skill, recipes, lang="da-DK"):
    skill.handle_supplied(Message(module.PROVIDER_RECIPES, {"skill_id": BASICS, "lang": lang, "recipes": recipes}))


def test_asks_at_start(tmp_path):
    skill = make_skill(tmp_path, "da-dk")
    assert skill.bus.last(module.PROVIDER_PING).data == {"lang": "da-dk"}


def test_a_supplied_recipe_is_found_and_cooked(tmp_path):
    skill = make_skill(tmp_path, "da-dk")
    supply(skill, {"da-DK/pancakes": PANCAKES})
    assert module.resolve("pandekager", "da-DK") == (BASICS, "da-DK/pancakes")
    assert module.resolve("en pandekage", "da-DK") == (BASICS, "da-DK/pancakes")
    assert module.is_exact("opskrift på pandekage", "da-DK")
    skill.handle_recipe(Message("x", {"dish": "pandekager"}))
    assert "250 g hvedemel" in skill.spoken[0] and "Pisk." in skill.spoken[1]
    skill.handle_next_step(Message("x"))
    assert "Steg." in skill.spoken[-1]
    skill._recipe = None         # after a restart it is found again
    skill.handle_ingredients(Message("x"))
    assert "3 æg" in skill.spoken[-1]


def test_part_of_a_name_is_left_to_the_cookbooks(tmp_path):
    skill = make_skill(tmp_path, "da-dk")
    before = module.resolve("kage", "da-DK")
    supply(skill, {"da-DK/pancakes": PANCAKES})
    assert module.resolve("kage", "da-DK") == before


def test_only_in_its_own_language(tmp_path):
    skill = make_skill(tmp_path, "da-dk")
    supply(skill, {"da-DK/pancakes": PANCAKES})
    assert (module.resolve("pandekager", "sv-SE") or ("",))[0] != BASICS


def test_my_own_recipe_comes_first(tmp_path):
    folder = tmp_path / "mine"
    folder.mkdir()
    (folder / "p.md").write_text("# Pandekager\n\n- 1 æg\n\n1. Steg.\n", encoding="utf-8")
    skill = make_skill(tmp_path, "da-dk", {"folders": str(folder)})
    supply(skill, {"da-DK/pancakes": PANCAKES})
    assert module.resolve("pandekager", "da-DK")[0] == module.MY
    module.set_my({})


def test_the_teacher_gets_it_like_any_other(tmp_path):
    skill = make_skill(tmp_path, "da-dk")
    supply(skill, {"da-DK/pancakes": PANCAKES})
    skill.handle_bus_search(Message(module.SEARCH, {"query": "pandekager", "lang": "da-DK"}))
    first = skill.bus.last(module.SEARCH + ".response").data["results"][0]
    assert first == {"source": BASICS, "key": "da-DK/pancakes", "title": "Pandekager"}
    skill.handle_bus_get(Message(module.GET, dict(first, lang="da-DK")))
    got = skill.bus.last(module.GET + ".response").data
    assert got["steps"] == ["Pisk.", "Steg."] and got["servings"] == "4" and got["notice"] is None


def test_start_over_the_bus(tmp_path):
    skill = make_skill(tmp_path, "da-dk")
    supply(skill, {"da-DK/pancakes": PANCAKES})
    skill.handle_bus_start(Message(module.START, {"source": BASICS, "key": "da-DK/pancakes", "lang": "da-DK"}))
    assert skill.bus.last(module.START + ".response").data == {"ok": True} and skill.spoken
    skill.handle_bus_start(Message(module.START, {"source": BASICS, "key": "nothing"}))
    assert skill.bus.last(module.START + ".response").data["ok"] is False


def test_the_skill_stops(tmp_path):
    skill = make_skill(tmp_path, "da-dk")
    supply(skill, {"da-DK/pancakes": PANCAKES})
    skill.handle_recipe(Message("x", {"dish": "pandekager"}))
    skill.handle_supplier_gone(Message(module.PROVIDER_GONE, {"skill_id": BASICS}))
    assert (module.resolve("pandekager", "da-DK") or ("",))[0] != BASICS
    skill.handle_next_step(Message("x"))      # was being cooked: said, not a crash
    assert skill.spoken[-1] == module.text("da-dk", "not_cooking.dialog")


def test_nonsense_is_left_out(tmp_path):
    skill = make_skill(tmp_path, "da-dk")
    supply(skill, {"a": {"title": "No steps", "ingredients": ["1 egg"]}, "b": PANCAKES})
    assert list(module.recipes(BASICS)) == ["b"]
    for data in ({}, {"skill_id": "da-dk", "recipes": {"b": PANCAKES}}, {"skill_id": "x", "recipes": "no"}):
        skill.handle_supplied(Message(module.PROVIDER_RECIPES, data))
    assert list(module._supplied) == [BASICS]
