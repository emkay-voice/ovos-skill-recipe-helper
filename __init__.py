# Copyright 2026 emkay-voice
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Recipe Helper: offline recipes from the Wikibooks cookbooks.

The recipes come with the skill (data/recipes_<lang>.json), from eight
Wikibooks cookbooks - English, Portuguese, French, Spanish, Italian, Dutch,
German and Danish, about 8,800 recipes - and a translated cookbook for every Emkay language, fetched
once for the language the device speaks (see READING IT IN YOUR LANGUAGE).

FINDING A RECIPE IN ANY LANGUAGE. Every recipe's title is translated
ahead of time into every Emkay language (data/titles_<lang>.json, made by
data/translate_titles.py), so "recette de bobotie" or "opskrift på
kachumbari" finds the English recipe. A language's index holds, in this
order: its own recipes, every other recipe's translated title, and every
other recipe's title as it is (a dish's name is often the same
everywhere). No translation happens to find a recipe - so finding one is
quick, in every language, also in the fallback's ping.

READING IT IN YOUR LANGUAGE. A recipe from your language's own cookbook is
read as it is. The others are read from your language's translated
cookbook (cookbooks/<lang>.json.gz, made ahead of time by
data/translate_recipes.py), fetched from GitHub the first time it is needed
and kept - no translator on the device. Where it can't be had, the skill
says it only has that recipe in English (or French, Danish ...) and shows it.

A STEP AT A TIME. The skill reads what you need and step 1, then waits for
"next step" (or "repeat", "previous", "the ingredients", "where was I?").
Where you are is kept on the device for a while, so an hour in the oven,
a game or some music in between doesn't lose it.

WHAT CAN I MAKE? "I have chicken, peas and oranges" finds the recipes
using most of them, from about 140 common ingredients whose names in every
Emkay language come from Wikidata (data/build_ingredients.py).

MY OWN COOKBOOK (#13, my_cookbook.py): recipe files in folders, uploaded on
the control-panel page or fetched from urls - found before all the others,
read as written, never translated.

RECIPES FROM OTHER SKILLS. A skill with recipes of its own (such as
ovos-skill-kitchen-basics) sends them over the bus; they are found right
after my own cookbook, by their exact names, and cooked like any other - see
PROVIDER_PING below and the README.

THE COOKING TEACHER (#12): over the bus it can search, get a recipe as it
would be read, and cook it together with you - see the message names
below and the README.

ON THE SCREEN (screen.py): the ingredients as a card, then each step big,
as it is read.

Unit conversion inside a recipe ("how many grams is 2 dl of flour") is
ovos-skill-convert's, not this skill's.
"""
import base64
import gzip
import json
import re
import threading
import time
from functools import lru_cache
from pathlib import Path

from ovos_bus_client.message import Message
from ovos_utils.parse import match_one
from ovos_workshop.decorators import common_query, fallback_handler, intent_handler
from ovos_workshop.skills.converse import ConversationalSkill
from ovos_workshop.skills.fallback import FallbackSkill

from . import my_cookbook
from .screen import cards, choices_card, step_card

SKILL_ROOT = Path(__file__).resolve().parent
DATA_DIR = SKILL_ROOT / "data"
LOCALE_DIR = SKILL_ROOT / "locale"

#: the cookbooks that come with the skill
SOURCE_LANGS = ("en-us", "da-dk", "de-de", "fr-fr", "pt-br", "es-es", "nl-nl", "it-it")
#: a language that reads another's cookbook as its own: the Portuguese
#: cookbook is Brazilian, and is read as it is in Portugal too
OWN = {"pt-pt": "pt-br"}
#: how a recipe's cookbook is named in the "only in English" sentence
ONLY_IN = {"en-us": "only_english", "da-dk": "only_danish", "de-de": "only_german",
           "fr-fr": "only_french", "pt-br": "only_portuguese", "es-es": "only_spanish",
           "nl-nl": "only_dutch", "it-it": "only_italian"}


def is_own(source, lang):
    """Is a cookbook read as it is in a language - its own, shared (OWN), my
    own cookbook, which is read as written in every language, or another
    skill's, which sends them in the language asked for?"""
    return source in (lang, MY) or source in _supplied or OWN.get(lang) == source

FUZZY_MATCH_THRESHOLD = 0.85
#: the bus, for the cooking teacher (#12): replies are <name>.response
COMPANION_PING = "ovos.recipe.companion.ping"    # {lang} -> pong {skill_id, mode}
COMPANION_PONG = "ovos.recipe.companion.pong"
SEARCH = "ovos.recipe.search"                    # {query, lang} -> {results: [{source, key, title}]}
GET = "ovos.recipe.get"                          # {source, key, lang} -> the recipe, as it is read
CURRENT = "ovos.recipe.current"                  # {} -> {source, key, lang, step} or {}
TOGETHER = "ovos.recipe.together"                # -> the teacher: {source, key, lang, step}
POSITION = "ovos.recipe.position"                # teacher -> {source, key, lang, step, by}
START = "ovos.recipe.start"                      # {source, key, lang} -> {ok}: cook this one
#: recipes from other skills: asked for at start and in a language not asked
#: for before; a skill also sends them by itself when it starts
PROVIDER_PING = "ovos.recipe.provider.ping"         # {lang}
PROVIDER_RECIPES = "ovos.recipe.provider.recipes"   # {skill_id, lang, recipes: {key: recipe}}
PROVIDER_GONE = "ovos.recipe.provider.gone"         # {skill_id}
#: how long a recipe waits for a cooking teacher to answer the ping (s)
COMPANION_WAIT = 0.5
#: my own cookbook's control-panel page (#13): replies are <name>.response
MINE_LIST = "ovos.recipe.mine.list"              # -> {recipes: [...], folders, urls}
MINE_UPLOAD = "ovos.recipe.mine.upload"          # a file in parts: {upload, name, part, parts, data}
MINE_DELETE = "ovos.recipe.mine.delete"          # {key} of an uploaded recipe -> as list
MINE_RESCAN = "ovos.recipe.mine.rescan"          # -> as list
MINE_SOURCES = "ovos.recipe.mine.sources"        # {folders, urls} -> as list
#: look for new and changed recipes of my own this often
RESCAN_MINUTES = 10
#: an upload whose parts stop coming is forgotten after this long (s)
UPLOAD_WAIT = 10 * 60

#: how long a card stays on the screen - long enough to cook by
SCREEN_SECONDS = 600
#: how long the skill remembers where you are in a recipe
COOKING_HOURS = 12

#: plural and compound endings per language, for "pancakes" -> "Corn
#: Pancakes" and "pandekager" -> "Kikærtepandekage". Languages that build
#: compounds find the dish at the end of a longer word too.
ENDINGS = {
    "en": ("s", "es"), "da": ("r", "er", "e"), "nb": ("r", "er", "e"),
    "sv": ("or", "ar", "er", "r"), "de": ("n", "en", "e", "er", "s"),
    "nl": ("s", "en"), "fr": ("s", "x"), "es": ("s", "es"), "pt": ("s", "es"),
    "ca": ("s", "es"), "gl": ("s", "es"), "it": (), "eu": ("ak", "a"),
}
COMPOUNDS = ("da", "nb", "sv", "de", "nl")


# --- languages and their texts ----------------------------------------

@lru_cache(maxsize=None)
def known_langs():
    return tuple(sorted(p.name for p in LOCALE_DIR.iterdir() if p.is_dir()))


@lru_cache(maxsize=None)
def norm_lang(lang):
    """The skill's own name for a language: "da-DK" -> "da-dk", and
    "en-GB" or "pt" to the nearest one the skill has ("en-us", "pt-pt")."""
    lang = (lang or "en-us").lower().replace("_", "-")
    if lang in known_langs():
        return lang
    primary = lang.split("-")[0]
    for known in known_langs():
        if known.split("-")[0] == primary:
            return known
    return lang


@lru_cache(maxsize=None)
def texts(lang, name):
    """The lines of locale/<lang>/<name>, without blanks and # comments."""
    path = LOCALE_DIR / lang / name
    if not path.exists():
        return ()
    lines = path.read_text(encoding="utf-8").splitlines()
    return tuple(line.strip() for line in lines if line.strip() and not line.startswith("#"))


def text(lang, name, **fields):
    """The first line of a dialog, filled in; English if the language
    lacks it."""
    lines = texts(lang, name) or texts("en-us", name)
    return lines[0].format(**fields) if lines else ""


# --- the cookbooks and the title index --------------------------------

#: my own cookbook (#13) - its recipes, and which use what ingredient
MY = "my"
_my = {"recipes": {}, "index": {}}
#: recipes from other skills: {skill_id: {lang: {key: recipe}}}
_supplied = {}


def recipes(source):
    """A cookbook: {key: recipe} - one of Wikibooks', my own, or another skill's."""
    if source == MY:
        return _my["recipes"]
    if source in _supplied:
        return {key: recipe for by_key in _supplied[source].values() for key, recipe in by_key.items()}
    return _cookbook_file(source)


@lru_cache(maxsize=None)
def _cookbook_file(source):
    """A Wikibooks cookbook (en-us, fr-fr ...). Loaded the first time it is
    needed, not at start - most devices never need them all."""
    path = DATA_DIR / f"recipes_{source}.json"
    if not path.exists():
        return {}
    with open(path, encoding="utf-8") as f:
        return json.load(f)


@lru_cache(maxsize=None)
def _titles(lang):
    """data/titles_<lang>.json: {source: {key: title in lang}}."""
    path = DATA_DIR / f"titles_{lang}.json"
    if not path.exists():
        return {}
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _source_titles(source):
    """{key: title} of a cookbook."""
    if source == MY:
        return {key: recipe["title"] for key, recipe in _my["recipes"].items()}
    return _file_titles(source)


@lru_cache(maxsize=None)
def _file_titles(source):
    """{key: title} of a Wikibooks cookbook, from the small data/titles.json,
    so the big recipe files load only when a recipe is read."""
    path = DATA_DIR / "titles.json"
    if path.exists():
        with open(path, encoding="utf-8") as f:
            return json.load(f).get(source, {})
    return {key: recipe["title"] for key, recipe in recipes(source).items()}


@lru_cache(maxsize=None)
def title_indexes(lang):
    """The titles a language can find, as tiers of {lowercased title:
    (source, key)}: its own cookbook's recipes, then the other cookbooks'
    titles translated, then their titles as they are (a dish's name is
    often the same everywhere). My own cookbook comes before them all. A
    recipe in your own language - one that can be read to you - is looked
    for first, in full, before any other."""
    mine, own, translated, original = {}, {}, {}, {}
    for key, title in _source_titles(MY).items():
        mine.setdefault(title.lower(), (MY, key))
    for source in SOURCE_LANGS:
        if is_own(source, lang):
            for key, title in _source_titles(source).items():
                own.setdefault(title.lower(), (source, key))
    for source, titles in sorted(_titles(lang).items()):
        if not is_own(source, lang):
            for key, title in titles.items():
                translated.setdefault(title.lower(), (source, key))
    for source in SOURCE_LANGS:
        if not is_own(source, lang):
            for key, title in _source_titles(source).items():
                original.setdefault(title.lower(), (source, key))
    foreign = dict(original, **translated)   # a translated title wins over an original one
    return tuple(tier for tier in (mine, own, foreign) if tier)


def supplied_in(key, lang):
    """(source, key) of another skill's recipe with exactly this name (or one
    speech-to-text got a little wrong), or None. Not by a part of the name as
    in the cookbooks: "cake" should find the cookbooks' cakes, not the only
    one a small collection happens to have."""
    names = {name.lower(): (source, k) for source, by_lang in sorted(_supplied.items())
             for k, recipe in by_lang.get(lang, {}).items() for name in recipe["names"]}
    if key in names or not names:
        return names.get(key)
    match, score = match_one(key, list(names))
    return names[match] if score >= FUZZY_MATCH_THRESHOLD else None


def set_supplied(skill_id, lang, found):
    """Another skill's recipes in a language; those without a title,
    ingredients or steps are left out. Returns how many there are."""
    good = {}
    for key, recipe in (found or {}).items():
        title, lines, steps = recipe.get("title"), recipe.get("ingredients"), recipe.get("steps")
        if title and lines and steps:
            good[str(key)] = {"title": title, "names": [title, *(recipe.get("names") or [])],
                              "servings": recipe.get("serves"), "time": recipe.get("time"),
                              "ingredients": list(lines), "steps": list(steps)}
    _supplied.setdefault(skill_id, {})[lang] = good
    return len(good)


def _articles_re(lang):
    words = "|".join(re.escape(w.lower()) for w in texts(lang, "article.voc"))
    return re.compile(rf"^(?:{words})\s+") if words else None


def _strip_article(dish, lang):
    dish = dish.strip().lower()
    articles = _articles_re(lang)
    return articles.sub("", dish).strip() if articles else dish


def _resolve_in(index, key, lang):
    """(source, key) in one tier: the exact title, a fuzzy match
    (speech-to-text gets words a little wrong), or the dish as a word in a
    title ("pancakes" -> "Blueberry Pancakes"), shortest title first."""
    if key in index:
        return index[key]
    match, score = match_one(key, list(index))
    if score >= FUZZY_MATCH_THRESHOLD:
        return index[match]
    if len(key) < 4:      # "tea" or "a" would pick anything
        return None
    primary = lang.split("-")[0]
    endings = ENDINGS.get(primary, ("s",))
    stems = [key] + [key[:-len(e)] for e in endings if key.endswith(e) and len(key) - len(e) >= 4]
    # English plurals too: many titles in every index are the English ones
    tail = f"(?:{'|'.join(map(re.escape, dict.fromkeys(endings + ('s', 'es'))))})?"
    head = "" if primary in COMPOUNDS else r"(?<!\w)"
    for stem in stems:
        pattern = re.compile(rf"{head}{re.escape(stem)}{tail}(?!\w)")
        found = [t for t in index if pattern.search(t)]
        if found:
            return index[min(found, key=len)]
    return None


def resolve(dish, lang):
    """(source, key) of the recipe for a dish name, or None - looked for in
    your own language's cookbook first (see title_indexes)."""
    lang = norm_lang(lang)
    key = _strip_article(dish or "", lang)
    if not key:
        return None
    tiers = title_indexes(lang)
    if _my["recipes"]:      # my own cookbook comes before everybody's
        found = _resolve_in(tiers[0], key, lang)
        if found:
            return found
        tiers = tiers[1:]
    found = supplied_in(key, lang)
    if found:
        return found
    for index in tiers:
        found = _resolve_in(index, key, lang)
        if found:
            return found
    return None


@lru_cache(maxsize=None)
def _questions(lang):
    """question.voc's lines as patterns, longest first: "how do i make
    {dish}" -> "how do i make (?P<dish>.+)". A line may put the dish
    anywhere ("{dish} nola egiten da" in Basque)."""
    out = []
    for line in sorted(texts(lang, "question.voc"), key=len, reverse=True):
        before, _, after = line.lower().partition("{dish}")
        out.append(re.compile(rf"^{re.escape(before)}(?P<dish>.+?){re.escape(after)}$"))
    return tuple(out)


def dish_in(phrase, lang):
    """The dish asked for in a question ("how do I make pancakes" ->
    "pancakes"), or None when the sentence doesn't ask for a recipe."""
    stripped = " ".join(phrase.strip().rstrip("?!.").split())
    for pattern in _questions(norm_lang(lang)):
        m = pattern.match(stripped.lower())
        if m and m.group("dish").strip():
            return stripped[m.start("dish"):m.end("dish")].strip()
    return None


def search(query, lang, count=5):
    """Recipes for a dish name, best first, as [(source, key)]: the one
    resolve() picks, then other titles naming the dish - from my own
    cookbook first, then your own language's, then the others."""
    lang = norm_lang(lang)
    key = _strip_article(query or "", lang)
    if not key:
        return []
    found = []
    best = resolve(key, lang)
    if best:
        found.append(best)
    if len(key) >= 4:
        pattern = re.compile(rf"(?<!\w){re.escape(key)}")
        for index in title_indexes(lang):
            for title in sorted((t for t in index if pattern.search(t)), key=len):
                if index[title] not in found:
                    found.append(index[title])
                if len(found) >= count:
                    return found
    return found[:count]


def find(phrase, lang):
    """(source, key) for a question, or None."""
    dish = dish_in(phrase, lang)
    return resolve(dish, lang) if dish else None


def is_exact(phrase, lang):
    """True when the recipe found is the one with exactly the title asked
    for, not a guess - enough to answer Common Query with full confidence."""
    lang = norm_lang(lang)
    dish = dish_in(phrase, lang)
    found = resolve(dish, lang) if dish else None
    if found and found[0] in _supplied:      # known by several names
        return _strip_article(dish, lang) in (n.lower() for n in recipes(found[0])[found[1]]["names"])
    return bool(found) and title_in(*found, lang).lower() == _strip_article(dish, lang)


# --- the cookbook in your language -----------------------------------

REPO = "emkay-voice/ovos-skill-recipe-helper"
COOKBOOK_URL = "https://raw.githubusercontent.com/{repo}/v{version}/cookbooks/{lang}.json.gz"
#: after a failed fetch, wait this long before trying again
RETRY_SECONDS = 600

_cookbooks = {}          # lang -> cookbook, once it is here
_failed = {}             # lang -> when fetching it last failed
_cache = {"dir": None}   # the skill's own folder, set in initialize()
_lock = threading.Lock()  # one fetch at a time (initialize's and a recipe's)


def _version():
    try:
        from importlib.metadata import version
        return version("ovos-skill-recipe-helper")
    except Exception:
        return None


def _fetch(lang, version):
    """The translated cookbook from GitHub, as bytes (gzipped JSON)."""
    import requests
    url = COOKBOOK_URL.format(repo=REPO, version=version, lang=lang)
    r = requests.get(url, timeout=30)
    r.raise_for_status()
    return r.content


def cookbook(lang):
    """The recipes of the other cookbooks translated into a language, made
    ahead of time by data/translate_recipes.py: {source: {key: recipe}}, or
    None while it can't be had. Not in the PyPI package: fetched once from
    GitHub, for the skill's own version, and kept in the skill's folder -
    so a device only ever fetches its own language, once."""
    with _lock:
        return _cookbook(lang)


def _cookbook(lang):
    if lang in _cookbooks:
        return _cookbooks[lang]
    version = _version()
    folder = _cache["dir"]
    path = folder / f"cookbook_{lang}_{version}.json.gz" if folder and version else None
    try:
        if path and path.exists():
            raw = path.read_bytes()
        else:
            if version is None or time.time() - _failed.get(lang, 0) < RETRY_SECONDS:
                return None
            raw = _fetch(lang, version)
            if path:
                for old in folder.glob(f"cookbook_{lang}_*.json.gz"):
                    old.unlink()
                path.write_bytes(raw)
        _cookbooks[lang] = json.loads(gzip.decompress(raw).decode("utf-8"))
    except Exception:
        _failed[lang] = time.time()
        return None
    return _cookbooks[lang]


def title_in(source, key, lang):
    """The recipe's title in a language: its own, or translated ahead."""
    if is_own(source, lang):
        return recipes(source)[key]["title"]
    return _titles(lang).get(source, {}).get(key) or recipes(source)[key]["title"]


def prepare(source, key, lang):
    """What to read and show for a recipe asked for in a language:
    (recipe to read in lang or None, recipe to show, notice or None).
    A recipe from another cookbook is read from your language's translated
    cookbook; where that can't be had (no network the first time, or the
    recipe didn't translate cleanly) the notice says it is only in English
    (or French, Danish ...) and the original is shown."""
    lang = norm_lang(lang)
    recipe = recipes(source)[key]
    if is_own(source, lang):
        return recipe, recipe, None
    translated = (cookbook(lang) or {}).get(source, {}).get(key)
    if translated:
        return translated, translated, None
    return None, recipe, text(lang, f"{ONLY_IN[source]}.dialog", title=title_in(source, key, lang))


def opening(recipe, lang):
    """What is said first: what you need, then step 1 and how to go on."""
    lang = norm_lang(lang)
    need = text(lang, "need.dialog", title=recipe["title"], ingredients=", ".join(recipe["ingredients"]))
    return f"{need} {text(lang, 'steps.dialog')} {step_line(recipe, 0, lang)} {text(lang, 'how_to_go_on.dialog')}"


def step_line(recipe, index, lang):
    return text(lang, "step.dialog", number=index + 1, step=recipe["steps"][index])


# --- what can I make with ...? (issue #1) -----------------------------

@lru_cache(maxsize=None)
def _ingredients():
    """data/ingredients.json: {ingredient: {lang: [names]}} - Wikidata's
    names for about 140 common ingredients in every Emkay language."""
    path = DATA_DIR / "ingredients.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


@lru_cache(maxsize=None)
def _ingredient_index():
    """data/ingredient_index.json: {cookbook: {ingredient: [recipe numbers]}}."""
    path = DATA_DIR / "ingredient_index.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


@lru_cache(maxsize=None)
def _ingredient_names(lang):
    """{name in lang: ingredient}, longest names first."""
    names = {}
    for concept, by_lang in _ingredients().items():
        for name in by_lang.get(lang, []):
            names.setdefault(name.lower(), concept)
    return dict(sorted(names.items(), key=lambda kv: -len(kv[0])))


def ingredient_of(word, lang):
    """The ingredient a word names ("ærter" -> "pea"), or None."""
    lang = norm_lang(lang)
    names = _ingredient_names(lang)
    word = _strip_article(word, lang)
    if not word or not names:
        return None
    if word in names:
        return names[word]
    endings = ENDINGS.get(lang.split("-")[0], ("s",))
    for ending in endings:
        if word.endswith(ending) and word[:-len(ending)] in names:
            return names[word[:-len(ending)]]
    match, score = match_one(word, list(names))
    return names[match] if score >= FUZZY_MATCH_THRESHOLD else None


def split_ingredients(text_, lang):
    """"chicken, peas and oranges" -> ["chicken", "peas", "oranges"]."""
    words = "|".join(re.escape(w) for w in texts(norm_lang(lang), "and.voc"))
    pattern = rf"\s*,\s*|\s+(?:{words})\s+" if words else r"\s*,\s*"
    return [part.strip() for part in re.split(pattern, text_.strip().lower()) if part.strip()]


def suggest(ingredients_text, lang, count=3):
    """Recipes for what you have: ([ingredients understood], [words not
    understood], [(source, key), ...]). The recipes using most of them
    come first, counting twice an ingredient the title names and giving
    one of my own recipes a point extra (they are the family's favourites);
    then my own, then those from your own language's cookbook (they can be
    read to you), then those needing the fewest other ingredients."""
    lang = norm_lang(lang)
    known, unknown = [], []
    for word in split_ingredients(ingredients_text, lang):
        concept = ingredient_of(word, lang)
        if concept and concept not in known:
            known.append(concept)
        elif not concept:
            unknown.append(word)
    if not known:
        return known, unknown, []
    scores = {}
    for source, by_concept in list(_ingredient_index().items()) + [(MY, _my["index"])]:
        for concept in known:
            for number in by_concept.get(concept, []):
                scores[(source, number)] = scores.get((source, number), 0) + 1
    if not scores:
        return known, unknown, []
    keys = {source: sorted(_source_titles(source)) for source in SOURCE_LANGS + (MY,)}

    def in_title(source, number):
        """How many of the ingredients the title itself names - "Chicken
        with Orange" is about them, a casserole with a can of chicken
        soup in it is not."""
        title = _source_titles(source)[keys[source][number]].lower()
        names_in = lang if source == MY else source
        return sum(any(name in title for name in _ingredients()[c].get(names_in, [])) for c in known)

    best = sorted(scores.items(), key=lambda item: (
        -(item[1] + in_title(*item[0]) + (item[0][0] == MY)), item[0][0] != MY, not is_own(item[0][0], lang),
        len(recipes(item[0][0])[keys[item[0][0]][item[0][1]]]["ingredients"])))
    found, titles_seen = [], set()
    for (source, number), _ in best:
        key = keys[source][number]
        title = title_in(source, key, lang).lower()
        if title not in titles_seen:
            titles_seen.add(title)
            found.append((source, key))
        if len(found) == count:
            break
    return known, unknown, found


def set_my(found):
    """My cookbook, as just read: its recipes, and which use what ingredient
    - any ingredient name in any language, as my recipes may be written in
    any."""
    _my["recipes"] = found
    keys = sorted(found)
    index = {}
    for concept, by_lang in _ingredients().items():
        names = {n.lower() for names in by_lang.values() for n in names if len(n) > 2}
        if not names:
            continue
        pattern = re.compile(r"(?<!\w)(?:" + "|".join(map(re.escape, sorted(names, key=len, reverse=True)))
                             + r")(?:s|es|er|e|en|r|x)?(?!\w)", re.IGNORECASE)
        for number, key in enumerate(keys):
            if pattern.search(" \n ".join(found[key]["ingredients"])):
                index.setdefault(concept, []).append(number)
    _my["index"] = index
    title_indexes.cache_clear()


def _as_list(value):
    """Folders or urls from a setting: a list, or text with one per line."""
    if isinstance(value, str):
        value = re.split(r"[\n,]", value)
    return [str(v).strip() for v in value or [] if str(v).strip()]


def svg_data(svg):
    return "data:image/svg+xml;base64," + base64.b64encode(svg.encode("utf-8")).decode("ascii")


class RecipeHelper(FallbackSkill, ConversationalSkill):
    """Three ways to a recipe: its own intent ("recipe for X"), Common
    Query (other ways of asking, weighed against other knowledge skills)
    and a low-priority fallback - all three only answer when a recipe
    matches. It extends FallbackSkill, as @fallback_handler only
    registers there.

    Then it cooks along, a step at a time (issue #2): "next step",
    "repeat the step", "previous step", "the ingredients", "where was I?"
    as intents, whenever - an hour in the oven, a game or some music in
    between is fine: where you are is kept on the device for COOKING_HOURS.
    Right after the skill has spoken, plain "next" and "again" do too
    (converse), without taking "next" from the music the rest of the time.
    """

    def initialize(self):
        self._recipe = None      # the recipe being cooked: (key, as read, as shown)
        base = Path(self.file_system.path)
        _cache["dir"] = base
        # my own cookbook (#13): uploads, and the files fetched from urls
        self.upload_folder = base / "my-recipes"
        self.url_folder = base / "my-urls"
        self.upload_folder.mkdir(parents=True, exist_ok=True)
        self.url_folder.mkdir(parents=True, exist_ok=True)
        self._uploads = {}       # upload id -> the parts received so far
        self._lock = threading.RLock()
        for name, handler in ((MINE_LIST, self.handle_mine_list), (MINE_UPLOAD, self.handle_mine_upload),
                              (MINE_DELETE, self.handle_mine_delete), (MINE_RESCAN, self.handle_mine_rescan),
                              (MINE_SOURCES, self.handle_mine_sources),
                              (SEARCH, self.handle_bus_search), (GET, self.handle_bus_get),
                              (CURRENT, self.handle_bus_current), (POSITION, self.handle_bus_position),
                              (START, self.handle_bus_start), (PROVIDER_RECIPES, self.handle_supplied),
                              (PROVIDER_GONE, self.handle_supplier_gone)):
            self.add_event(name, handler)
        self._asked_for = set()  # the languages other skills were asked for recipes in
        self._ask_suppliers(self.lang)
        self.settings_change_callback = self.rescan
        self.rescan()
        self.schedule_repeating_event(self.rescan, None, RESCAN_MINUTES * 60, name="rescan_my_cookbook")
        # fetch this device's translated cookbook now, so the first recipe
        # from another cookbook doesn't wait for it - where threads can run
        # (not in a browser: there it is fetched when first needed)
        try:
            threading.Thread(target=cookbook, args=(norm_lang(self.lang),), daemon=True).start()
        except RuntimeError:
            pass

    # -- where you are --------------------------------------------------

    @property
    def _state_file(self):
        return Path(self.file_system.path) / "cooking.json"

    def _load_state(self):
        """{source, key, lang, step, at} of the recipe being cooked, or
        None when there is none (or it is older than COOKING_HOURS)."""
        try:
            state = json.loads(self._state_file.read_text(encoding="utf-8"))
        except Exception:
            return None
        if time.time() - state.get("at", 0) > COOKING_HOURS * 3600:
            return None
        return state

    def _save_state(self, state):
        state["at"] = time.time()
        try:
            self._state_file.write_text(json.dumps(state), encoding="utf-8")
        except Exception as e:
            self.log.warning(f"could not keep where you are in the recipe: {e}")

    def _cooking(self):
        """(state, recipe to read or None, recipe to show) for the recipe
        being cooked, or None. After a restart the recipe is found again."""
        state = self._load_state()
        # a recipe that is gone since (deleted, or its skill removed) isn't being cooked
        if state is None or state["key"] not in recipes(state["source"]):
            return None
        key = (state["source"], state["key"], state["lang"])
        if self._recipe is None or self._recipe[0] != key:
            read, show, _ = prepare(*key)
            self._recipe = (key, read, show)
        return state, self._recipe[1], self._recipe[2]

    # -- my own cookbook (#13) ------------------------------------------

    def folders(self):
        """The folders my recipes are read from: those in the settings, and
        the upload folder."""
        return _as_list(self.settings.get("folders")) + [str(self.upload_folder)]

    def urls(self):
        return [u for u in _as_list(self.settings.get("urls")) if re.match(r"^https?://\S+$", u)]

    def _fetch_urls(self):
        """Each url's recipe file, fetched again into my-urls/; one that
        can't be had now keeps the copy from last time."""
        import requests
        files = []
        for url in self.urls():
            path = my_cookbook.url_file(self.url_folder, url)
            try:
                r = requests.get(url, timeout=20)
                r.raise_for_status()
                if len(r.content) <= my_cookbook.MAX_BYTES:
                    path.write_bytes(r.content)
            except Exception as e:
                self.log.info(f"could not fetch {url}: {e}")
            files.append((url, path))
        return files

    def rescan(self, message=None):
        """Read my own cookbook again: the folders, uploads and urls."""
        with self._lock:
            set_my(my_cookbook.load(self.folders(), self._fetch_urls()))

    def _uploaded(self, key):
        """Whether one of my recipes was uploaded here (and so may be deleted)."""
        return key.startswith(f"{len(self.folders()) - 1}:")

    def _mine_data(self):
        return {"recipes": [{"key": key, "title": recipe["title"], "file": key.split(":", 1)[1],
                             "uploaded": self._uploaded(key)}
                            for key, recipe in sorted(_my["recipes"].items(), key=lambda kv: kv[1]["title"].lower())],
                "folders": _as_list(self.settings.get("folders")), "urls": self.urls(),
                "upload_folder": str(self.upload_folder)}

    def handle_mine_list(self, message):
        self.bus.emit(message.response(self._mine_data()))

    def handle_mine_rescan(self, message):
        self.rescan()
        self.bus.emit(message.response(self._mine_data()))

    def handle_mine_sources(self, message):
        """Set the folders and urls (a list, or text with one per line), save
        them, and read my cookbook again."""
        if any(not re.match(r"^https?://\S+$", u) for u in _as_list(message.data.get("urls"))):
            self.bus.emit(message.response({"error": "recipes.err.url"}))
            return
        for key in ("folders", "urls"):
            if key in message.data:
                self.settings[key] = "\n".join(_as_list(message.data.get(key)))
        store = getattr(self.settings, "store", None)
        if callable(store):
            store()
        self.rescan()
        self.bus.emit(message.response(self._mine_data()))

    def handle_mine_upload(self, message):
        """A recipe file uploaded in parts from the control panel's page, as
        ovos-skill-documents does it: kept until the last part, then written
        to the upload folder and my cookbook read again."""
        d = message.data
        try:
            upload, part, parts = str(d["upload"])[:64], int(d["part"]), int(d["parts"])
            chunk = base64.b64decode(str(d.get("data") or ""), validate=True)
        except (KeyError, ValueError, TypeError):
            self.bus.emit(message.response({"error": "recipes.err.upload"}))
            return
        name = my_cookbook.safe_name(d.get("name"))
        if Path(name).suffix.lower() not in my_cookbook.SUFFIXES:
            self.bus.emit(message.response({"error": "recipes.err.kind"}))
            return
        now = time.time()
        with self._lock:
            for old in [k for k, v in self._uploads.items() if now - v["t"] > UPLOAD_WAIT]:
                del self._uploads[old]
            got = self._uploads.setdefault(upload, {"t": now, "parts": parts, "data": {}, "size": 0})
            if got["parts"] != parts or not 0 <= part < parts or got["size"] + len(chunk) > my_cookbook.MAX_BYTES:
                self._uploads.pop(upload, None)
                self.bus.emit(message.response({"error": "recipes.err.upload"}))
                return
            got["data"][part] = chunk
            got["size"] += len(chunk)
            got["t"] = now
            if len(got["data"]) < parts:
                self.bus.emit(message.response({"ok": True, "received": len(got["data"])}))
                return
            del self._uploads[upload]
        blob = b"".join(got["data"][n] for n in range(parts))
        path = my_cookbook.free_path(self.upload_folder, name)
        tmp = path.with_name(f".{path.name}.part")
        tmp.write_bytes(blob)
        tmp.replace(path)
        self.rescan()
        data = self._mine_data()
        added = [r for r in data["recipes"] if r["uploaded"] and r["file"].split("#")[0] == path.name]
        if not added:
            data["error"] = "recipes.err.none"
        self.bus.emit(message.response(data))

    def handle_mine_delete(self, message):
        """Delete an uploaded recipe file. A folder of your own is yours to tidy."""
        key = str(message.data.get("key") or "")
        if key not in _my["recipes"] or not self._uploaded(key):
            self.bus.emit(message.response({"error": "recipes.err.notmine"}))
            return
        (self.upload_folder / key.split(":", 1)[1].split("#")[0]).unlink(missing_ok=True)
        self.rescan()
        self.bus.emit(message.response(self._mine_data()))

    # -- recipes from other skills ----------------------------------------

    def _ask_suppliers(self, lang):
        """Ask other skills for their recipes in a language, once. The answers
        come as they come (handle_supplied); nothing waits for them."""
        lang = norm_lang(lang)
        if lang not in self._asked_for:
            self._asked_for.add(lang)
            self.bus.emit(Message(PROVIDER_PING, {"lang": lang}))

    def handle_supplied(self, message):
        d = message.data
        skill_id = str(d.get("skill_id") or "")
        if not skill_id or skill_id in SOURCE_LANGS + (MY,) or not isinstance(d.get("recipes"), dict):
            return
        count = set_supplied(skill_id, norm_lang(d.get("lang")), d["recipes"])
        self.log.info(f"{count} recipes in {d.get('lang')} from {skill_id}")

    def handle_supplier_gone(self, message):
        _supplied.pop(message.data.get("skill_id"), None)

    def handle_bus_start(self, message):
        """Cook a recipe, as if it was asked for by name."""
        d = message.data
        source, key = d.get("source"), d.get("key")
        if not source or key not in recipes(source):
            self.bus.emit(message.response({"ok": False, "error": "not found"}))
            return
        self.bus.emit(message.response({"ok": True}))
        self._start(source, key, d.get("lang") or self.lang)

    # -- the cooking teacher, over the bus (#12) --------------------------

    def _companion_mode(self, lang):
        """How a cooking teacher wants a recipe cooked: "plain", "ask" or
        "together" - or None when there is no teacher to answer."""
        try:
            reply = self.bus.wait_for_response(Message(COMPANION_PING, {"lang": lang}),
                                               reply_type=COMPANION_PONG, timeout=COMPANION_WAIT)
        except Exception:
            return None
        data = getattr(reply, "data", None)
        if not isinstance(data, dict) or data.get("mode") not in ("plain", "ask", "together"):
            return None
        return data["mode"], data.get("skill_id")

    def _together(self, state, by=None):
        """Hand the recipe to the teacher, from the step in state."""
        data = {k: state[k] for k in ("source", "key", "lang", "step")}
        context = {"destination": [by]} if by else {}
        self.bus.emit(Message(TOGETHER, data, context))

    def handle_bus_search(self, message):
        lang = norm_lang(message.data.get("lang") or self.lang)
        results = [{"source": source, "key": key, "title": title_in(source, key, lang)}
                   for source, key in search(message.data.get("query"), lang)]
        self.bus.emit(message.response({"results": results}))

    def handle_bus_get(self, message):
        """A recipe as the recipe helper would read it in that language; the
        notice says when it is only in another language."""
        d = message.data
        lang = norm_lang(d.get("lang") or self.lang)
        source, key = d.get("source"), d.get("key")
        if not source or key not in recipes(source):
            self.bus.emit(message.response({"error": "not found"}))
            return
        read, show, notice = prepare(source, key, lang)
        recipe = read or show
        original = recipes(source)[key]
        self.bus.emit(message.response({
            "source": source, "key": key, "lang": lang, "title": recipe["title"],
            "servings": original.get("servings"), "time": original.get("time"),
            "ingredients": recipe["ingredients"], "steps": recipe["steps"], "notice": notice}))

    def handle_bus_current(self, message):
        state = self._load_state()
        data = {k: state[k] for k in ("source", "key", "lang", "step")} if state else {}
        self.bus.emit(message.response(data))

    def handle_bus_position(self, message):
        """Where the teacher has got to: kept as "where was I", and a later
        "next step" goes to the teacher."""
        d = message.data
        source, key = d.get("source"), d.get("key")
        if not source or key not in recipes(source):
            return
        self._save_state({"source": source, "key": key, "lang": norm_lang(d.get("lang") or self.lang),
                          "step": int(d.get("step") or 0), "by": d.get("by")})

    # -- the screen -----------------------------------------------------

    def _show(self, svg, title, seconds=SCREEN_SECONDS):
        self.gui["image"] = svg_data(svg)
        self.gui["title"] = title
        self.gui["caption"] = ""
        self.gui["fill"] = "PreserveAspectFit"
        self.gui["background_color"] = "#05070a"
        self.gui.show_page("SYSTEM_ImageFrame", override_idle=seconds)

    def _show_ingredients(self, show, lang):
        first = cards(show, text(lang, "heading_ingredients.dialog"), "")[0][2]
        self._show(first, show["title"])

    def _show_step(self, show, index, lang):
        heading = text(lang, "heading_step.dialog", number=index + 1, total=len(show["steps"]))
        self._show(step_card(show["title"], heading, show["steps"][index]), show["title"])

    # -- cooking along --------------------------------------------------

    def _start(self, source, key, lang):
        """A recipe was asked for: the ingredients, then step 1 - unless a
        cooking teacher wants to cook it together (#12)."""
        lang = norm_lang(lang)
        read, show, notice = prepare(source, key, lang)
        self._recipe = ((source, key, lang), read, show)
        state = {"source": source, "key": key, "lang": lang, "step": 0}
        self._save_state(dict(state))
        companion = self._companion_mode(lang)
        if companion and companion[0] == "together":
            self._together(state, companion[1])
            return
        shown_lang = lang if read else source
        self._show_ingredients(show, shown_lang)
        if read is None:
            self.speak(f"{notice} {text(lang, 'how_to_go_on.dialog')}")
            return
        self.speak(text(lang, "need.dialog", title=read["title"],
                        ingredients=", ".join(read["ingredients"])), wait=True)
        self._show_step(show, 0, shown_lang)
        ask = f" {text(lang, 'together_hint.dialog')}" if companion and companion[0] == "ask" else ""
        self.speak(f"{text(lang, 'steps.dialog')} {step_line(read, 0, lang)} "
                   f"{text(lang, 'how_to_go_on.dialog')}{ask}")

    def _go(self, move):
        """Go to a step: move is +1 (next), -1 (previous) or 0 (again)."""
        cooking = self._cooking()
        if cooking is None:
            self.speak_dialog("not_cooking")
            return
        state, read, show = cooking
        lang, total = state["lang"], len(show["steps"])
        index = state["step"] + move
        if index >= total:
            self.speak_dialog("last_step", {"title": show["title"] if read is None else read["title"]})
            return
        index = max(index, 0)
        state["step"] = index
        self._save_state(state)
        if state.get("by"):     # the teacher is cooking it with you: it goes on
            self._together(state, state["by"])
            return
        self._show_step(show, index, lang if read else state["source"])
        if read is None:
            self.speak_dialog("step_on_screen", {"number": index + 1, "total": total})
        else:
            line = step_line(read, index, lang)
            if index == total - 1:
                line = f"{line} {text(lang, 'that_was_the_last.dialog')}"
            self.speak(line)

    def _ingredients(self):
        cooking = self._cooking()
        if cooking is None:
            self.speak_dialog("not_cooking")
            return
        state, read, show = cooking
        self._save_state(state)
        self._show_ingredients(show, state["lang"] if read else state["source"])
        if read is None:
            self.speak(text(state["lang"], f"{ONLY_IN[state['source']]}.dialog",
                            title=title_in(state["source"], state["key"], state["lang"])))
        else:
            self.speak(text(state["lang"], "need.dialog", title=read["title"],
                            ingredients=", ".join(read["ingredients"])))

    def _where(self):
        cooking = self._cooking()
        if cooking is None:
            self.speak_dialog("not_cooking")
            return
        state, read, show = cooking
        title = read["title"] if read else title_in(state["source"], state["key"], state["lang"])
        self.speak_dialog("where", {"title": title, "number": state["step"] + 1,
                                    "total": len(show["steps"])})
        self._go(0)

    # -- asking for a recipe --------------------------------------------

    def can_answer(self, message):
        """The fallback's ping: yes only when the sentence asks for a dish
        this skill has a recipe for (issue #5: it once said yes to
        everything). The title index makes this quick in every language."""
        utterances = message.data.get("utterances") or []
        if not utterances:
            return False
        return find(utterances[0], message.data.get("lang", self.lang)) is not None

    def _cq_selected(self, phrase, answer, lang):
        """Common Query chose this skill's answer and reads it (the
        ingredients and step 1): start cooking along from there."""
        found = find(phrase, lang)
        if found is None:
            return
        lang = norm_lang(lang)
        read, show, _ = prepare(*found, lang)
        self._recipe = ((*found, lang), read, show)
        self._save_state({"source": found[0], "key": found[1], "lang": lang, "step": 0})
        self._show_ingredients(show, lang if read else found[0])

    @common_query(callback=_cq_selected)
    def handle_common_query(self, phrase, lang):
        found = find(phrase, lang)
        if found is None:
            return None
        read, _, notice = prepare(*found, lang)
        if read is None:
            return f"{notice} {text(norm_lang(lang), 'how_to_go_on.dialog')}", 0.6
        # a recipe with exactly that title beats a general knowledge answer
        # ("what do I need for carbonara" went to wolfie at 0.8)
        return opening(read, lang), (1.0 if is_exact(phrase, lang) else 0.8)

    @intent_handler("recipe.intent")
    def handle_recipe(self, message):
        """"Recipe for X", "how do I bake X": unambiguous, so the skill's
        own intent (issue #5: common query and the fallback came too late)."""
        lang = norm_lang(message.data.get("lang") or self.lang)
        dish = (message.data.get("dish") or "").strip()
        if not dish:
            return
        self._ask_suppliers(lang)     # a language not spoken before: here for the next one
        found = resolve(dish, lang)
        if found is None:
            self.speak_dialog("no_recipe", {"dish": dish})
            return
        self._start(*found, lang)

    @fallback_handler(priority=85)
    def handle_fallback(self, message):
        """Priority 85, as ovos-skill-wiki-offline: after the skills for a
        particular thing, before the general catch-alls."""
        utterances = message.data.get("utterances") or []
        if not utterances:
            return False
        lang = message.data.get("lang", self.lang)
        found = find(utterances[0], lang)
        if found is None:
            return False
        self._start(*found, lang)
        return True

    # -- the steps ------------------------------------------------------

    @intent_handler("next_step.intent")
    def handle_next_step(self, message):
        self._go(+1)

    @intent_handler("previous_step.intent")
    def handle_previous_step(self, message):
        self._go(-1)

    @intent_handler("repeat_step.intent")
    def handle_repeat_step(self, message):
        self._go(0)

    @intent_handler("ingredients.intent")
    def handle_ingredients(self, message):
        self._ingredients()

    @intent_handler("where.intent")
    def handle_where(self, message):
        self._where()

    # -- what can I make? ----------------------------------------------

    @intent_handler("with_ingredients.intent")
    def handle_with_ingredients(self, message):
        """"I have chicken, peas and oranges - what can I make?" Up to three
        recipes, shown numbered on the screen; the one chosen is cooked
        along a step at a time, as if asked for by name."""
        lang = norm_lang(message.data.get("lang") or self.lang)
        said = (message.data.get("ingredients") or "").strip()
        if not said:
            return
        known, unknown, found = suggest(said, lang)
        if not known:
            self.speak_dialog("unknown_ingredients", {"ingredients": said})
            return
        if not found:
            self.speak_dialog("nothing_with", {"ingredients": said})
            return
        options = [title_in(source, key, lang) for source, key in found]
        self._show(choices_card(said.capitalize(), text(lang, "heading_choices.dialog"), options),
                   said.capitalize())
        self.speak_dialog("you_can_make", {"ingredients": said}, wait=True)
        chosen = self.ask_selection(options, "which_one")
        if chosen is None:
            return
        self._start(*found[options.index(chosen)], lang)

    def _going_on(self, message):
        """What a plain "next", "back", "again" or "the ingredients" does, while a recipe is being cooked; or None."""
        utterances = (message.data.get("utterances") or []) if message else []
        if not utterances or len(utterances[0].split()) > 4 or self._load_state() is None:
            return None
        utterance, lang = utterances[0], message.data.get("lang", self.lang)
        for voc, act in (("next", lambda: self._go(+1)), ("previous", lambda: self._go(-1)),
                         ("repeat", lambda: self._go(0)), ("ingredients", self._ingredients)):
            if self.voc_match(utterance, voc, lang=lang, exact=True):
                return act
        return None

    def can_converse(self, message=None):
        return self._going_on(message) is not None

    def converse(self, message):
        """Right after the skill spoke: a plain "next", "again", "back" or
        "the ingredients" - the whole sentence, nothing more - goes on
        with the recipe."""
        act = self._going_on(message)
        if act:
            act()
        return act is not None
