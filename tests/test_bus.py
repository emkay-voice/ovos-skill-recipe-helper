"""The cooking teacher talks to the recipe helper over the bus (#12)."""
from conftest import Message, make_skill, module, msg

TEACHER = "ovos-skill-cooking-teacher.emkay-voice"


def start(skill, mode=None):
    skill.bus.companion = {"skill_id": TEACHER, "mode": mode} if mode else None
    skill.handle_recipe(msg("recipe for bobotie", "en-us", dish="bobotie"))


def test_no_teacher_as_before(skill):
    start(skill)
    assert skill.spoken[1].endswith("Say next step when you're ready.")
    assert skill.bus.last(module.TOGETHER) is None


def test_plain_as_before(skill):
    start(skill, "plain")
    assert skill.spoken[1].endswith("Say next step when you're ready.")


def test_ask_offers_cooking_it_together(skill):
    start(skill, "ask")
    assert skill.spoken[1].endswith("Or say let's cook it together.")


def test_together_hands_it_to_the_teacher(skill):
    start(skill, "together")
    assert skill.spoken == []
    together = skill.bus.last(module.TOGETHER)
    assert together.data == {"source": "en-us", "key": "Cookbook:Bobotie", "lang": "en-us", "step": 0}
    assert together.context["destination"] == [TEACHER]


def ask(skill, name, data):
    skill.bus.emitted.clear()
    getattr(skill, name)(Message("q", data))
    return skill.bus.emitted[-1].data


def test_search_and_get(skill):
    results = ask(skill, "handle_bus_search", {"query": "pancakes", "lang": "en-us"})["results"]
    assert results[0]["title"] == "Corn Pancakes" and len(results) > 1
    recipe = ask(skill, "handle_bus_get", {"source": "en-us", "key": "Cookbook:Bobotie", "lang": "en-us"})
    assert recipe["title"] == "Bobotie" and recipe["steps"] and recipe["notice"] is None
    # another cookbook, no translated cookbook to be had: the original, and why
    recipe = ask(skill, "handle_bus_get", {"source": "en-us", "key": "Cookbook:Bobotie", "lang": "da-dk"})
    assert "engelsk" in recipe["notice"]
    assert ask(skill, "handle_bus_get", {"source": "en-us", "key": "nope"})["error"]


def test_current_and_position(skill):
    assert ask(skill, "handle_bus_current", {}) == {}
    start(skill)
    assert ask(skill, "handle_bus_current", {}) == {"source": "en-us", "key": "Cookbook:Bobotie",
                                                    "lang": "en-us", "step": 0}
    skill.handle_bus_position(Message(module.POSITION, {"source": "en-us", "key": "Cookbook:Bobotie",
                                                        "lang": "en-us", "step": 2, "by": TEACHER}))
    skill.spoken.clear()
    skill.handle_next_step(msg())
    assert skill.spoken == []      # the teacher goes on, not the recipe helper
    together = skill.bus.last(module.TOGETHER)
    assert together.data["step"] == 3 and together.context["destination"] == [TEACHER]
