"""Shared fixtures. The package is installed (pip install -e .), so it is
imported as ovos_skill_recipe_helper."""
import sys
from pathlib import Path
from unittest.mock import MagicMock

# the tests import their helpers from here (pytest runs in importlib mode)
sys.path.insert(0, str(Path(__file__).resolve().parent))

import pytest  # noqa: E402

import ovos_skill_recipe_helper as module  # noqa: E402

RecipeHelper = module.RecipeHelper


class FakeGui(dict):
    """The GUI: remembers what was set and which pages were shown."""

    def __init__(self):
        super().__init__()
        self.shown = []

    def show_page(self, page, **kwargs):
        self.shown.append((page, dict(self), kwargs))


def make_skill(tmp_path, lang="en-us"):
    s = RecipeHelper.__new__(RecipeHelper)
    s.log = MagicMock()
    s.status = MagicMock()
    s.skill_id = "ovos-skill-recipe-helper.test"
    s._bus = MagicMock()
    s.file_system = MagicMock(path=str(tmp_path))
    s.gui = FakeGui()
    s.spoken = []
    s.speak = lambda text, *a, **k: s.spoken.append(text)
    s.speak_dialog = lambda name, data=None, *a, **k: s.spoken.append(
        module.text(module.norm_lang(lang), f"{name}.dialog", **(data or {})))

    def voc_match(utt, voc, lang=None, exact=False):
        words = module.texts(module.norm_lang(lang or "en-us"), f"{voc}.voc")
        utt = utt.lower().strip()
        return utt in words if exact else any(w in utt for w in words)

    s.voc_match = voc_match
    s.initialize()
    return s


@pytest.fixture
def skill(tmp_path, monkeypatch):
    monkeypatch.setattr(RecipeHelper, "lang", "en-us", raising=False)
    # no translator: as in Emkay, and never a model loaded in the tests
    monkeypatch.setattr(module, "_get_translator", lambda: None)
    module.prepare.cache_clear()
    return make_skill(tmp_path)


def msg(utterance=None, lang="en-us", **data):
    m = MagicMock()
    m.data = {"lang": lang, **data}
    if utterance is not None:
        m.data["utterances"] = [utterance]
    return m
