"""My own cookbook (#13): mum's buns next to the Wikibooks cookbooks."""
import base64
import json

from conftest import Message, make_skill, module, msg
from ovos_skill_recipe_helper import my_cookbook

BUNS = """# Mormors boller

- 50 g gær
- 5 dl mælk
- 1 kg hvedemel
- 2 æg

1. Lun mælken.
2. Rør gæren ud i mælken.
3. Ælt melet og æggene i.
"""

PUDDING = """Julegrød
Ingredienser:
3 dl grødris
1 l sødmælk

Sådan gør du:
Kom risene i en gryde. Kog dem i mælken i 40 minutter.
"""


def test_markdown_bullets_and_numbers():
    r = my_cookbook.parse_text(BUNS, "boller.md")
    assert r == {"title": "Mormors boller", "ingredients": ["50 g gær", "5 dl mælk", "1 kg hvedemel", "2 æg"],
                 "steps": ["Lun mælken.", "Rør gæren ud i mælken.", "Ælt melet og æggene i."]}


def test_plain_text_under_headings():
    r = my_cookbook.parse_text(PUDDING, "grod.txt")
    assert r["title"] == "Julegrød"
    assert r["ingredients"] == ["3 dl grødris", "1 l sødmælk"]
    assert r["steps"] == ["Kom risene i en gryde.", "Kog dem i mælken i 40 minutter."]


def test_json_one_or_many():
    one = json.dumps({"title": "A", "ingredients": ["x"], "steps": ["y"]})
    assert my_cookbook.parse_json(one, "a.json") == {"a.json": {"title": "A", "ingredients": ["x"], "steps": ["y"]}}
    many = json.dumps([{"title": "B", "ingredients": ["x"], "steps": ["y"]}, {"title": "no steps"}])
    assert list(my_cookbook.parse_json(many, "b.json")) == ["b.json#1"]


def test_a_text_without_a_recipe():
    assert my_cookbook.parse_text("Just a note to myself.", "note.txt") is None


def test_found_first_and_read_as_written(tmp_path):
    folder = tmp_path / "opskrifter"
    folder.mkdir()
    (folder / "boller.md").write_text(BUNS, encoding="utf-8")
    skill = make_skill(tmp_path / "skill", "da-dk", settings={"folders": str(folder)})
    assert module.resolve("boller", "da-dk")[0] == module.MY
    skill.handle_recipe(msg("opskrift på mormors boller", "da-dk", dish="mormors boller"))
    assert skill.spoken[0] == "Til Mormors boller skal du bruge: 50 g gær, 5 dl mælk, 1 kg hvedemel, 2 æg."
    # read as written in every language - never translated
    read, _, notice = module.prepare(module.MY, "0:boller.md", "fr-fr")
    assert read["steps"][0] == "Lun mælken." and notice is None


def test_what_can_i_make_with_finds_mine_too(tmp_path):
    folder = tmp_path / "opskrifter"
    folder.mkdir()
    (folder / "boller.md").write_text(BUNS, encoding="utf-8")
    make_skill(tmp_path / "skill", "da-dk", settings={"folders": str(folder)})
    _, _, found = module.suggest("gær og mælk", "da-dk")
    assert found[0] == (module.MY, "0:boller.md")


def upload(skill, name, data, upload_id="u1"):
    blob = base64.b64encode(data.encode("utf-8")).decode()
    skill.handle_mine_upload(Message(module.MINE_UPLOAD, {"upload": upload_id, "name": name, "part": 0,
                                                          "parts": 1, "data": blob}))
    return skill.bus.last(f"{module.MINE_UPLOAD}.response").data


def test_upload_list_and_delete(tmp_path):
    skill = make_skill(tmp_path, "da-dk")
    data = upload(skill, "boller.md", BUNS)
    assert [r["title"] for r in data["recipes"]] == ["Mormors boller"] and data["recipes"][0]["uploaded"]
    assert (tmp_path / "my-recipes" / "boller.md").exists()
    key = data["recipes"][0]["key"]
    skill.handle_mine_delete(Message(module.MINE_DELETE, {"key": key}))
    assert skill.bus.last(f"{module.MINE_DELETE}.response").data["recipes"] == []
    assert not (tmp_path / "my-recipes" / "boller.md").exists()


def test_an_upload_without_a_recipe_or_of_the_wrong_kind(tmp_path):
    skill = make_skill(tmp_path)
    assert upload(skill, "note.txt", "Just a note.")["error"] == "recipes.err.none"
    assert upload(skill, "virus.exe", "MZ", "u2")["error"] == "recipes.err.kind"


def test_a_folder_of_my_own_is_not_deleted_here(tmp_path):
    folder = tmp_path / "opskrifter"
    folder.mkdir()
    (folder / "boller.md").write_text(BUNS, encoding="utf-8")
    skill = make_skill(tmp_path / "skill", "da-dk", settings={"folders": str(folder)})
    skill.handle_mine_delete(Message(module.MINE_DELETE, {"key": "0:boller.md"}))
    assert skill.bus.last(f"{module.MINE_DELETE}.response").data["error"] == "recipes.err.notmine"
    assert (folder / "boller.md").exists()


def test_sources_are_saved_and_read(tmp_path):
    folder = tmp_path / "opskrifter"
    folder.mkdir()
    (folder / "grod.txt").write_text(PUDDING, encoding="utf-8")
    skill = make_skill(tmp_path / "skill", "da-dk")
    skill.handle_mine_sources(Message(module.MINE_SOURCES, {"folders": [str(folder)], "urls": ""}))
    data = skill.bus.last(f"{module.MINE_SOURCES}.response").data
    assert skill.settings["folders"] == str(folder)
    assert [r["title"] for r in data["recipes"]] == ["Julegrød"]
    skill.handle_mine_sources(Message(module.MINE_SOURCES, {"urls": "ftp://nope"}))
    assert skill.bus.last(f"{module.MINE_SOURCES}.response").data["error"] == "recipes.err.url"


def test_a_url_is_kept_when_it_cannot_be_fetched_again(tmp_path, monkeypatch):
    import requests

    class Answer:
        content = BUNS.encode("utf-8")

        def raise_for_status(self):
            pass

    monkeypatch.setattr(requests, "get", lambda *a, **k: Answer())
    skill = make_skill(tmp_path, "da-dk", settings={"urls": "https://example.org/boller.md"})
    assert module.resolve("mormors boller", "da-dk") == (module.MY, "url:https://example.org/boller.md")

    def offline(*a, **k):
        raise OSError("offline")

    monkeypatch.setattr(requests, "get", offline)
    skill.rescan()
    assert module.resolve("mormors boller", "da-dk")[0] == module.MY
