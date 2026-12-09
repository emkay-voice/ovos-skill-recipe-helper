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

"""My own cookbook (#13): mum's buns and the family's Christmas pudding, next
to the Wikibooks cookbooks.

Recipes are files - in a folder on the device, uploaded on the skill's
control-panel page, or fetched from a url - read as they are written, never
translated. A file is one recipe:

    # Mum's buns

    - 50 g yeast
    - 5 dl milk

    1. Warm the milk.
    2. Stir in the yeast.

- The title is the first heading, or the first line.
- Ingredients are the bulleted lines (- * • +), steps the numbered ones
  (1. 2) ...). Without bullets and numbers, headings decide: the lines
  under one called "Ingredients" (in any Emkay language) are ingredients,
  and those under "Method", "Steps", "Sådan gør du" ... are steps - a
  paragraph becomes one step per sentence.
- .md, .markdown and .txt are read like that. A .json file is a recipe
  ({"title", "ingredients", "steps"}), a list of them, or a cookbook
  ({key: recipe}) as data/recipes_<lang>.json.
"""
import hashlib
import json
import re
import unicodedata
from pathlib import Path

#: what a recipe file may be
SUFFIXES = (".md", ".markdown", ".txt", ".json")
#: the largest recipe file read (an upload or a url)
MAX_BYTES = 2 * 1024 * 1024

BULLET_RE = re.compile(r"^\s*[-*•+]\s+(.+)$")
NUMBER_RE = re.compile(r"^\s*\d+\s*[.)]\s+(.+)$")
HEADING_RE = re.compile(r"^\s*#{1,6}\s*(.+?)\s*#*\s*$")
SENTENCE_RE = re.compile(r"(?<=[.!?])\s+(?=[A-ZÀ-ÝÆØÅ0-9])")

#: headings over the ingredients and over the steps, in Emkay's languages
#: (lower case, compared by their start)
INGREDIENT_HEADINGS = (
    "ingredients", "you'll need", "you will need", "ingredienser", "du skal bruge", "zutaten",
    "ingrédients", "ingredientes", "ingrediënten", "ingredienten", "ingredienti", "ingredients",
    "osagaiak", "du behöver", "du trenger", "il te faut", "necesitas", "você vai precisar",
    "precisas de", "je hebt nodig", "ti serve", "necessites")
STEP_HEADINGS = (
    "method", "steps", "directions", "instructions", "procedure", "preparation", "how to",
    "fremgangsmåde", "sådan gør du", "tilberedning", "zubereitung", "so geht", "préparation",
    "recette", "preparación", "elaboración", "procedimiento", "modo de preparo", "preparo",
    "preparação", "bereiding", "werkwijze", "preparazione", "procedimento", "gör så här",
    "så här gör du", "tillagning", "slik gjør du", "fremgangsmåte", "elaborazione", "prestaketa",
    "egiteko modua", "elaboració", "preparació")


def _plain(line):
    """A line without Markdown emphasis and links."""
    line = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", line)
    line = re.sub(r"[*_`]{1,3}([^*_`]+)[*_`]{1,3}", r"\1", line)
    return " ".join(line.split()).strip()


def _heading_kind(line):
    """'ingredients', 'steps' or None for a line that is a heading."""
    m = HEADING_RE.match(line)
    text = (m.group(1) if m else line).strip().rstrip(":").lower()
    if not m and not line.rstrip().endswith(":"):
        return None
    if any(text.startswith(h) for h in INGREDIENT_HEADINGS):
        return "ingredients"
    if any(text.startswith(h) for h in STEP_HEADINGS):
        return "steps"
    return "other" if m else None


def parse_text(text, name=""):
    """A recipe from Markdown or plain text, or None when it holds no
    ingredients and steps. ``name`` (the file's) is the title of last resort."""
    lines = [line.rstrip() for line in text.replace("\r\n", "\n").split("\n")]
    title = None
    for line in lines:
        if line.strip():
            m = HEADING_RE.match(line)
            title = _plain(m.group(1) if m else line)
            break
    ingredients = [_plain(m.group(1)) for m in map(BULLET_RE.match, lines) if m]
    steps = [_plain(m.group(1)) for m in map(NUMBER_RE.match, lines) if m]
    if not (ingredients and steps):
        ingredients, steps = _by_headings(lines[1:] if title else lines)
    ingredients = [i for i in ingredients if i]
    steps = [s for s in steps if s]
    if not (ingredients and steps):
        return None
    return {"title": title or Path(name).stem, "ingredients": ingredients, "steps": steps}


def _by_headings(lines):
    """Ingredients and steps under their headings, when the lines aren't
    bulleted and numbered."""
    part, found = None, {"ingredients": [], "steps": []}
    paragraph = []

    def flush():
        if part == "steps" and paragraph:
            found["steps"].extend(SENTENCE_RE.split(_plain(" ".join(paragraph))))
        paragraph.clear()

    for line in lines:
        kind = _heading_kind(line)
        if kind:
            flush()
            part = kind if kind in found else None
            continue
        if part is None or not line.strip():
            flush()
            continue
        item = BULLET_RE.match(line) or NUMBER_RE.match(line)
        if part == "ingredients":
            found["ingredients"].append(_plain(item.group(1) if item else line))
        elif item:
            flush()
            found["steps"].append(_plain(item.group(1)))
        else:
            paragraph.append(line.strip())
    flush()
    return found["ingredients"], found["steps"]


def parse_json(text, name=""):
    """Recipes from a .json file: one, a list, or a cookbook {key: recipe}."""
    data = json.loads(text)
    if isinstance(data, dict) and "ingredients" in data:
        items = [(name, data)]
    elif isinstance(data, list):
        items = [(f"{name}#{n}", r) for n, r in enumerate(data, 1)]
    elif isinstance(data, dict):
        items = list(data.items())
    else:
        return {}
    out = {}
    for key, recipe in items:
        if not isinstance(recipe, dict):
            continue
        ingredients = [str(i).strip() for i in recipe.get("ingredients") or [] if str(i).strip()]
        steps = [str(s).strip() for s in recipe.get("steps") or [] if str(s).strip()]
        if ingredients and steps:
            out[str(key)] = {"title": str(recipe.get("title") or Path(str(key)).stem),
                             "ingredients": ingredients, "steps": steps,
                             **{k: recipe[k] for k in ("servings", "time") if recipe.get(k)}}
    return out


def parse_file(path, key):
    """{key: recipe} from one file (none when it holds no recipe)."""
    try:
        raw = path.read_bytes()[:MAX_BYTES]
        text = raw.decode("utf-8-sig", errors="replace")
        if path.suffix.lower() == ".json":
            return parse_json(text, key)
        recipe = parse_text(text, path.name)
        return {key: recipe} if recipe else {}
    except (OSError, ValueError):
        return {}


def load(folders, url_files=()):
    """My cookbook: every recipe in the folders (and their subfolders) and
    the files fetched from urls, as {key: recipe}. A key is "folder
    number:relative path", so the same file name in two folders stays two
    recipes; a url's is "url:<the url>"."""
    out = {}
    for n, folder in enumerate(folders):
        folder = Path(folder).expanduser()
        if not folder.is_dir():
            continue
        for path in sorted(folder.rglob("*")):
            if path.is_file() and path.suffix.lower() in SUFFIXES and not path.name.startswith("."):
                out.update(parse_file(path, f"{n}:{path.relative_to(folder).as_posix()}"))
    for url, path in url_files:
        if Path(path).is_file():
            out.update(parse_file(Path(path), f"url:{url}"))
    return out


def url_file(folder, url):
    """Where a url's recipe file is kept: named after the url, with the
    url's own suffix when it has one we read."""
    suffix = next((s for s in SUFFIXES if url.lower().split("?")[0].endswith(s)), ".md")
    return Path(folder) / (hashlib.sha1(url.encode("utf-8")).hexdigest()[:16] + suffix)


def safe_name(name):
    """An uploaded file's name that stays in the folder it is written to."""
    name = unicodedata.normalize("NFC", Path(str(name or "")).name).strip()
    name = re.sub(r"[\x00-\x1f/\\:*?\"<>|]+", "_", name).lstrip(".")
    return name[:180] or "recipe.md"


def free_path(folder, name):
    """``name`` in ``folder``, or ``name (2)`` and so on when it is taken."""
    path = Path(folder) / name
    stem, suffix = path.stem, path.suffix
    n = 2
    while path.exists():
        path = Path(folder) / f"{stem} ({n}){suffix}"
        n += 1
    return path
