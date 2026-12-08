"""The recipe on the screen: the ingredients as cards, each step big."""
import re
from xml.etree import ElementTree

import pytest

from conftest import module
from ovos_skill_recipe_helper import screen


def recipe(source, key):
    return module.recipes(source)[key]


def _y_values(svg):
    return [float(y) for y in re.findall(r' y="([\d.]+)"', svg)]


@pytest.mark.parametrize("source", module.SOURCE_LANGS)
def test_every_card_is_valid_and_stays_on_the_card(source):
    for key, r in list(module.recipes(source).items())[:300]:
        for _, _, svg in screen.cards(r, "You'll need", ""):
            ElementTree.fromstring(svg)
            assert max(_y_values(svg)) <= screen.HEIGHT, key
        for i, step in enumerate(r["steps"]):
            svg = screen.step_card(r["title"], f"Step {i + 1}", step)
            ElementTree.fromstring(svg)
            assert max(_y_values(svg)) <= screen.HEIGHT, key


def test_a_long_list_goes_over_several_cards():
    r = {"title": "Lots", "ingredients": [f"{n} g of something" for n in range(40)], "steps": ["Mix."]}
    shown = screen.cards(r, "You'll need", "")
    assert len(shown) > 2
    assert sum(len(items) for part, items, _ in shown if part == "ingredients") == 40


def test_text_is_escaped():
    svg = screen.step_card("M&Ms <cookies>", "Step 1", "Add the M&Ms & stir < 2 min")
    ElementTree.fromstring(svg)


def test_the_skill_shows_an_svg_image(skill):
    skill.handle_recipe(type("M", (), {"data": {"lang": "en-us", "dish": "bobotie"}})())
    page, data, kwargs = skill.gui.shown[0]
    assert page == "SYSTEM_ImageFrame"
    assert data["image"].startswith("data:image/svg+xml;base64,")
    assert kwargs["override_idle"] == module.SCREEN_SECONDS
