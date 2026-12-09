"""Shared fixtures. The package is installed (pip install -e .), so it is
imported as ovos_skill_recipe_helper."""
import sys
from pathlib import Path
from unittest.mock import MagicMock

# the tests import their helpers from here (pytest runs in importlib mode)
sys.path.insert(0, str(Path(__file__).resolve().parent))

import pytest  # noqa: E402
from ovos_bus_client.message import Message  # noqa: E402

import ovos_skill_recipe_helper as module  # noqa: E402

RecipeHelper = module.RecipeHelper


class FakeGui(dict):
    """The GUI: remembers what was set and which pages were shown."""

    def __init__(self):
        super().__init__()
        self.shown = []

    def show_page(self, page, **kwargs):
        self.shown.append((page, dict(self), kwargs))


class FakeBus:
    """The bus: remembers what was emitted; a cooking teacher answers the
    ping when the test gives one (bus.companion = {"mode": ..., ...})."""

    def __init__(self):
        self.emitted = []
        self.companion = None

    def emit(self, message):
        self.emitted.append(message)

    def wait_for_response(self, message, reply_type=None, timeout=None):
        self.emitted.append(message)
        if self.companion is not None and message.msg_type == module.COMPANION_PING:
            return Message(module.COMPANION_PONG, self.companion)
        return None

    def on(self, *a, **k):
        pass

    def last(self, msg_type):
        return next((m for m in reversed(self.emitted) if m.msg_type == msg_type), None)


def make_skill(tmp_path, lang="en-us", settings=None):
    # the device's language; settings and their callback as plain attributes
    helper = type("Helper", (RecipeHelper,), {"lang": lang, "settings": None, "settings_change_callback": None})
    s = helper.__new__(helper)
    s.log = MagicMock()
    s.status = MagicMock()
    s.skill_id = "ovos-skill-recipe-helper.test"
    s._bus = FakeBus()
    s.settings = dict(settings or {})
    s.add_event = MagicMock()
    s.schedule_repeating_event = MagicMock()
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


def offline(*args):
    raise OSError("no network in the tests")


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """No cookbook is fetched in the tests unless a test gives one."""
    monkeypatch.setattr(module, "_fetch", offline)
    module._cookbooks.clear()
    module._failed.clear()
    yield
    module._cookbooks.clear()
    module._failed.clear()


@pytest.fixture
def skill(tmp_path):
    return make_skill(tmp_path)


def msg(utterance=None, lang="en-us", **data):
    m = MagicMock()
    m.data = {"lang": lang, **data}
    if utterance is not None:
        m.data["utterances"] = [utterance]
    return m
