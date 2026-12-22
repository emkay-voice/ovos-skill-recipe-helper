"""A step at a time (issue #2), and where you are kept while you do
something else."""
import gzip
import json
import time

from conftest import make_skill, module, msg


def start(skill, dish="bobotie", lang="en-us"):
    skill.handle_recipe(msg(f"recipe for {dish}", lang, dish=dish))


def test_a_recipe_starts_with_what_you_need_and_step_one(skill):
    start(skill)
    need, first = skill.spoken
    assert need.startswith("For Bobotie you'll need:")
    assert first.startswith("Here's what to do. Step 1:") and first.endswith("Say next step when you're ready.")
    pages = [p for p, _, _ in skill.gui.shown]
    assert pages == ["SYSTEM_ImageFrame", "SYSTEM_ImageFrame"]   # ingredients, then step 1


def test_next_previous_and_again(skill):
    start(skill)
    skill.spoken.clear()
    skill.handle_next_step(msg())
    skill.handle_next_step(msg())
    skill.handle_previous_step(msg())
    skill.handle_repeat_step(msg())
    assert [s.split(":")[0] for s in skill.spoken] == ["Step 2", "Step 3", "Step 2", "Step 2"]


def test_the_last_step_and_beyond(skill):
    start(skill)
    steps = len(module.recipes("en-us")["Cookbook:Bobotie"]["steps"])
    for _ in range(steps - 1):
        skill.handle_next_step(msg())
    assert skill.spoken[-1].endswith("That was the last step. Enjoy your meal!")
    skill.handle_next_step(msg())
    assert skill.spoken[-1] == "That was the last step of Bobotie. Enjoy your meal!"


def test_where_you_are_survives_a_restart_and_an_hour(skill, tmp_path, monkeypatch):
    """An hour in the oven, a game in between, even a restart."""
    start(skill)
    skill.handle_next_step(msg())
    later = time.time() + 3600
    monkeypatch.setattr(module.time, "time", lambda: later)
    again = make_skill(tmp_path)
    again.handle_where(msg())
    assert again.spoken[0] == "You're at step 2 of %d of Bobotie." % len(
        module.recipes("en-us")["Cookbook:Bobotie"]["steps"])
    assert again.spoken[1].startswith("Step 2:")


def test_it_is_forgotten_after_a_while(skill, tmp_path, monkeypatch):
    start(skill)
    later = time.time() + (module.COOKING_HOURS + 1) * 3600
    monkeypatch.setattr(module.time, "time", lambda: later)
    skill.spoken.clear()
    skill.handle_next_step(msg())
    assert skill.spoken == ["You're not cooking anything with me right now. Ask me for a recipe."]


def test_the_ingredients_again(skill):
    start(skill)
    skill.spoken.clear()
    skill.handle_ingredients(msg())
    assert skill.spoken[0].startswith("For Bobotie you'll need:")


def test_plain_next_only_as_the_whole_sentence(skill):
    """Plain "next" goes on with the recipe - but "next song" is the music's."""
    start(skill)
    assert skill.converse(msg("next")) is True
    assert skill.spoken[-1].startswith("Step 2:")
    assert skill.converse(msg("next song")) is False
    assert skill.converse(msg("what time is it")) is False


def test_nothing_to_go_on_with(skill):
    assert skill.converse(msg("next")) is False
    skill.handle_next_step(msg())
    assert skill.spoken == ["You're not cooking anything with me right now. Ask me for a recipe."]


def test_a_recipe_in_danish(tmp_path):
    skill = make_skill(tmp_path, "da-dk")
    skill.handle_recipe(msg("opskrift på asparges med bacon", "da-dk", dish="asparges med bacon"))
    assert skill.spoken[0].startswith("Til Asparges med Bacon skal du bruge:")
    assert skill.spoken[1].startswith("Sådan gør du. Trin 1:")


def test_only_in_english_is_shown_and_stepped_through(tmp_path):
    """No translated cookbook to be had (no network the first time): it
    says so in your language and shows the recipe; the steps still go on,
    on the screen."""
    skill = make_skill(tmp_path, "da-dk")
    skill.handle_recipe(msg("opskrift på kachumbari", "da-dk", dish="kachumbari"))
    assert skill.spoken[0].startswith("Jeg har kun opskriften på") and "engelsk" in skill.spoken[0]
    skill.handle_next_step(msg())
    assert skill.spoken[-1].startswith("Trin 2 af")
    state = json.loads((tmp_path / "cooking.json").read_text())
    assert state["source"] == "en-us" and state["step"] == 1


def danish_cookbook():
    kachumbari = module.recipes("en-us")["Cookbook:Kachumbari"]
    return {"en-us": {"Cookbook:Kachumbari": {
        "title": "Kachumbari", "ingredients": ["2 TOMATER"] + kachumbari["ingredients"][1:],
        "steps": [f"TRIN {n}" for n, _ in enumerate(kachumbari["steps"], 1)]}}}


def test_the_translated_cookbook_is_fetched_once_and_read(tmp_path, monkeypatch):
    fetched = []

    def fetch(lang, version):
        fetched.append((lang, version))
        return gzip.compress(json.dumps(danish_cookbook()).encode())

    monkeypatch.setattr(module, "_fetch", fetch)
    monkeypatch.setattr(module, "_version", lambda: "0.2.0a2")
    skill = make_skill(tmp_path, "da-dk")
    skill.handle_recipe(msg("opskrift på kachumbari", "da-dk", dish="kachumbari"))
    assert skill.spoken[0].startswith("Til Kachumbari skal du bruge: 2 TOMATER")
    assert skill.spoken[1].startswith("Sådan gør du. Trin 1: TRIN 1")
    assert fetched == [("da-dk", "0.2.0a2")]
    assert (tmp_path / "cookbook_da-dk_0.2.0a2.json.gz").exists()
    # a restart: read from the skill's folder, not fetched again
    module._cookbooks.clear()
    again = make_skill(tmp_path, "da-dk")
    again.handle_next_step(msg())
    assert again.spoken[-1].startswith("Trin 2: TRIN 2")
    assert len(fetched) == 1


def test_a_failed_fetch_is_not_tried_again_at_once(tmp_path, monkeypatch):
    calls = []

    def fetch(lang, version):
        calls.append(lang)
        raise OSError("offline")

    monkeypatch.setattr(module, "_fetch", fetch)
    monkeypatch.setattr(module, "_version", lambda: "0.2.0a2")
    assert module.cookbook("fr-fr") is None
    assert module.cookbook("fr-fr") is None
    assert calls == ["fr-fr"]


def test_common_query_starts_cooking_along(skill):
    skill._cq_selected("recipe for bobotie", "...", "en-us")
    skill.handle_next_step(msg())
    assert skill.spoken[-1].startswith("Step 2:")


def test_ovos_core_is_told(skill):
    """ovos-core gives a sentence only to a skill that says it wants it (can_converse, a ConversationalSkill):
    a plain skill's answer is always no, and "next" never came."""
    from ovos_workshop.skills.converse import ConversationalSkill
    assert isinstance(skill, ConversationalSkill)
    assert skill.can_converse(msg("next")) is False          # nothing cooking
    start(skill)
    said = len(skill.spoken)
    assert skill.can_converse(msg("next")) is True and skill.can_converse(msg("next song")) is False
    assert len(skill.spoken) == said                         # asked, it does nothing yet
